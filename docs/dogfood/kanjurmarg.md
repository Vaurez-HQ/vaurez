# kanjurmarg: Vaurez against the AnyLogic reference

The acceptance of the agent layer (Phase 7, stage 1). Spec: `docs/superpowers/specs/2026-12-19-agent-layer-design.md`, "Acceptance: Kanjurmarg".

Reference: the Kanjurmarg station FOB utilization model, an AnyLogic 8.8 model with the same logic in a Java engine (credit: github.com/biprabhanu/Kanjurmarg-simulation). Its files are not in this repo; only the numbers below are. Its logic, as read from its engine:

- Six independent Poisson streams of passengers, per minute: Naval Colony 10.00 in and 42.00 out, Huma 27.20 in and 50.00 out, Gandhi Nagar 33.33 in and 6.66 out, each times the demand multiplier (1.0, 1.1, 1.2).
- Each passenger takes a route at random, the same split at every entrance: direct to PF1 65.89/169.19, FOB 2 70.00/169.19, FOB 3 33.30/169.19. FOB 1 is closed.
- Each walks straight between way-points at 1.3 m/s: entrance (x 4), concourse (x 12), then PF1 (x 24) on the entrance's line, or along the concourse to the FOB's line, over the FOB deck (mid-point x 36), to PF2 (x 48) and its landing 6 m on. Entrances at y 16, 46, 78; FOB 2 at y 32, FOB 3 at y 62. Leaving passengers walk the same way in reverse.
- A crossing is counted when a passenger reaches the FOB mid-point within the hour. Utilization of a minute is its crossings over the FOB's capacity per minute (width times 60 passengers per metre per minute: FOB 2 321.6, FOB 3 360); the mean utilization is the mean of the 60 minutes.
- 60 minutes, empty start, no warm-up, 30 replications per scenario.

## EXPECTED (written before the first run)

The reference's 30 replications per scenario (AnyLogic batch results), mean and sample standard deviation:

| Scenario | FOB 2 crossings | FOB 3 crossings | Direct PF1 passengers | FOB 2 mean utilization % | FOB 3 mean utilization % |
|---|---|---|---|---|---|
| Baseline (1.0) | 4184.30 (sd 78.72) | 1993.80 (sd 46.17) | 3957.77 (sd 61.97) | 21.6848 (sd 0.4080) | 9.2306 (sd 0.2137) |
| +10% (1.1) | 4598.93 (sd 82.06) | 2191.17 (sd 52.41) | 4355.43 (sd 65.92) | 23.8336 (sd 0.4253) | 10.1443 (sd 0.2426) |
| +20% (1.2) | 5022.63 (sd 87.69) | 2387.80 (sd 55.37) | 4750.57 (sd 68.48) | 26.0294 (sd 0.4545) | 11.0546 (sd 0.2564) |

What I expect Vaurez to give: the same, within chance. Each number of the 15 is compared by Welch's two-sample t test (Vaurez's 30 replications against the reference's mean, sd, and n = 30); none may reject at 99%. Mean utilization is a fixed multiple of crossings (crossings / 60 / capacity times 100), so its test repeats the crossings test; the 15 comparisons are 9 independent ones. At 99% the chance that at least one of 9 rejects by luck alone is about 9%, so a rejection is first checked on 3 more seeds and reported, never tuned away.

The 90 runs (one Parameter Variation recipe, `examples/dogfood/kanjurmarg_scenarios.vzexp.json`) should finish in under 5 minutes.

## Got

Run on 2026-12-19 with `uv run python bench/kanjurmarg.py` (the recipe `examples/dogfood/kanjurmarg_scenarios.vzexp.json`, seed 1001, 30 replications a scenario, 60 minutes), after the fix described below:

