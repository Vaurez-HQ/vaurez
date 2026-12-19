# bass: Vaurez statecharts against the Bass diffusion model

The acceptance of statecharts (Phase 8, stage 1). Spec: `docs/superpowers/specs/2026-12-19-statecharts-design.md`, "Acceptance: Bass diffusion".

Reference: Harshit's AnyLogic Bass diffusion model from the IE 305 lab 5 (`BassModel.alp`, and its "Phases 1 to 4" submission), read for its logic and numbers only; none of its files are in this repo. Its logic:

- A population of `Consumer` agents, each with a statechart: `PotentialUser` (initial) and `User`.
- `Ad`: PotentialUser to User at rate `AdEffectiveness` per day.
- `Contact`: an internal transition of User at rate `ContactRate` per day whose action is `sendToRandom("Buy")`.
- `WOM`: PotentialUser to User on the message `"Buy"`, with the guard `randomTrue(AdoptionFraction)`.
- Its numbers: 5000 consumers, AdEffectiveness 0.1, ContactRate 1, AdoptionFraction 0.1, 100 days. So p = 0.1 and q = ContactRate times AdoptionFraction = 0.1. They differ from the spec's N = 10,000, p = 0.01, q = 0.4, so by the spec the disk's numbers are the acceptance (case A); the spec's are run as well (case B, ContactRate 1 and AdoptionFraction 0.4).

The Vaurez model (`examples/dogfood/bass.py` and its twin `bass.vz.json`) is that statechart in Vaurez: `adoption` with `Potential` and `Adopter`; `ad` by rate `p`; `word_of_mouth` by the message `"buy"` with the guard `self.rng.random() < self.f`; `contact`, an internal transition of Adopter at rate `c` that sends `"buy"` to `self.population.random()` (anyone, the sender included, as a contact may land on an adopter). Main counts adopters in a traced var on each Adopter entry.

Theory. A potential adopter adopts by advertising at rate p and by word of mouth at rate c f A / N, where A adopters each contact a random one of N people. The mean field is dF/dt = (p + q F)(1 - F) with q = c f, whose solution from F(0) = 0 is the Bass curve F(t) = (1 - exp(-(p+q)t)) / (1 + (q/p) exp(-(p+q)t)).

## EXPECTED (written before the first run of Bass)

The statistical checks are at 99% on fixed seeds; a suspect result is checked on 3 seeds and reported, never tuned.

