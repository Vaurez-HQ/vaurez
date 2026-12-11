# Phase 6 experiments design

Date 2026-12-11  
Status approved  
Baseline `main` at `45cca28`

## Outcome

A modeler can run Parameter Variation, Monte Carlo, and Sensitivity Analysis from Python or the `vz` CLI. Every case uses the existing simulation runner. Outputs retain the inputs, seed, and metrics for each replication so a result can be traced back to the run that produced it. Phase 6 ends with all three modes verified on `hospital_floor`. The Experiments tab is deferred.

## Common execution model

An **experiment** defines the model, timing, inputs, output metrics, and case selection mode. A **case** is a complete set of input values. A **replication** is one stochastic run of a case.

1. Validate the experiment and resolve input defaults. Visit input axes in sorted name order and preserve each value list's order. Assign case IDs in that order, starting at zero. Sensitivity evaluates the baseline first.
2. For each case, construct a fresh `Model` and set its case seed before calling `Model.run(until, replications, warmup)`.
3. Read `vz.stats.per_rep(result.trace)` once. Select each requested metric from its existing `(scope, id, metric)` key.
4. Use `vz.stats.estimate` for summaries and discard the in-memory trace before the next case. Keep a normal Parquet trace per case only when explicitly requested.
5. Return the same result records to the Python API and CLI. Report progress after each completed case and preserve declared case order in all output.

The existing engine seeds each replication with `random.Random(f"{model.seed}:{rep}")`. Phase 6 leaves that rule, the trace schema, existing statistics, and the behavior of `vz run` in place. Finish one case at a time. `ponytail:` If measured batch times warrant it, schedule case jobs in processes later while keeping case order and seeds independent of execution order.

## Experiment modes

| Mode | Cases | Output |
|---|---|---|
| Parameter Variation | Cartesian product of explicit ordered lists. Baseline values fill inputs outside the grid. CLI recipes use explicit lists, so a range such as 2 through 6 is written `[2,3,4,5,6]`. | Per-case metric means, 95% confidence intervals, and raw replications. |
| Monte Carlo | With fixed inputs, one case and multiple replications. With uncertain inputs, draw one value per declared distribution for each case and use fixed replications within each draw. | Raw replications, case means, and a distribution of replication values for fixed inputs or of case means for sampled inputs. |
| Sensitivity Analysis | Evaluate the baseline once, then vary one named input at a time over its ordered list. Hold all other inputs at their baselines. Reuse the baseline summary when an axis contains the baseline value. | For each input and tested value, show the output mean, confidence interval, and difference from the baseline. |

Variation and sensitivity give every case the experiment seed. This matches replication seeds by index for comparisons. Event order can change how a seed's random stream is consumed, so identical seeds do not imply event-by-event pairing.

For sampled Monte Carlo, give input sampling and model simulation separate seed namespaces. Use `random.Random(f"vz-experiment-v1:inputs:{seed}")` for draws, traversing uncertain inputs in sorted name order. Use the first 16 bytes of SHA-256 of the UTF-8 string `vz-experiment-v1:case:{seed}:{draw_index}`, interpreted as an unsigned big-endian integer, for each zero-based draw's model seed. Store every realized value and case seed. The versioned recipe defines reproducibility for the same model, runtime, and dependency versions.

Use the existing `vz.dist` `uniform` and `tri` distributions and a discrete uniform choice from an explicit list for sampled v1 inputs. Numeric distributions draw floats. Integer fields use discrete choices. Validate shapes, bounds, and arity before executing a model. Report invalid sampled values with their draw and input name. `ponytail:` Draws are independent across inputs. Introduce a joint sampler when a model needs correlated inputs.

For sensitivity, report the delta as the tested mean minus the baseline mean, with each point's confidence interval clearly attached to its own mean. No global importance ranking or derivative is implied.

## Model inputs

For `.vz.json`, declare each experiment input as a name bound to one existing scalar setting. Resolve by block or pool ID, or to a setting in `space`, then follow a list of field names and zero-based array offsets. Examples use `pools[doctors].schedule[0][1]`, `pools[beds].capacity`, and `blocks[arrivals].interarrival.args[0]`. The bound value in the original document is the default. A recipe may override it in `baseline`. A case overrides only its declared named inputs.

Read the document once with `vz.modelfile.read`. Resolve all targets before running. Apply each case to a fresh copy and pass it through `vz.modelfile.build`. Bind only existing model settings fields in the block or pool catalog, or scalar `space` size and speed settings. Exclude structure identifiers, connections, source code, JavaScript expressions, and distribution names from binding. A suffix can address a scalar inside a known setting, such as a schedule entry or distribution argument. Reject unknown paths, duplicate targets, invalid indices, wrong scalar types, and nonfinite input numbers. Boolean values are distinct from integers. Let the existing model validator enforce field rules after substitution. The original files and loaded input document stay unchanged. Existing model files need no schema migration.

For native Python, accept a factory `make_model(inputs, seed) -> Model`. Declare scalar defaults by name in the recipe. The factory receives a read-only complete input mapping and the case seed, and must return a fresh model with that seed. Validate the mapping and the returned type and seed. Its model behavior and version are the caller's responsibility.