| Scenario | Number | Reference mean (sd) | Vaurez mean (sd) | Welch t | 99% bound | Verdict |
|---|---|---|---|---|---|---|
| x1.0 | fob2_crossings | 4184 (78.72) | 4190 (65.16) | +0.28 | 2.67 | agrees |
| x1.0 | fob3_crossings | 1994 (46.17) | 1989 (40.08) | -0.44 | 2.67 | agrees |
| x1.0 | direct_pf1 | 3958 (61.97) | 3956 (63.05) | -0.12 | 2.66 | agrees |
| x1.0 | fob2_mean_util | 21.68 (0.408) | 21.71 (0.3377) | +0.28 | 2.67 | agrees |
| x1.0 | fob3_mean_util | 9.231 (0.2137) | 9.208 (0.1856) | -0.44 | 2.67 | agrees |
| x1.1 | fob2_crossings | 4599 (82.06) | 4608 (70.83) | +0.47 | 2.67 | agrees |
| x1.1 | fob3_crossings | 2191 (52.41) | 2182 (39.67) | -0.80 | 2.67 | agrees |
| x1.1 | direct_pf1 | 4355 (65.92) | 4354 (63.75) | -0.11 | 2.66 | agrees |
| x1.1 | fob2_mean_util | 23.83 (0.4253) | 23.88 (0.3671) | +0.47 | 2.67 | agrees |
| x1.1 | fob3_mean_util | 10.14 (0.2426) | 10.1 (0.1837) | -0.80 | 2.67 | agrees |
| x1.2 | fob2_crossings | 5023 (87.69) | 5024 (77.38) | +0.09 | 2.66 | agrees |
| x1.2 | fob3_crossings | 2388 (55.37) | 2381 (45.58) | -0.49 | 2.67 | agrees |
| x1.2 | direct_pf1 | 4751 (68.48) | 4748 (57.57) | -0.17 | 2.67 | agrees |
| x1.2 | fob2_mean_util | 26.03 (0.4545) | 26.04 (0.401) | +0.09 | 2.66 | agrees |
| x1.2 | fob3_mean_util | 11.05 (0.2564) | 11.03 (0.211) | -0.49 | 2.67 | agrees |

**0 of 15 reject at 99%.** On seeds 11 and 13 as well: 0 of 15 each (45 of 45 over the three seeds). The 90 runs take about 60 s on this machine (58 to 65 s over five runs), against the 5 minute limit. Each run is about 75,000 trace rows; most are passengers' `move` rows (five a passenger over an FOB, two to PF1).

### Against theory

Beyond the reference, the exact expectations follow from the model: crossings of an FOB are the sum over the six streams of rate times share times (60 less the walk to the mid-point, in minutes). Baseline: FOB 2 4167.6, FOB 3 1984.2, direct PF1 3953.4, all passengers 10151.4. Vaurez over 400 replications (seed 77): 4166.5, 1983.3, 3951.9, 10148.0, each within 0.7 standard errors. The reference's 30 seeds are about 1.2 standard errors high on FOB 2 (4184.3), and with common random numbers its three scenarios move together, so its high draw shows in all three.

### The miss, and what it was

The first run (seed 1001) agreed on all 15 numbers, but every crossing number was a little low (t from -0.7 to -1.9). Checked on 3 seeds as the rule says: seeds 11 and 13 rejected the baseline FOB 2 crossings (t -2.71 and -2.82). Against the theory above, 400 replications were far off (FOB 2 4144.7, z -7.2; FOB 3 z -5.5) while arrivals and the route split were exact. One passenger's rows showed why: a passenger leaving the station was created at the street entrance, not on the platform, and first walked 47 m to the top of the FOB before its real route began. The bug was in my model (`at=` in `arrive`), not in the engine and not in the reference. Fixed in both twins (`at=` is now the first way-point of the passenger's own route); nothing else was changed and no seed was chosen. The table above is after the fix.

Lesson for the acceptance: a first run that agrees is not proof. The theory check would have caught it before any reference was read.

## Findings

- Against the engine: none. Agents, rate events, `move_to`, `on_arrival`, removal, Main's vars, and the experiment over `params[multiplier]` did what the spec says.
- Against my model: the leaving passengers' start (above), fixed.
- For the tools: `vz run` prints Main's vars but no populations table yet, and the report has no Populations section; both are stage 2.

## Data elements and charts (charts and data stage 1, 2026-12-19)

The AnyLogic model has a Time Plot and a Histogram fed by two Histogram Data elements; the rebuild now has them too (spec `docs/superpowers/specs/2026-12-19-charts-data-design.md`, acceptance item 2). `minute` adds each minute's utilization to `fob2_util_hist` and `fob3_util_hist` (10 bins, range from the data) after setting the vars; the file's `charts` hold a Time Plot of `fob2_util` and `fob3_util` and a Histogram of the two Histogram Data. The replay and report draw them in stage 2.

- Per replication each Histogram Data holds 59 values (minutes 1 to 59, as above), equal one for one to the recorded `fob2_util` and `fob3_util` values, so its mean is theirs (`tests/modelfile/test_kanjurmarg_data.py`).
- The only new rows are those `custom` rows: with them removed and seq renumbered, both twins' rows and header (without `graph.data`) hash as on `main` at `72b21aa`.
- `uv run python bench/kanjurmarg.py` on seed 1001 gives the table above line for line: 15 of 15 agree at 99% (58.0 s).
