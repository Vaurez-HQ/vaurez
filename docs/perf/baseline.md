# Performance baseline (Part B)

**Machine:** Apple M3, 16 GB, macOS, Python 3.12.13.
**Code:** branch `perf`, built on `fixes-a` at 183f7d5.

**Run:**
- `uv run python bench/throughput.py`
- `uv run python bench/scaling.py`
- `uv run python bench/stats_cost.py`

Each case runs in its own process, so peak RSS is that case's own. Raw output is in `throughput.out`, `scaling.out`, and `stats_cost.out`. Profiles are in `profile_stations100.txt` and `memory_breakdown.txt`.

**Timing caveat:** the first throughput run was about 2.8x slower across the board, because the laptop was busy. The tables below come from a clean rerun; row counts and Parquet sizes were identical in both runs. Timings can still move by about 2x with machine state, so compare runs made on the same night.

## Summary

| question | answer |
|---|---|
| raw speed | 360k to 490k trace rows per second for simple models, 280k to 370k for the factory line |
| trace on disk | 9 to 12 bytes per row (Parquet) |
| trace in memory | 160 B/row while recording, **378 B/row peak** while converting to Arrow, 71 B/row as the final Arrow table |
| breaking point (8 GB) | about **20M trace rows per run, all replications together**: the 1M-minute factory run (16.5M rows) peaks at 5.4 GB, and M/M/c at 21.6M rows peaks at 5.8 GB |
| worst slowdown | waiting requests: the dispatcher rescans every waiting request in every pool on every change. 1000 independent stations cannot finish 1000 time units in 15 minutes, and a backlog of 30k requests on one unit takes 283 s |
| tools on 10M rows | `summarize` 14 s (4.8 GB), `vz report` 58 s (176 MB of HTML), `vz trace` 2 s |

## Throughput (one replication)

| model | until | rows | wall s | rows/s | peak RSS MB | Parquet MB | B/row on disk |
|---|---|---|---|---|---|---|---|
| mm1 | 1,000 | 9,085 | 0.02 | 488,234 | 62 | 0.1 | 10.9 |
| mm1 | 10,000 | 90,645 | 0.19 | 478,182 | 103 | 1 | 11.5 |
| mm1 | 100,000 | 886,811 | 1.89 | 469,466 | 430 | 8.3 | 9.8 |
| mm1 | 1,000,000 | 8,830,863 | 18.6 | 476,016 | 3,270 | 81.7 | 9.7 |
| mmc_service | 1,000 | 21,696 | 0.05 | 452,840 | 67 | 0.2 | 12.1 |
| mmc_service | 10,000 | 217,242 | 0.56 | 390,053 | 169 | 2.4 | 11.6 |
| mmc_service | 100,000 | 2,161,435 | 5.34 | 404,527 | 861 | 22 | 10.7 |
| mmc_service | 1,000,000 | 21,587,726 | 59.8 | 360,812 | 5,806 | 217 | 10.6 |
| factory | 1,000 | 22,884 | 0.06 | 373,189 | 69 | 0.2 | 10.5 |
| factory | 10,000 | 167,925 | 0.45 | 373,523 | 152 | 1.6 | 10 |
| factory | 100,000 | 1,670,447 | 4.71 | 354,729 | 688 | 13.9 | 8.7 |
| factory | 1,000,000 | 16,484,908 | 59 | 279,577 | 5,402 | 137 | 8.7 |

Speed is flat with horizon. Memory grows linearly with trace rows and is the first wall.

## Scaling (1000 time units, except the backlog)

| sweep | n | rows | wall s | rows/s | peak RSS MB |
|---|---|---|---|---|---|
| stations (n independent Service lines, own pool each) | 10 | 64,314 | 0.31 | 208,750 | 77 |
| | 100 | 641,199 | 20.5 | 31,328 | 286 |
| | 1000 | | **timeout (> 900 s)** | | |
| pools (one Service, n alternative pools) | 10 | 63,986 | 0.17 | 373,485 | 77 |
| | 100 | 639,940 | 1.9 | 337,620 | 284 |
| | 1000 | 6,398,312 | 58.7 | 108,952 | 2,305 |
| backlog (n requests waiting on one unit) | 100 | 801 | 0.01 | 150,567 | 54 |
| | 1,000 | 8,001 | 0.3 | 26,847 | 57 |
| | 10,000 | 80,001 | 29.7 | 2,691 | 87 |
| | 30,000 | 240,001 | 283 | 849 | 151 |