## Public interfaces

```python
import json
from pathlib import Path

from vz.experiments import run_experiment

recipe = Path("examples/dogfood/hospital_floor_variation.vzexp.json")
spec = json.loads(recipe.read_text(encoding="utf-8"))
model = recipe.parent / spec.pop("model")
result = run_experiment(model, spec, out="hospital-variation", keep_traces=True)
```

The first argument accepts a model path or a Python factory. The shared versioned `spec` mapping uses the keys shown below, except that `model` is supplied as the first argument. `out` is optional in Python. `keep_traces` requires `out`. `ExperimentResult` exposes resolved settings, cases, per-replication metrics, case summaries, and mode-specific views as data with stable order.

```sh
vz experiment examples/dogfood/hospital_floor_variation.vzexp.json --out hospital-variation
```

The CLI accepts the same schema with a `model` file path relative to the recipe. It prints case and replication counts before running, a concise progress line per case, and a result summary on completion. It requires a fresh output directory and supports `--keep-traces`. Native Python models enter through the Python factory API. The CLI executes model code through the same trusted-file path as `vz run`.

```json
{
  "vz_experiment": 1,
  "model": "hospital_floor.vz.json",
  "mode": "variation",
  "until": 43200,
  "warmup": 2880,
  "seed": 202,
  "replications": 5,
  "inputs": {
    "night_doctors": {"kind": "pool", "id": "doctors", "path": ["schedule", 0, 1]}
  },
  "metrics": {
    "discharged": ["block", "discharged", "entries"],
    "left_without_being_seen": ["block", "lwbs", "entries"],
    "doctor_utilization": ["pool", "doctors", "utilization"]
  },
  "grid": {"night_doctors": [2, 3, 4, 5, 6]}
}
```

Use `baseline` for optional named overrides. Only `variation` accepts `grid`. A sampled `monte_carlo` case selection uses `sampling: {"draws": 8, "inputs": {"arrival_interval": {"dist": "tri", "args": [8, 10, 12]}}}`. A discrete sampler is `{"choices": [2, 3, 4]}`. Omit `sampling` for fixed-input Monte Carlo and supply at least two replications. Sensitivity uses `axes: {"night_doctors": [2, 3, 4, 5, 6], "beds": [6, 8, 10]}`. A Python input declaration is `{"default": 3}`. Require an explicit integer seed, a finite horizon and warmup with `0 <= warmup < until`, and a positive integer replication count. Reject unknown keys, empty case selections, duplicate axis values, and incompatible mode settings with a named location. One-case variation is valid.

## Results and failure behavior

- `results.json` contains the schema version, recipe, model path and SHA-256 for a file model, Vaurez version, seed, case inputs and seeds, available sample counts, means, 95% intervals, and per-mode summaries. Python factories are identified by module and qualified name, with source version tracked by the caller. Export resolved seeds as decimal strings to preserve integer precision for future browser consumers.
- `replications.csv` includes case ID, zero-based replication index, case seed, canonical JSON inputs, and one column per metric named `metric.<name>`. `summary.csv` has one row per displayed case and metric, plus the axis and baseline delta where applicable.
- Monte Carlo distributions show the observation count, median, and empirical 5th and 95th percentiles, using linear interpolation at zero-based rank `p * (n - 1)`. The CLI prints a compact histogram for each selected metric. The reported distribution of case means summarizes noisy estimates of conditional means. It does not estimate the predictive distribution of individual runs. A single finite value gives the same three quantiles.
- Version 1 selectors cover built-in numeric system, block, and pool metrics exposed by `stats.per_rep`. Validate selector names and identifiers against the built model and metric families. Preserve the existing count convention for known zero-event counts. Missing or undefined averages are JSON `null` and blank CSV cells. Report the number of finite observations. Leave the interval blank below two observations and report an undefined delta if either mean is missing. Always emit strict JSON.
- Reserve a fresh output directory before simulation. Keep result files temporary until their writes finish, then publish `results.json` last as the success marker. A failure exits nonzero, names the case and input values, preserves the existing model error and its context, and removes the invocation's partial files. A directory already in use is rejected. `ponytail:` Interrupted experiments start over. Add resumable case checkpoints only when real run times make them useful.

## Acceptance on hospital_floor

Use the existing hospital defaults and run each mode with seed 202, horizon 43,200 minutes, and warmup 2,880 minutes. The hospital dogfood notes and prior browser acceptance give a baseline for parity. Baseline means must come from the trace, with the documented seed-202 discharge counts `3910, 3905, 3860, 3848, 3880` for five replications and the 62 m courier route. Compare with a new ordinary `vz run` at the same settings. Treat the counts as an observed baseline to reproduce, not a target to tune the model toward.

