# hospital_floor: experiments against what was expected

Model: `examples/dogfood/hospital_floor.vz.json`, unchanged. Four recipes beside it, each run with seed 202, until 43200, warmup 2880:

| Recipe | Mode | Cases x replications |
|---|---|---|
| `hospital_floor_variation.vzexp.json` | Parameter Variation: night doctors 2 to 6 | 5 x 5 = 25 |
| `hospital_floor_monte_carlo.vzexp.json` | Monte Carlo, fixed inputs | 1 x 5 = 5 |
| `hospital_floor_monte_carlo_sampled.vzexp.json` | Monte Carlo, mean interarrival drawn from tri(8, 10, 12) | 8 x 3 = 24 |
| `hospital_floor_sensitivity.vzexp.json` | Sensitivity: night doctors 2 to 6, beds 6, 8, 10 | 7 x 5 = 35 |

Inputs: `night_doctors` is `pools[doctors].schedule[0][1]` (3 in the file; day and evening stay 5 and 4), `beds` is `pools[beds].capacity` (8), `arrival_interval` is `blocks[arrivals].interarrival.args[0]` (10.0). Metrics: `discharged` and `left_without_being_seen` are the entries of the two sinks, `bed_wait` is the mean wait at `get_bed`, `doctor_utilization` is the doctors' pool.

## EXPECTED

Written on 2026-12-11 before the runs below were made. While building the runner I had already run each recipe once and seen its table, so the directions are not blind guesses; the exact checks are what count, and they were fixed by the design before any code existed.

Must hold exactly, or the runner is wrong:

1. The 3-doctor case of the variation, the one case of the fixed Monte Carlo, and the baseline of the sensitivity are the same run as `vz run examples/dogfood/hospital_floor.vz.json --until 43200 --warmup 2880 --reps 5 --seed 202`: the same trace rows, the same header, the same four metrics in every replication.
2. That run's discharges after warmup are 3910, 3905, 3860, 3848, 3880 (the browser acceptance of 2026-12-11), and its courier walks 62 m (`docs/dogfood/hospital_floor.md`).
3. The sampled Monte Carlo, run twice, gives the same eight draws, the same eight case seeds, and the same results. One draw, rebuilt by hand from its saved mean and seed, gives the kept trace and metrics.
4. The sensitivity has seven distinct cases. The baseline shows twice, once per axis, with every delta 0. Its 4-doctor point equals the variation's 4-doctor case. Its 10-bed point equals a direct run of the file with 10 beds.
5. The Python API and the CLI give the same records for every recipe.
6. `hospital_floor.vz.json` is byte for byte what it was.

Guesses about the hospital, which may miss:

- Night doctors are the bottleneck the first dogfood run found (`docs/dogfood/hospital_floor.md`: 90 of 122 who left arrived at night). So 2 doctors should be much worse than 3, and 4 clearly better. Past 4 I expect little: the night load is about 2.97 doctors.
- Beds matter less than night doctors over these ranges: patients wait in beds for a doctor, so more beds mostly move the wait. 6 beds worse than 8, 10 a little better.
- Doctor utilization falls as night doctors are added (same work, more capacity) and barely moves with beds.
- A shorter mean interarrival (more patients) raises discharges, leavers, and the bed wait together; over tri(8, 10, 12) the case means of discharges should span roughly 3,400 to 4,300.

## GOT

