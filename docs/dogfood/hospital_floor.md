# hospital_floor: results against what was expected

Model: `examples/dogfood/hospital_floor.py` (and its `.vz.json` twin). EXPECTED is in its docstring, written before the first run. Run on 2026-12-06: until 43200, warmup 2880, 5 replications, seeds 202, 11, and 13; numbers below are seed 13, the others agree within their intervals.

| What | Expected | Got | |
|---|---|---|---|
| Distance per discharged patient | 86.0 exactly | 86 ± 0 | as expected |
| Lab sample's walk | 62 m, 0.69 min | 62, 0.6889 | as expected |
| Time in `to_triage`, `to_waiting`, `to_bed`, `to_exit` | 0.053, 0.293, 0.293, 0.507 | 0.0534, 0.2938, 0.2939, 0.5066 | as expected |
| Time in `to_resus`, `resus_out` | 0.367, 0.56 | 0.3667, 0.5601 | as expected |
| Doctors busy | about 0.74 | 0.73 | as expected |
| Nurses busy | about 0.69 | 0.68 | as expected |
| Beds busy, of 8 | 3.5 to 5.5 | 4.5 | as expected |
| LWBS, acuity 4 and 5 | under 5% | 5.3% and 7.9% | **missed** |
| Throughput | about 0.1 less leavers | 0.097 | as expected |

Mean time in system is 58.6 minutes, of which about 1.15 is walking.

## The miss

I guessed few would leave, because patience now runs only while waiting for a bed. It runs longer than I thought, and at night. Looked at before anything was changed (seed 202, one replication):

- All 8 beds are busy 37% of the night shift, against 10% by day and 13% in the evening.
- Of 122 patients who left, 90 arrived at night.

Three doctors at night meet a load of about 2.97. Patients in beds wait for a doctor, so beds stay taken, so the waiting room fills, and the least severe wait there longest. The engine is doing what the model says; the guess was wrong. Nothing was tuned.

## What the floor showed

In a department 60 m long, walking is about 2% of a visit. The floor changes what you can see much more than what you measure. It would not be so with the lab in another building: the courier's walk is the one distance that could grow.

## Findings

None against the engine. For the tools: `vz run --by acuity` has no per-class distance, and nothing yet reports where on the floor time is spent (stage 4).