**1. Advertising only** (q = 0; in `tests/analytical/test_statechart_validation.py`). N = 100, p = 0.1, 400 replications. Adopters at t are Binomial(N, 1 - exp(-p t)), mean 18.127 at t = 2, 39.347 at t = 5, 63.212 at t = 10. The 99% t interval of the mean count over the 400 replications covers each, on seeds 1, 2, and 3. (These formulas were fixed in the test before it ran; this file was written after that test's first run and before any run of the Bass model. Recorded in BUILD-LOG.)

**2. Two state chain** (same test file). 20 agents flip A to B at rate 1 and back at rate 2; the stats' mean count in A over [5, 105] is 20 times 2 / 3 = 13.333. The 99% interval over 50 replications covers it, on seeds 1, 2, and 3.

**3. Full Bass** (`bench/bass.py`; a stated tolerance, not a statistical test: the agent model and the differential equation differ by a finite N term). The mean adopter count of 30 replications lies within 2% of N of N F(t) at the ten times 4, 8, ..., 40 days (40 days is the horizon to saturation: F(40) is 0.9997 in case A).

Case A (the disk's numbers: N = 5000, p = 0.1, q = 0.1; tolerance 100 adopters):

| t | 4 | 8 | 12 | 16 | 20 | 24 | 28 | 32 | 36 | 40 |
|---|---|---|---|---|---|---|---|---|---|---|
| N F(t) | 1899.7 | 3320.2 | 4168.3 | 4608.3 | 4820.1 | 4918.4 | 4963.2 | 4983.4 | 4992.5 | 4996.6 |

Case B (the spec's numbers: N = 10,000, p = 0.01, q = 0.4; tolerance 200 adopters):

| t | 4 | 8 | 12 | 16 | 20 | 24 | 28 | 32 | 36 | 40 |
|---|---|---|---|---|---|---|---|---|---|---|
| N F(t) | 920.2 | 3841.6 | 7683.7 | 9450.6 | 9888.6 | 9978.2 | 9995.8 | 9999.2 | 9999.8 | 10000.0 |

What I expect: both cases inside the tolerance at all ten times. If one is not, it is first run on two more seeds, and reported either way. The largest gap I expect is in case B's steep middle (t = 8 to 16), where a finite population lags the mean field a little.

**4. Triggers**: a small model per trigger with its trace worked out by hand, in the unit tests (`tests/unit/test_statechart_timed.py`, `test_statechart_signals.py`, `tests/golden/test_golden_statechart.py`): timeout, rate, condition, message, arrival, branch, composite, final, internal.

**6. Wall time**: stated below for each case, 30 replications; no limit is set. I expect under 2 minutes for case A.

The file and the Python model give the same rows on the same seed (`tests/modelfile/test_pairs.py`).

## Got

Run on 2026-12-19 with `uv run python bench/bass.py` (seed 1, 30 replications of 40 days each case), the first run of the Bass model:

Case A (the lab model's numbers: N 5000, p 0.1, q 0.1):

| t | N F(t) | Vaurez mean | gap | within 2% of N |
|---|---|---|---|---|
| 4 | 1899.7 | 1896.2 | -3.5 | yes |
| 8 | 3320.2 | 3319.8 | -0.4 | yes |
| 12 | 4168.3 | 4171.4 | +3.1 | yes |
| 16 | 4608.3 | 4606.6 | -1.7 | yes |
| 20 | 4820.1 | 4819.2 | -0.9 | yes |
| 24 | 4918.4 | 4916.7 | -1.6 | yes |
| 28 | 4963.2 | 4963.0 | -0.2 | yes |
| 32 | 4983.4 | 4983.0 | -0.4 | yes |
| 36 | 4992.5 | 4992.5 | -0.0 | yes |
| 40 | 4996.6 | 4996.3 | -0.4 | yes |

Largest gap 3.5 adopters of the 100 allowed. Wall time 34.2 s for the 30 replications (449,806 trace rows).

Case B (the spec's numbers: N 10,000, p 0.01, q 0.4):

| t | N F(t) | Vaurez mean | gap | within 2% of N |
|---|---|---|---|---|
| 4 | 920.2 | 920.0 | -0.2 | yes |
| 8 | 3841.6 | 3854.5 | +12.9 | yes |
| 12 | 7683.7 | 7706.8 | +23.1 | yes |
| 16 | 9450.6 | 9462.4 | +11.8 | yes |
| 20 | 9888.6 | 9891.1 | +2.5 | yes |
| 24 | 9978.2 | 9978.7 | +0.5 | yes |
| 28 | 9995.8 | 9995.4 | -0.4 | yes |
| 32 | 9999.2 | 9999.2 | +0.1 | yes |
| 36 | 9999.8 | 9999.7 | -0.1 | yes |
| 40 | 10000.0 | 10000.0 | -0.0 | yes |

Largest gap 23.1 adopters of the 200 allowed. Wall time 70.6 s for the 30 replications (900,028 trace rows).

Verdicts:

| Item | Check | Result |
|---|---|---|
| 1 | advertising only, Binomial mean at t 2, 5, 10, 99%, 400 replications | agrees on seeds 1, 2, 3 (first run) |
| 2 | two state chain, time share b / (a + b), 99%, 50 replications | agrees on seeds 1, 2, 3 (first run) |
| 3 | full Bass within 2% of N at ten times | case A agrees (largest gap 0.07% of N); case B agrees (0.23% of N) |
| 4 | every trigger with a hand-computed trace | passes (unit and golden tests) |
| 6 | wall time, 30 replications | 34.2 s (case A), 70.6 s (case B) on this machine |

Where I was wrong: I expected case B to lag the mean field in its steep middle; it ran slightly ahead (+23 at t = 12). The gap is a tenth of the tolerance, so it is reported and not chased. No result was suspect, so no second seed was needed for item 3.

## Rerun with a floor (statecharts stage 3, 2026-12-19)

Both twins now stand the people on a grid floor (100 wide, one metre apart, by index), so the replay shows them changing colour. The positions take no random number, so every adoption is drawn from the same numbers: with the `at` of each `create` row removed, the rows hash exactly as before the floor. `uv run python bench/bass.py` on seed 1 gives tables identical to the two above, row for row (largest gaps 3.5 and 23.1 adopters), so items 1 to 4 and 6 hold as written. Wall time this run: 42.2 s (case A) and 86.1 s (case B), the machine also running other work.

## Half adoption time (charts and data stage 1, 2026-12-19)

The acceptance of Phase 10's Output (spec `docs/superpowers/specs/2026-12-19-charts-data-design.md`, item 3). Bass gains an Output `half_adoption`: the time the N/2th person adopted (Main's `count_adopter` notes it in an untraced var, so no row changes), one number per replication.

Theory. The Bass curve reaches F = 1/2 at T = ln(2 + q/p) / (p + q). The finite N gap stated above is 2% of N in the adopter count; at T the curve climbs at N F'(T) = N (p + q/2) / 2 adopters a day, so 2% of N is a gap of 0.02 / F'(T) days.

### EXPECTED (written before the first run of the Output)

| Case | N | p | q | T (days) | F'(T) per day | gap allowed (days) |
|---|---|---|---|---|---|---|
| A (the lab model's numbers) | 5000 | 0.1 | 0.1 | 5.4931 | 0.075 | 0.2667 |
| B (the spec's numbers) | 10,000 | 0.01 | 0.4 | 9.1163 | 0.105 | 0.1905 |

The check: over 30 replications (seed 1, `bench/bass.py`), the 99% t interval of the mean half adoption time, widened by the gap allowed on each side, contains T. What I expect: case A's mean near 5.49 with a 99% half width near 0.05 days (a replication's count near T varies by about sqrt(N/4) = 35 adopters, which is 35 / 375 = 0.09 days); case B's mean a little below 9.12 (the curve above ran a few adopters ahead of the mean field from t = 8 to 16, which is about 0.02 days early) with a wider interval, near 0.1 days, since its slow start lets early chance carry through. Both pass. A suspect result is run on two more seeds and reported either way.

### Got

Run on 2026-12-19 with `uv run python bench/bass.py` (seed 1, 30 replications of 40 days each case), the first run of the Output:

| Case | mean (days) | 99% interval | T (closed form) | gap allowed | verdict |
|---|---|---|---|---|---|
| A | 5.4969 | [5.4415, 5.5523] | 5.4931 | 0.2667 | contains |
| B | 9.0924 | [9.0145, 9.1703] | 9.1163 | 0.1905 | contains |

Both 99% intervals contain T without the allowed gap. Case A came out as expected (mean 5.497, a half width of 0.055 days against the 0.05 I expected); case B's mean is 0.024 days early, as the curve's lead suggested, with a half width of 0.078 days (I expected about 0.1). Not suspect, so no second seed. The curve tables of this run are identical to the ones above, row for row; the only new rows are the 30 Output rows a case (449,836 and 900,058 rows). With them removed and seq renumbered, both twins' rows and header (without `graph.data`) hash as on `main` at `72b21aa`. Wall time this run: 35.7 s (case A) and 73.8 s (case B).

The file twin also has a Time Stack Chart of Potential and Adopter (`charts`), which the replay and report draw in stage 2.