Run on 2026-12-11 at branch commit `92f512a`, the last one that changed code (it holds the fixes from the review of PR #21), on a clean checkout: each recipe through `vz experiment ... --out <dir> --keep-traces`, then again through `run_experiment`. The same runs at the earlier code commits `4c7e4c5`, `7dbb60d`, and `3336b30` printed the same check output, byte for byte. Output and kept traces went to a temp folder (`/tmp/vz10-exp/final/<recipe>`), not into the repo. Wall time on an idle machine: variation 25 s, fixed Monte Carlo 5 s, sampled Monte Carlo 23 s, sensitivity 35 s.

### The exact checks

All held: 40 of 40 comparisons.

| Check | Result |
|---|---|
| 1. Baseline is the ordinary run | Variation case 1, fixed Monte Carlo case 0, and sensitivity case 0 each equal a fresh `vz run ... --out hospital-baseline.parquet`: 853,400 rows, the same header, the same four metrics in all five replications. |
| 2. Known baseline numbers | Discharges 3910, 3905, 3860, 3848, 3880 (mean 3880.6); courier walk 62 m in every replication. |
| 3. Sampled Monte Carlo repeats | The second run gave the same eight draws, the same eight seeds, and equal records. Draw 5 (mean 9.8608852453665, seed 3912242165397851591119189144151234071) rebuilt by hand from the model file gave the kept trace, rows and header, and the same metrics. |
| 4. Sensitivity | Seven distinct cases. The baseline shows on both axes, all eight deltas 0. The 4-doctor point equals variation case 2 (metrics, seed, trace). The 10-bed point equals a direct run of the file with 10 beds (trace and metrics). |
| 5. API and CLI | Equal records for all four recipes at the full settings (the model path aside), and in the suite at reduced settings (until 1500, warmup 200, 2 replications), where the two CSV files are also byte-equal. |
| 6. Model file | SHA-256 unchanged after all runs. |

Counts in `replications.csv`: 25, 5, 24, 35. Every `results.json`, `replications.csv`, and `summary.csv` read back to the same records without rerunning anything.

### Parameter Variation: night doctors

Mean ± 95% interval over 5 replications, seed 202 in every case.

| Night doctors | Discharged | Left without being seen | Bed wait (min) | Doctor utilization |
|---|---|---|---|---|
| 2 | 3632.6 ± 32 | 412.6 ± 45 | 10.61 ± 1.2 | 0.754 ± 0.012 |
| 3 (the file) | 3880.6 ± 34 | 121.6 ± 28 | 3.468 ± 0.97 | 0.727 ± 0.010 |
| 4 | 3951.0 ± 94 | 69.8 ± 22 | 2.120 ± 0.52 | 0.675 ± 0.020 |
| 5 | 3949.2 ± 59 | 70.2 ± 22 | 2.141 ± 0.78 | 0.627 ± 0.018 |
| 6 | 3950.8 ± 59 | 71.6 ± 24 | 2.174 ± 0.83 | 0.586 ± 0.017 |

### Monte Carlo, fixed inputs

One case, the five baseline replications. Per replication: discharged 3910, 3905, 3860, 3848, 3880; left 122, 110, 157, 124, 95; bed wait 3.439, 2.690, 4.440, 4.046, 2.725; doctor utilization 0.7382, 0.7266, 0.7275, 0.7257, 0.7153.

| Metric | n | 5th percentile | Median | 95th percentile |
|---|---|---|---|---|
| Discharged | 5 | 3850.4 | 3880 | 3909 |
| Left without being seen | 5 | 98 | 122 | 150.4 |
| Bed wait | 5 | 2.697 | 3.439 | 4.361 |
| Doctor utilization | 5 | 0.7174 | 0.7266 | 0.7361 |

### Monte Carlo, sampled mean interarrival

Eight draws from tri(8, 10, 12), 3 replications each, each draw on its own seed.

| Draw | Mean interarrival | Discharged | Left without being seen | Bed wait | Doctor utilization |
|---|---|---|---|---|---|
| 0 | 9.9694 | 3885.3 ± 135 | 143.7 ± 18 | 3.661 ± 0.042 | 0.723 ± 0.022 |
| 1 | 10.5665 | 3753.7 ± 104 | 83.3 ± 56 | 2.687 ± 2.4 | 0.693 ± 0.007 |
| 2 | 11.7074 | 3463.7 ± 92 | 35.3 ± 29 | 1.309 ± 0.90 | 0.639 ± 0.026 |
| 3 | 11.2595 | 3583.7 ± 127 | 66.7 ± 27 | 1.981 ± 0.95 | 0.663 ± 0.028 |
| 4 | 9.8368 | 3892.0 ± 155 | 128.3 ± 38 | 3.614 ± 0.50 | 0.726 ± 0.023 |
| 5 | 9.8609 | 3964.3 ± 143 | 161.3 ± 81 | 4.670 ± 0.94 | 0.751 ± 0.032 |
| 6 | 8.8691 | 4195.0 ± 17 | 286.3 ± 73 | 7.100 ± 3.6 | 0.790 ± 0.023 |
| 7 | 10.7794 | 3647.0 ± 120 | 80.7 ± 94 | 2.425 ± 2.9 | 0.679 ± 0.042 |

Distribution of the eight case means (not of single runs):

| Metric | n | 5th percentile | Median | 95th percentile |
|---|---|---|---|---|
| Discharged | 8 | 3505.7 | 3819.5 | 4114.3 |
| Left without being seen | 8 | 46.3 | 105.8 | 242.6 |
| Bed wait | 8 | 1.544 | 3.150 | 6.249 |
| Doctor utilization | 8 | 0.6476 | 0.7081 | 0.7764 |

### Sensitivity: night doctors and beds

Baseline: 3 night doctors, 8 beds. Each cell is the mean, then in brackets the mean less the baseline mean. The intervals are those of the variation table for the doctors; for beds they are ± 80, ± 53, ± 1.1, ± 0.020 at 6 beds and ± 80, ± 30, ± 1.0, ± 0.019 at 10.

| Axis | Value | Discharged | Left without being seen | Bed wait | Doctor utilization |
|---|---|---|---|---|---|
| beds | 6 | 3818.4 (-62.2) | 201.0 (+79.4) | 5.635 (+2.167) | 0.7224 (-0.0043) |
| beds | 8 | 3880.6 (0) | 121.6 (0) | 3.468 (0) | 0.7267 (0) |
| beds | 10 | 3914.8 (+34.2) | 102.4 (-19.2) | 2.588 (-0.880) | 0.7298 (+0.0031) |
| night doctors | 2 | 3632.6 (-248.0) | 412.6 (+291.0) | 10.614 (+7.146) | 0.7542 (+0.0275) |
| night doctors | 3 | 3880.6 (0) | 121.6 (0) | 3.468 (0) | 0.7267 (0) |
| night doctors | 4 | 3951.0 (+70.4) | 69.8 (-51.8) | 2.120 (-1.348) | 0.6754 (-0.0513) |
| night doctors | 5 | 3949.2 (+68.6) | 70.2 (-51.4) | 2.141 (-1.327) | 0.6267 (-0.1000) |
| night doctors | 6 | 3950.8 (+70.2) | 71.6 (-50.0) | 2.174 (-1.294) | 0.5864 (-0.1402) |

### The guesses

| Guess | Got | |
|---|---|---|
| 2 night doctors much worse, 4 clearly better, little past 4 | Leavers 413, 122, 70, 70, 72 for 2 to 6 doctors | as expected |
| Beds matter less than night doctors | Losing 2 beds costs 62 discharges and adds 79 leavers; losing 1 night doctor costs 248 and adds 291. Adding: 10 beds gives +34 discharges, a 4th night doctor +70, both inside their own intervals. | as expected on the way down; on the way up the two cannot be told apart |
| Utilization falls with doctors, barely moves with beds | 0.754 down to 0.586 across doctors; 0.722 to 0.730 across beds | as expected |
| Shorter interarrival raises discharges, leavers, and bed wait; case means of discharges span about 3,400 to 4,300 | They rise together; means span 3,464 to 4,195 | as expected |

### What the experiments showed

The fourth night doctor is the whole gain. It cuts the people who leave unseen from 122 to 70 and the bed wait from 3.5 to 2.1 minutes; a fifth and a sixth add nothing and only lower utilization. This agrees with the first dogfood run, which traced the leavers to the night shift.

Two things to read with care, neither a fault of the runner:

- Past 4 doctors the means are not monotone (leavers 69.8, 70.2, 71.6; discharges 3951.0, 3949.2, 3950.8). The differences are far inside the intervals. Every case has seed 202, but adding a doctor changes the order of events, so the same seed is not the same patients; the design says so, and this is what it looks like.
- With 3 replications a sampled draw's interval can be as wide as its mean (leavers 80.7 ± 94 at draw 7). The distribution over draws is of these noisy means, so its tails are wider than the truth. More replications per draw would narrow it; the recipe keeps the design's 3.

## Findings

None against the engine or the runner. For the tools:

- A sensitivity delta has no interval of its own. Each point's interval belongs to its mean, as designed; a reader comparing +34 discharges with ± 80 has to do it by eye. A Welch interval on the delta (`stats.welch` exists) would be an honest addition.
- `night_doctors: 0` is a valid model and runs (13 discharged in 600 minutes). Nothing stops a recipe from asking for a hospital with no doctors at night.
- A value only a constructor refuses (0 beds, 2.5 beds) is found at its case, after earlier cases have run. On these recipes that costs at most a few cases' time.