- **Stations:** independent lines interfere. 10x more lines means 10x more events and also 10x more work per event, so the cost is quadratic in model size.
- **Backlog:** 3x the requests costs 9.5x the time, which is quadratic.

## Tools (M/M/1 traces)

| tool | rows | wall s | peak RSS MB | HTML MB |
|---|---|---|---|---|
| summarize | 979,302 | 1.2 | 792 | |
| vz report | 979,302 | 5.2 | 1,132 | 21.9 |
| vz trace (`--entity` then `--summary`) | 979,302 | 0.2 | 481 | |
| summarize | 9,748,700 | 13.7 | 4,768 | |
| vz report | 9,748,700 | 58.4 | 4,608 | 176 |
| vz trace | 9,748,700 | 1.9 | 3,877 | |

Peak RSS here includes generating the trace in the same process, so only the wall times are tool-only. `vz trace` stays in Arrow and is fast. `summarize` and `vz report` turn every row into Python tuples (`rows()`), and the report embeds every step point of every chart.

## Hot spots, ranked

1. **Dispatcher full scan (F25)** (`profile_stations100.txt`).
   - With 100 stations, 92% of run time is in `Dispatcher.run` and `_find`: 17.9M `_find` calls for 48k changes.
   - Every grant, release, capacity change, or repair re-sorts all pending requests of the whole model and tries each one, including requests for pools that did not change.
   - Cost per change is O(pending), so total cost is quadratic. Every model with many waiting requests hits this: the warehouse at night, a call center at peak, or many independent machines.
2. **Trace conversion memory** (`memory_breakdown.txt`).
   - Recording costs 160 B/row (a Python tuple per row with a JSON string).
   - `Recorder.table` then transposes with `zip(*rows)` and copies into lists before building Arrow arrays, so peak memory is 378 B/row. The final table needs only 71 B/row.
   - That peak is the 8 GB wall at about 20M rows. It also holds every replication at once.
3. **Stats and report in Python (F26).** `summarize` and the report walk every row as a Python tuple, several passes per metric family. That costs 14 s and 4.8 GB at 10M rows. The report HTML grows with trace size: 176 MB at 10M rows.
4. **Not measured as a hot spot:** `invariants.check` runs only in tests. The suite takes about 80 s in total, dominated by the analytical cases, which also run `summarize`.

## Recommendation (for an optimization plan, not done yet)

In order of payoff:

1. **Indexed dispatcher.**
   - Keep pending requests per pool, and on a change rescan only the requests that use a changed pool.
   - Within a group of identical requests (same options and `where`, same priority), check only the head. A failed head means the rest fail too.
   - Expected effect: the stations and backlog sweeps become linear (1000 stations in seconds, not over 15 minutes), and the warehouse drops from about 90 s toward 30 s.
   - Risk: the order of grants must stay identical. The golden traces and the Ciw oracle cover this, and byte-identical traces before and after are the acceptance test.
2. **Columnar, chunked recording.**
   - Append to per-column buffers and flush to an Arrow RecordBatch every 1M rows (or stream to Parquet per replication).
   - Expected effect: peak memory near 71 B/row plus one chunk, so the 8 GB wall moves from about 20M to about 100M rows. Recording should also get faster, since there's no per-row tuple and no transpose.
3. **Stats in Arrow, report downsampled.**
   - Compute counts and step integrals with `pyarrow.compute`, grouped per replication and block, instead of Python loops.
   - Have the report draw at most a few thousand points per chart.
   - Expected effect: `summarize` on 10M rows from 14 s to about 1 s, and report HTML capped at a few MB.

`bench/` is the before and after for each of these.
