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

To be filled from the runs at the final branch head.