- Variation sweeps night-shift doctor capacity from 2 through 6 with five replications each. The day and evening capacities remain 5 and 4. The 3-doctor case matches the ordinary run. Report actual discharges, LWBS, `get_bed` wait, and doctor utilization.
- Fixed-input Monte Carlo returns those same five baseline replication observations plus distribution summaries. Sampled Monte Carlo uses eight triangular draws of mean interarrival minutes over `[8, 10, 12]` and three replications per draw. Repeat the experiment and compare draws, case seeds and results. Independently rebuild one draw from its saved mean and seed and compare its trace and metrics.
- Sensitivity uses night doctors `[2, 3, 4, 5, 6]` and beds `[6, 8, 10]`, five replications per distinct case. Expect seven distinct cases, with two displayed baseline points and zero baseline deltas. Check the 4-doctor point against the variation case using the same inputs and seeds, and the 10-bed point against a direct run with baseline doctors.
- Exercise the Python API and CLI on the same file recipes in all three modes and compare normalized records. Exercise the native Python factory API on a deterministic fixture with a known answer. Existing golden traces and Python/file dogfood pairs remain byte-identical to the pre-change `main` where the model, runtime, and seeds are identical. Record results in the dogfood notes.

Optimization, calibration, RL, distributed execution, confidence-based stopping, and the editor tab are later work.

## Built

Built on 2026-12-11 in `src/vz/experiments.py` and `cmd_experiment` in `src/vz/cli.py`, in the plan's order. Results on the hospital: `docs/dogfood/hospital_floor-experiments.md`. Where the build departs from the text above, or settles what it left open:

- **Not every bad value is found before the first case runs.** Each value of a grid, an axis, a baseline, a choice list, and each sampled draw is put alone into the document as the file holds it (not with the recipe's `baseline` overrides applied) and checked with `modelfile.problems`, which runs no code and checks each field by itself. That catches what the catalog knows (a schedule entry that is not an int, a flag where a number goes). What only a constructor or a run refuses (2.5 units of capacity, a negative mean, a port left open) is found when its case is built, and the error names the case and its inputs. Earlier cases have run by then; their files are removed with the rest.
- **A block metric must be one its block's type measures.** `mean_wait` exists only at Service and Seize, `preemptions` and the `share_*` states only at Service, `fraction_open` only at Hold, `mean_distance` and `mean_speed` only at Move. Asking one of another block is an error naming the block and its type, before any run for a model file and before the first run for a factory (from the first built model). A metric its block does measure that had nothing to measure is still missing, not an error. Added after the review of PR #21, which found such a recipe ran every case and returned an empty column.
- **An output folder that cannot be made or written** (a read-only place, a full disk) is an `out:` error in one line, and what the run wrote is removed.
- **A value is a number or a flag.** A choice name such as a queue discipline is a string and cannot be bound in v1, though the design's "scalar" could be read to include it. A float may go where the file holds an int and the other way round; the model's own check then decides (so `tri` on a schedule entry is refused at draw 0, naming the input).
- **`warmup` may be left out** and is then 0, as in `vz run`. `until`, `seed`, and `replications` are required.
- **An empty directory counts as fresh.** `out` may be a path that does not exist or an empty directory. On failure a directory the run made is removed; one that was there is emptied and kept.
- **Seeds are decimal strings in the Python result too.** `ExperimentResult.data` is exactly what `results.json` holds, so one record serves both and they compare equal after a JSON round trip. `int(case["seed"])` gives the number.
- **Summary rows carry `lo` and `hi`** beside `mean` and `half`. A Monte Carlo distribution also carries a ten-bin histogram (one bin when every value is equal), which is what the CLI prints.
- **Sensitivity shows axis points only.** The baseline is always case 0 in `cases` and in `replications.csv`. It has summary rows only on an axis whose list holds its value, so an axis that leaves it out still has deltas against it but no baseline row.
- **`run_experiment` takes two callbacks** beyond the design's signature: `start(cases, replications)` once the recipe is checked, and `progress(case)` after each case. The CLI prints from them.
- **The model file is read twice,** once for its SHA-256 and once by `modelfile.read`. Marked `ponytail:` in the code.
- **A recipe's `model` must end in `.vz.json`.** The recipe's own name is free; the examples use `.vzexp.json`.
- **`uniform` and `tri` take their arguments in rising order** (`[low, high]`, `[low, mode, high]`), and `draws` may be 1.
- **Test files are `tests/experiments/test_exp_runner.py`, `test_exp_modelfile.py`, `test_exp_cli.py`,** not the plan's `test_runner.py`, `test_modelfile.py`, `test_cli.py`: the test folders are not packages, so two files named `test_cli.py` cannot both be collected.
- **Cases run one at a time** in one process, as designed. The four hospital recipes take 6 to 35 seconds each.

## Reference

- [AnyLogic Parameter Variation](https://anylogic.help/anylogic/experiments/parameter-variation.html)
- [AnyLogic fixed-input and sampled-input Monte Carlo](https://anylogic.help/online/anylogic/experiments/about.html#experiment-types)
- [AnyLogic Sensitivity Analysis](https://anylogic.help/anylogic/experiments/sensitivity-analysis-experiment.html)
- [Phase 6 implementation plan](../plans/2026-12-11-experiments.md)
