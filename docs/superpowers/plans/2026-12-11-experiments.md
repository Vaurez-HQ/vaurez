# Phase 6 experiments implementation plan

Date 2026-12-11  
Base `main` at `45cca28`  
[Phase 6 design](../specs/2026-12-11-experiments-design.md)

Build in the order below. Start each slice with a failing test at the intended boundary. Record departures from the design and the reason in the spec. Keep experiment code outside the event engine.

## 1. Land one Parameter Variation run through the Python API

**Files:** `src/vz/experiments.py` and `tests/experiments/test_runner.py`. Split the module only if the implementation needs it.

1. Add a tiny deterministic factory that returns a new seeded source, delay, and sink model. Write a test for a two-input grid with two replications per case. Assert complete input maps, exact order, one factory call per case, record counts, and known metrics.
2. Add versioned recipe validation and the variation case generator. Test default propagation, explicit baseline overrides, repeated and unknown axes, empty products, invalid seeds/times/counts, bool versus integer, and unavailable metrics. Use one validation path for all entry points.
3. Implement `run_experiment` and the common case loop. Reuse `Model.run`, `stats.per_rep`, and `stats.estimate`. Assert case seeds, zero-based replication indices, progress after successful cases, distinction between zero counts and missing metrics, and no changes to ordinary trace metadata.
4. Check a deterministic and a stochastic fixture directly through `Model.run` with the same settings. Compare selected metrics per replication. Exercise a failing factory and a failing block, preserving the original error context.

**Gate:** The API can vary inputs of a native Python model and return independently checked results.

## 2. Run a model-file experiment through the CLI

**Files:** `src/vz/experiments.py`, `src/vz/cli.py`, `tests/experiments/test_modelfile.py`, and `tests/experiments/test_cli.py`.

1. Add the named model-field adapter. Test target resolution by stable block or pool ID, nested schedule and distribution fields, wrong ID and index, duplicate targets, invalid numbers, and protected identity/code fields. Verify the base document and original file remain equal before and after successive builds.
2. Add strict recipe loading and `vz experiment RECIPE --out DIR [--keep-traces]`. Use existing `vz.modelfile.read` and `build` for model files. Validate paths relative to recipes and invoke the same API as the direct call. Test from a working directory other than the recipe's.
3. Write versioned JSON and replication and summary CSV outputs. Test row ordering, round-trip parsing, exact scalar values including semantically distinct values, nullable fields, existing output protection, and cleanup after a case fails partway through. Reopen a retained Parquet trace with the ordinary trace reader, recompute one metric, and compare with JSON and CSV. Use `results.json` as the completion marker.
4. Add a hospital variation recipe. With a reduced run length for routine CI, run the real CLI and Python API and compare the normalized records. With the documented full settings, check the baseline case against ordinary `vz run` as a one-off verification.

**Gate:** The CLI runs the hospital grid from a separate recipe, with read-back results and an intact model file.

## 3. Add both Monte Carlo forms

**Files:** shared experiment module, `tests/experiments/test_monte_carlo.py`, and two example recipes under `examples/dogfood/`.

1. Fixed-input Monte Carlo expands to one case. Use a fixture with stochastic event times, prove raw observations match ordinary seeded replications, and test counts, exact quantile interpolation and a constant histogram.
2. Add sampled-case generation using existing uniform and triangular distributions and discrete choices. Write tests for stable input ordering and seeds, independence of sampling from each model run, type and parameter validation, and fresh runs for repeated realized values.
3. Verify that aggregate distributions have one observation per finite draw mean. Test missing results and a fixture where pooling raw replications produces a different distribution. Check ordered raw records against a direct run of one saved draw.
4. Run the fixed-input baseline and sampled hospital recipes. Save actual input draws, sample counts, quantiles, and one trace/metric cross-check in the dogfood notes.

**Gate:** The CLI presents a distribution of outcomes in both modes, and saved inputs and seeds reproduce a sampled case.

## 4. Add one-at-a-time Sensitivity Analysis

**Files:** shared experiment module, `tests/experiments/test_sensitivity.py`, and one hospital sensitivity recipe.

1. In a deterministic test model with two interacting inputs, assert that only the named input changes within an axis. Verify baseline reuse across axes, model run count, equal case seeds, and exact per-point deltas. Include cases whose axis omits the baseline and whose metric is missing.
2. Add per-axis response summaries to the same result schema and CSV writer. Test Python/CLI parity and repeated baseline references without duplicate simulations. Display metric, tested value, mean, interval, and baseline delta.
3. Run the two-axis hospital recipe with five replications per case. Check all seven cases, exact baseline reuse, the 4-doctor point against variation, and the 10-bed point against a direct run.

**Gate:** The hospital sensitivity report shows two independent responses with auditable baseline and tested inputs.

## 5. Verify the full user workflow and record results

1. Supply four working recipes next to `hospital_floor.vz.json`: variation, fixed-input Monte Carlo, sampled-input Monte Carlo, and sensitivity. Document the command, the input bindings, output schema, and an example Python factory. Add the experiment sections to the README and core spec, with the editor tab deferred.
2. Record expectations before collecting results in `docs/dogfood/hospital_floor-experiments.md`. Then run the four full recipes from a clean checkout at the final branch head using seed 202, horizon 43,200 and warmup 2,880. Run variation and sensitivity with `--keep-traces` for parity checks, and retain sampled traces as needed for one draw check. Record case and replication counts, observed metrics, output locations used for verification, and anomalies. Also run each recipe at reduced settings through both the Python API and the CLI and compare the result records. The user-visible count checks are 25 replications for variation, 5 for fixed-input Monte Carlo, 24 for sampled Monte Carlo, and 35 for sensitivity.
3. Run an ordinary baseline through `vz run examples/dogfood/hospital_floor.vz.json --until 43200 --warmup 2880 --reps 5 --seed 202 --out hospital-baseline.parquet`. Compare its rows and header with the retained baseline case. Compare all selected metrics for that case, including the raw discharge counts and mean from the same warmup window. Run fixed-seed alternatives only if needed to explain a discrepancy. Never change seeds to get a passing result.
4. Confirm an invalid recipe or field target fails through the real CLI before any model code executes. Confirm a runtime error produces a case-specific message and no success marker. Confirm the source models remain unchanged. Verify the output reader can interpret every JSON and CSV variant without re-running the model.
5. Run `uv run pytest -q` and `uv run vz validate`. Expect zero `FAIL` from analytical validation. Check the golden trace suite and the Python/file model pairs. Compare dogfood trace bytes against the pre-change main at identical run settings since this introduces a new way to run models. If any source change affects a current entry point, cover it with a focused regression check. Add a brief dated `BUILD-LOG.md` entry with the findings and verification.

**Done:** All three modes run through one implementation, the hospital results agree with ordinary runs and retained traces, and the docs contain working examples. The editor tab is a later phase.
