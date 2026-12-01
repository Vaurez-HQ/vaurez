# vz performance deep dive

This report is for an engineer who wants to make vz much faster, perhaps by 1000x on the common case. It says what vz does per event and what each part costs. It also gives the reference floors: the same model in plain Python, in Ciw, and in C. Each number comes from a script in `bench/` and can be rerun.

No optimization has been done. Every number describes the code at commit 5dae4e2, branch `perf`.

**Machine:** Apple M3 (8 cores), 16 GB, macOS, CPython 3.12.13, SimPy 4, pyarrow.

**Timing noise:** the same benchmark ran 2.8x slower in one session because the laptop was busy, and repeated runs vary by about 15 to 20%. Compare numbers taken in the same session, as ratios. Row counts, call counts, and byte sizes are deterministic.

**Where the raw data lives:**

| file | what |
|---|---|
| `docs/perf/baseline.md` | the first summary: throughput, scaling, tools |
| `docs/perf/throughput.out`, `scaling.out`, `stats_cost.out` | raw JSON lines from the three benches |
| `docs/perf/deep/profile_<model>.txt` | cProfile top 30 by own time, per model |
| `docs/perf/deep/layers.md` | own time grouped by layer, per model |
| `docs/perf/deep/micro.md` | microbenchmarks and object sizes |
| `docs/perf/deep/profile_tools.txt` | `summarize` and report profiles |
| `docs/perf/memory_breakdown.txt` | memory per trace row, by phase |
| `bench/floor/` | the reference floors: `mm1.c`, `mm1_pure.py`, `mm1_ciw.py` |

---

## 1. The headline numbers

### 1.1 The ladder for one model (M/M/1, lambda 0.9, mu 1)

| implementation | ns per trace row | rows per second | vs vz |
|---|---|---|---|
| vz today (SimPy, Python blocks, Python trace) | 2,100 to 2,500 | 400k to 475k | 1x |
| Ciw (pure Python DES, one record per customer) | about 660 row-equivalent (6,487 ns per customer) | | about 3.3x per customer |
| Hand-written Python loop: heapq plus typed `array` columns, no framework | 173 | 5.8M | **13x** |
| Hand-written C: binary heap, xorshift, columnar arrays, `-O2` | 7.0 at 1e6, **4.1 at 1e7** | 142M to 245M | **300x to 510x** |

**What the ladder says:**
- **Framework overhead:** 92% of vz's time is overhead that a plain Python loop doesn't pay (2,200 ns down to 173 ns).
- **The interpreter:** most of what's left goes when you leave CPython (173 ns down to 4 ns).
- **Getting to 1000x** on one replication needs a compiled kernel (about 500x). A second factor comes from either fewer rows per customer (section 6) or running replications in parallel on 8 cores (section 9). Section 9 has the arithmetic.

### 1.2 Throughput (one replication, clean run)

| model | until | rows | wall s | rows/s | peak RSS MB | Parquet MB | disk B/row |
|---|---|---|---|---|---|---|---|
| mm1 | 1e3 | 9,085 | 0.02 | 488,234 | 62 | 0.1 | 10.9 |
| mm1 | 1e4 | 90,645 | 0.19 | 478,182 | 103 | 1 | 11.5 |
| mm1 | 1e5 | 886,811 | 1.89 | 469,466 | 430 | 8.3 | 9.8 |
| mm1 | 1e6 | 8,830,863 | 18.6 | 476,016 | 3,270 | 81.7 | 9.7 |
| mmc_service (3 servers, Service block) | 1e3 | 21,696 | 0.05 | 452,840 | 67 | 0.2 | 12.1 |
| | 1e4 | 217,242 | 0.56 | 390,053 | 169 | 2.4 | 11.6 |
| | 1e5 | 2,161,435 | 5.34 | 404,527 | 861 | 22 | 10.7 |
| | 1e6 | 21,587,726 | 59.8 | 360,812 | 5,806 | 217 | 10.6 |
| factory (dogfood line, 5 stations, shifts, failures) | 1e3 | 22,884 | 0.06 | 373,189 | 69 | 0.2 | 10.5 |
| | 1e4 | 167,925 | 0.45 | 373,523 | 152 | 1.6 | 10 |
| | 1e5 | 1,670,447 | 4.71 | 354,729 | 688 | 13.9 | 8.7 |
| | 1e6 | 16,484,908 | 59 | 279,577 | 5,402 | 137 | 8.7 |

**Readings:**
- **Speed is flat with horizon.** No part of the run gets slower as the trace grows, until memory pressure: the factory drops to 280k rows/s at 1e6.
- **Memory grows linearly with rows:** about 270 to 370 bytes per row at peak, against 9 to 12 bytes per row on disk.
- **The 8 GB wall is about 20M to 25M trace rows per run.** This counts all replications together, because the recorder keeps every replication until the end.

### 1.3 Scaling (1000 time units unless noted)

| sweep | n | rows | wall s | rows/s | peak RSS MB |
|---|---|---|---|---|---|
| **stations**: n independent Source to Service (own 1-unit pool) to Sink lines, load 0.8 each | 10 | 64,314 | 0.31 | 208,750 | 77 |
| | 100 | 641,199 | 20.5 | 31,328 | 286 |
| | 1000 | | **> 900 (timeout)** | | |
| **pools**: one Service, n single-unit pools as alternatives, total load 0.8 | 10 | 63,986 | 0.17 | 373,485 | 77 |
| | 100 | 639,940 | 1.9 | 337,620 | 284 |
| | 1000 | 6,398,312 | 58.7 | 108,952 | 2,305 |
| **backlog**: n entities arrive at once and wait on 1 unit (until = n + 1) | 100 | 801 | 0.01 | 150,567 | 54 |
| | 1,000 | 8,001 | 0.3 | 26,847 | 57 |
| | 10,000 | 80,001 | 29.7 | 2,691 | 87 |
| | 30,000 | 240,001 | 283 | 849 | 151 |

**Readings:**
- **stations:** 10x more independent lines gives 10x more rows and 6.7x lower rows/s, so about 66x more time. That's quadratic in model size.
- **backlog:** 10x the requests (1k to 10k) gives 10x the rows and 100x the time. From 10k to 30k: 3x the rows and 9.5x the time. That's quadratic in waiting requests.
- **pools:** degrades more gently, because only one request is ever pending per entity and the pools are scanned in a list.

### 1.4 Tools (M/M/1 traces)

| tool | rows | wall s | ns per row | peak RSS MB (includes generating the trace) | HTML MB |
|---|---|---|---|---|---|
| `summarize` | 979k | 1.2 | 1,175 | 792 | |
| `vz report` | 979k | 5.2 | 5,050 | 1,132 | 21.9 |
| `vz trace` (`--entity` then `--summary`) | 979k | 0.2 | about 200 | 481 | |
| `summarize` | 9.75M | 13.7 | 1,405 | 4,768 | |
| `vz report` | 9.75M | 58.4 | 5,990 | 4,608 | 176 |
| `vz trace` | 9.75M | 1.9 | about 195 | 3,877 | |

`vz trace` stays in Arrow compute, which is why it's 7x to 30x faster than the tools that walk rows in Python.

---

## 2. Anatomy of one trace row (run time)

### 2.1 Counts per row (deterministic)

| model | rows | unprofiled ns/row | Python calls per row (profiled) | SimPy `step` per row | rows per entity |
|---|---|---|---|---|---|
| mm1 | 886,811 | 2,516 | 33.1 | 1.08 | 9.8 |
| mmc_service | 1,079,618 | 4,471 | 43.6 | 0.87 | 8.0 |
| factory | 852,511 | 4,430 | 32.6 | 1.20 | 55.5 |
| stations100 | 191,845 | 30,308 | 510.4 | | |
| backlog5000 | 40,001 | 197,755 | 3,464.1 | | 8 |

These unprofiled ns/row come from the profiling session and run slightly slower than section 1.2. Use them as ratios.

**Rule of thumb:** a healthy model costs about 33 to 44 Python calls and about one SimPy event per trace row. At about 20 to 60 ns per Python call, that's the 2 to 4 microseconds per row we see. The pathological models do 10x to 100x more calls per row, all in the dispatcher.

### 2.2 What the rows are (trace composition)

| model | composition of rows | rows with JSON data | avg data length |
|---|---|---|---|
| mm1 | exit 30.5%, enter 30.5%, create 10.2%, destroy 10.2%, **block 9.3%, unblock 9.3%** | 28.7% | 18 chars |
| mmc_service | exit 25%, enter 25%, create 12.5%, seize 12.5%, release 12.5%, destroy 12.5% | 12.5% | 31 |
| factory | exit 23.2%, enter 23.2%, seize 17.8%, release 17.8%, block 5.5%, unblock 5.5%, create 1.8%, destroy 1.8%, batch 1.6%, unbatch 1.6% | 16.3% | 17 |

**Readings:**
- **exit plus enter is about half of all rows.** Every move between blocks writes 2 rows, and the destination is always the source's connected target. A trace format could store a move as 1 row, or rebuild the pairs from the graph.
- **block and unblock are almost a fifth of M/M/1's rows.** A Queue always offers its head to the busy server, so every customer who has to wait writes a block row and an unblock row. They record a real state (the head is blocked), but most consumers don't need them.
- **create carries JSON** (`{"attrs": {...}, "type": "Entity"}`) on every arrival, even when it never changes.

### 2.3 Own time by layer (cProfile tottime)

cProfile adds a fixed cost per call, so the percentages overweight tiny functions; read them as an order of magnitude. Full tables are in `deep/layers.md`.

| layer | mm1 | mmc_service | factory | stations100 | backlog5000 |
|---|---|---|---|---|---|
| SimPy kernel (step, schedule, events, heapq, generator resume) | **33%** | 19% | **34%** | 3% | 0.4% |
| block logic (`blocks/*`, `core/block.py`) | 15% | 10% | 15% | 1% | 0.2% |
| builtins (isinstance, len, append, sorted, dict ops) | 11% | 15% | 10% | 22% (inside dispatcher loops) | 25% (same) |
| ports (offer, transfer, drain) | 12% | 7% | 9% | 1% | 0.1% |
| JSON (trace data, `traced_values`) | 12% | 8% | 5% | 1% | 0.2% |
| trace recording (`model.record`, `Recorder.add`) | 7% | 6% | 7% | 1% | 0.1% |
| trace to Arrow (`Recorder.table`) | 4% | 3% | 3% | 0.3% | 0% |
| callables and samplers (rng, arity dispatch) | 4% | 4% | 2% | 0.5% | 0% |
| **dispatcher** (`resources/dispatch.py`) | 0% | **25%** | 11% | **66%** | **70%** |
| pools and units (`resources/pool.py`, `Unit.available`) | | 3% | 4% | 5% | 5% |

### 2.4 Microbenchmarks: the building blocks of a row (best of 5, unprofiled)

| operation | ns | comment |
|---|---|---|
| empty Python for-loop iteration | 8.2 | interpreter floor |
| call of an empty lambda | 18.7 | each of the 33 to 44 calls per row costs at least this |
| build and append a 10-field row tuple | 85.7 | what `Recorder.add` does at minimum |
| `Recorder.add`, data None | 112.3 | the kind check plus the tuple append |
| `Recorder.add`, data a dict | 1,048.5 | **10x more: JSON encoding** |
| vz `dumps` (sort_keys, custom default) | 1,050.2 | `json.dumps(sort_keys=True, default=...)` |
| stdlib `json.dumps` of the same dict | 689.8 | sort_keys alone costs about 50% |
| `Entity.traced_values` (2 traced attrs) | **1,488.1** | walks the class MRO and `vars()` on every call; never cached. Called on every create row and every Split clone |
| `random.expovariate` | 73.5 | Mersenne Twister plus log, in C |
| one SimPy yielded `env.timeout` | 357.7 | schedule, heappush, heappop, generator resume, callbacks list |
| one SimPy `env.event().succeed()` then yield | 392.6 | |
| heappush plus heappop on a 1M heap (with tuple keys, random.random) | 1,355 | upper bound for a huge heap; SimPy's heap is small in these models |
| `Recorder.table` per row | 241.9 | `zip(*rows)`, `list(c)`, then `pa.array` per column |
| `pa.array` from a Python float list, per element | 5.4 | the Arrow part is cheap; the transpose is not |
| Parquet write per row (1M-row trace, in memory) | 152.1 | 9.7 B/row, 61 MB/s |
| Parquet read per row | 213.3 | 44 MB/s; small row groups and string columns |
| `table.to_pylist` per row (dicts) | 643.5 | |
| `vz.core.trace.rows` per row (tuples) | 334.6 | the iterator every stats pass uses |

### 2.5 The hot path of one M/M/1 customer

From `profile_mm1.txt`, per 886,811 rows (90,372 customers):

- `simpy.core.step`: 961,202 calls. `Event._resume`: 624,151 generator resumes.
- `ports.offer`: 271,115 calls. `ports.transfer`: 271,115, recursive through `drain`.
- `model.record`: 886,811 calls, one per row. `Recorder.add`: the same. `isinstance`: 4.6M calls, about 5 per row.
- `Entity.traced_values`: 90,372 calls (one per create row), 280 ms own time: **5.5 microseconds per create row**.
- JSON encoder internals: 254k calls, about 1 per 3.5 rows.
- `Queue._pump`: 172k resumes; `Delay._hold`: 271k; `Source._run`: 181k.

Each block hop goes through `offer`, `admits` (`can_accept` plus an optional `accept` callable via the arity-dispatching `call`), `transfer`, 2 `record` calls, 2 `_remove` and `contents.append` list operations, the `on_exit` and `on_enter` hook checks, `_entered` (which usually starts or wakes a SimPy process), and `_space_freed` with `drain`.

`Block.contents` is a Python list, so `_remove` costs O(contents) through `list.remove`. That's fine for small blocks but quadratic for a Queue holding thousands of entities. It isn't visible in these benches because the queues stay short.

---

## 3. The dispatcher: the one algorithmic bug

Code: `src/vz/resources/dispatch.py`, `Dispatcher.run`, `_find`, `_preempt`.

### 3.1 What it does

`run()` is called after every grant, release, capacity change, and repair, anywhere in the model. Each time it:
1. sorts all pending requests of the whole model by (-priority, seq). That's O(P log P), where P is the number of pending requests.
2. walks the sorted list. For each request it calls `_find`, which scans each pool's units to count the available ones (`[u for u in pool.units if u.available and fits]`). For a preempting request it may also call `_preempt`.
3. grants the first request that can be satisfied, then **restarts from step 1** (the `while True` loop) until a full pass grants nothing.

So one change that frees one unit costs O(P log P + P x U) for the pass that grants, plus O(P log P + P x U) for the final pass that finds nothing. Here U is the number of units in a request's pools.

### 3.2 Measured

| case | P (pending, typical) | changes (`run` calls) | `_find` calls | `_find` per change | sort key lambda calls |
|---|---|---|---|---|---|
| backlog 5000 | 5000 going down to 0 | 10,000 | **24,995,001** (about B squared) | 2,500 average | 37.5M |
| stations 100 (300 time units) | about 370 across 100 pools | 48,001 | **17,887,872** | 373 | 20.7M |
| mmc_service (50k time units) | small (M/M/3 queue) | 269,906 | 2,146,863 | 8 | 3.1M |

**backlog** is pure O(B²). The first request in FIFO order is the only one that could ever be granted, but each pass tries all of them.

**stations100** is O(stations²). A release in pool p7 re-tests every waiting request in pools p0 to p99, though none of them could have changed.

**Unprofiled time per `_find`** is about 350 to 480 ns. It builds a list comprehension over the pool's units and evaluates `u.available`, a property doing 3 attribute loads, per unit.

### 3.3 What a correct fast version must keep

The trace is the contract. Grant order and timing must not change, or the golden traces, the Ciw oracle cases, and the 27 analytical cases move. The semantics to preserve:
1. **Global order.** Among requests that can be satisfied, the one with the highest priority wins, and FIFO (`seq`) breaks ties. A small request may bypass a big one that can't be satisfied (tested: `test_a_small_request_bypasses_a_blocked_big_one`).
2. **One grant per pass.** After each grant the order is re-evaluated from the top, because a grant can make an earlier-rejected request satisfiable only through preemption. Ordinary grants only consume units.
3. **Alternatives in order.** The first option that can be satisfied wins. A multi-pool option is atomic.
4. **`where` filters.** Per request, or per option, possibly calling a user callable with the rng. Calling it a different number of times changes nothing unless the callable consumes rng draws. vz doesn't promise the call count, but if the callable draws from the rng, a different call count changes the trace.
5. **Preemption.** The victim is the lowest hold priority, then the latest seized, then the highest unit index. Eviction happens inside `run`, so a `_running` and `_dirty` re-entrance guard exists.
6. **Pending lists stay in arrival order** and sorting is stable, so `seq` never decides anything (shown by mutation testing).

### 3.4 Directions, with expected effect

- **Index pending requests by pool.** After a change in pool p, only requests that use p can newly succeed, because nothing else gained units. One pass over those, in global priority order, keeps the semantics. The stations sweep becomes O(changes x requests per pool), which is linear.
- **Group identical requests.** Same options, same `where` (or none), same priority, kept in FIFO order. Within a group, if the head can't be satisfied, nothing behind it can be either: same need, same pools, and a later seq. Checking only group heads makes the backlog O(1) per change.
- **Keep a count of available units per pool** (updated on grant, release, shift, fail, repair) instead of scanning units. With `where` filters, keep available units in an index-ordered set, so "lowest index first" stays O(log U).
- **Avoid the second, empty pass.** After a grant, only the pools touched by that grant can have changed, and a grant only removes availability.
- **Expected:** backlog 30k from 283 s to well under 1 s; stations 1000 finishing in seconds; mmc_service losing most of its 25% dispatcher share.

---

## 4. Memory: why 8 GB holds only about 20M rows

### 4.1 Measured (`memory_breakdown.txt`, M/M/1 with 4.42M rows)

| phase | RSS | bytes per row |
|---|---|---|
| baseline | 52 MB | |
| end of recording (`Recorder.rows`, a list of 10-tuples) | 728 MB | **160** |
| right after `Recorder.table` (tuples, transposed columns, lists, and Arrow all alive) | 1,647 MB | **378** |
| the final Arrow table alone | 298 MB | **71** |
| Parquet on disk | | **9.7** |

### 4.2 Where the 160 B/row goes

- **The row tuple:** 120 bytes (`sys.getsizeof` of a 10-tuple), plus the list slot (8).
- **The float `t`:** 24 bytes, a new object per row.
- **The ints:** `seq` (28 bytes; new above 256) and `entity` (28 bytes; new above 256).
- **Shared strings:** `kind`, `block`, and `port` are interned, so they share storage and cost only the pointer.
- **The JSON string** on 13% to 29% of rows: 52 bytes or more each.

That gives about 120 + 8 + 24 + 28 + 28 = about 210 B/row for a row with no data. The measured 160 B/row average is lower because small `seq` values and small entity ids are cached, and the allocator packs the objects.

### 4.3 Where the 378 B/row peak comes from

`Recorder.table`:

```python
cols = list(zip(*self.rows))                       # 10 new tuples of length N: 10 x 8 B per row = 80 B/row
arrays = [pa.array(list(c), type=f.type) ...]      # list(c) copies each column again: +8 B/row while it lives
```

While building, the row list (160), the transposed tuples (80), one list copy, and the growing Arrow columns (71) all live at once. Python's allocator also doesn't return freed memory to the OS promptly, so RSS stays high.

### 4.4 Other memory facts

- **All replications are held in one Recorder** until `run()` returns, so 10 replications of a 2M-row model reach the 20M-row wall.
- **The final Arrow table costs 71 B/row,** against 17 B/row in the C floor's typed columns:
  - 3 string columns (`kind`, `block`, `port`), each 4 B of offsets plus the bytes. They are not dictionary-encoded in memory.
  - 3 nullable int64 columns (`entity`, `unit`, `seq`), 1 int32, 1 float64, and 1 mostly-null string (`data`).
- **On disk it's 9.7 B/row,** because Parquet dictionary-encodes and compresses the repeated values.
- **The live model is small.** Entities cost about 296 B each including `__dict__`, and only live entities are held. A SimPy Timeout costs 48 B, plus its callbacks list.

### 4.5 Directions

- **Columnar recording:** one typed buffer per column (`array('d')`, `array('q')`, or Arrow builders), with a small int code for `kind`, `block`, and `port` (dictionary indexes into the graph, known before the run). The C floor shows 17 B/row is enough; Arrow dictionary columns would be about 30 B/row.
- **Flush in chunks** (for example every 1M rows, or per replication) to Arrow RecordBatches, or stream to a Parquet writer. Peak memory then becomes O(chunk) instead of O(run).
- **Encode JSON lazily, or store data as typed fields.** Most data payloads come from a closed set of shapes (`{"to": block}`, `{"reason": ...}`, `{"capacity": k}`), which could be typed columns or a struct.

---

## 5. SimPy: the kernel floor

**Measured:** one yielded `env.timeout` costs 358 ns, and an `event().succeed()` with its resume costs 393 ns. In the model profiles, SimPy's own code is 19% to 34% of run time, plus part of the builtins time.

**How it works per event:**
- SimPy allocates an `Event` object, pushes `(time, priority, eid, event)` onto a Python heap, pops it, and runs a Python list of callbacks.
- For processes, `_resume` calls `generator.send`, which re-enters a vz generator: `Source._run`, `Queue._pump`, `Delay._hold`, `Service._serve`, and so on.
- vz relies on SimPy's same-time ordering: insertion order by `eid`. The `env.timeout(0)` in the patience timer depends on it.

**Ordering a replacement kernel must keep:**
- **Same time:** events at equal time fire in scheduling order (FIFO by eid). URGENT events (process init and interrupts) go before NORMAL ones.
- **`AnyOf` and `|` conditions** (`ev | wake`, `timeout | wake`) are used in `Queue._pump`, the busy failure clock, and others.
- **`Process.interrupt`** with a cause is used for removal (`"removed"`), preemption, and Custom.
- **Stop time:** `env.run(until=...)` (simulated time), where events at exactly `until` are not processed.

**The bound:** in pure Python a hand loop gets to 173 ns per row with no framework (section 1.1). Re-implementing SimPy in Python gains at most about 2x to 3x on the kernel share. Real gains need the event loop and the block state machines in compiled code (section 9).

---

## 6. Trace volume: rows you may not need

| source of rows | share | idea |
|---|---|---|
| exit plus enter for every move | 46% to 61% | one `move` row (from, out port, to, in port), or store only exits and rebuild enters from the graph (the destination is fixed by the connection, except for reroutes) |
| block plus unblock for a Queue head offered to a busy server | 11% (factory) to 19% (M/M/1) | log blocking only when the upstream block is not a Queue, or derive the blocked state from contents and capacity |
| create JSON (`attrs`, `type`) | 10% of M/M/1 rows, 1.5 microseconds of `traced_values` plus 1 microsecond of JSON each | cache the traced field names per class, and write type and attrs as typed columns |
| seize plus release per unit | 25% (mmc) to 36% (factory) | needed for pool stats; could be one row per grant with a unit list |

**Payoff:** halving the rows per customer halves recording, memory, disk, and every stats pass.

**Constraint:** the trace is the single source of truth for stats, invariants, `vz trace`, and the coming replay UI. Any compaction must keep everything derivable, and `vz.invariants` must be rewritten to match.

---

## 7. Stats and report: Python over rows

**Measured on 976k rows** (`profile_tools.txt`):

| step | s | ns/row |
|---|---|---|
| `rows()` over the trace (tuples) | 0.19 | 197 |
| `per_rep` (every metric family) | 1.27 | 1,297 |
| `summarize` | 1.15 | 1,175 |
| `summarize` with `by` plus period bins | 1.72 | 1,762 |
| report: `contents` (block step series plus plotly figures) | 2.20 | 2,252 |
| report: `output_rate` | 0.20 | 201 |
| report: time-in-system histogram | 0.41 | 418 |
| report: per-replication charts | 1.13 | 1,162 |
| report: total | 4.93 | 5,050 |
| report HTML | 21.9 MB (plotly.js is 4.6 MB of it) | |

**Structure:**
- **`per_rep`:** reads all rows into Python tuples, groups them by replication, then runs 7 passes per replication: `_one_rep`, `_waits_rep`, `_stations_rep`, `_pools_rep`, `_vars_rep`, `_custom_rep`, and optionally `_by_rep` and `_bins_rep`.
- **`_one_rep`** alone is 0.70 s of own time on 1M rows (about 700 ns/row). It does dict lookups keyed by (entity, block), `max()` calls for warmup clipping (3.1M calls), and `json.loads` on create rows.
- **The report** calls `per_rep` again (for the replication charts), re-walks the rows for contents and departures, and embeds every step point in the HTML.

**Directions:**
- **Most metrics are group-bys and step-function integrals.** Counts per (rep, block, kind), time-weighted contents (cumulative sum of DELTA per block, sorted by t, then sum of level x dt), and waits (join of enter and seize on entity and block) all map onto Arrow, Polars, or DuckDB at about 5 to 20 ns/row. That's 50x to 200x.
- **Report charts:** downsample to at most about 2,000 points per series (min/max per pixel bucket). Then the HTML size stops depending on trace length.
- **Share passes.** A single pass, or a single query plan, should feed both `summarize` and the report.

---

## 8. Constraints any rewrite must respect

1. **Determinism.**
   - Byte-identical traces for a given seed. The rng is `random.Random(f"{seed}:{rep}")`, a Mersenne Twister seeded with a string.
   - Samplers call Python's `random` methods: `expovariate`, `triangular`, `gammavariate`, `uniform`, `choice`, `randint`.
   - A compiled kernel that wants identical traces must replicate MT19937, Python's string seeding (SHA-512 of the string), and Python's exact variate algorithms. Otherwise every golden trace and seed-based test must be regenerated, and validated again against the analytical and Ciw suites.
2. **User callables are Python.** Interarrival and delay samplers, `accept`, `on_full`, `choose`, `discipline`, `priority`, `where`, conditions, `on_enter` and `on_exit` hooks, Custom processes (SimPy generators), and Split `clone`.
   - **Opaque callables:** any of these in a model forces a call back into Python. At about 50 to 100 ns per call plus the work done, that caps such models well below the compiled floor.
   - **Built-in samplers:** constants and `dist.*` Dist objects are fully known, so a compiled kernel can run them natively.
   - **Design question:** how much of the model surface becomes data (compiled) and how much stays Python. A model that uses only data callables could run fully native.
3. **Semantics that are easy to break:**
   - **Offer and accept:** synchronous transfers (exit then enter, back to back, hooks after), blocking with FIFO waiting per InPort, reroute cycles, and drain order (oldest first, port by port).
   - **Dispatcher order:** section 3.3.
   - **Same-time event order:** section 5. Patience uses `timeout(0)` so that a grant at the same t wins.
   - **Combine and Split life cycle:** clones, orphans, and `need`.
   - **`Block._handover`:** a release recorded before the exit row.
4. **Invariants checking** (`vz.invariants.check`) runs on every test trace. It's a Python pass over the rows, so any trace-format change has to be mirrored there.

---

## 9. Where 1000x can come from (estimates, with the evidence for each)

| lever | evidence | expected factor | applies to |
|---|---|---|---|
| fix the dispatcher algorithm (indexed by pool, group heads, unit counters) | sections 3.2 to 3.4 | 10x to 1000x and more; quadratic becomes linear | any model with many waiting requests or many pools |
| columnar, chunked recording; cached `traced_values`; no `sort_keys` JSON on the hot path | sections 2.4 and 4 | recording share (about 20% to 25% of time) shrinks 3x to 10x; memory per row 378 to about 20 to 70 B (5x to 20x more rows per GB) | all |
| fewer rows per customer (one move row, no Queue head block rows) | section 6 | 1.5x to 2x on everything downstream | all |
| stats and report in Arrow, Polars, or DuckDB, plus downsampled charts | section 7 | 50x to 200x on `summarize` and the report | tooling |
| parallel replications (one process per replication, merge the Arrow tables) | replications are independent by construction (own env, own rng, own dispatcher) | up to about 8x on an 8-core M3 for multi-replication runs | experiments (typically 10 to 100 replications) |
| a compiled kernel: event loop, ports, built-in blocks, dispatcher in Rust, C, or C++ (Python bindings), with Python only for user callables | the C floor at 4 to 7 ns/row against vz at about 2,200 ns/row | 300x to 500x on models with only data callables; much less when every event calls Python | core |
| pure-Python restructuring (no compiled code): a vz-specific kernel without SimPy generators, direct callbacks, `__slots__` | the hand Python loop at 173 ns/row | at most about 5x to 10x | core, if no compiled code is allowed |

**The arithmetic for 1000x on the common case** (an M/M/1-like model, 10 replications, results in Arrow):
- a compiled kernel (about 400x against today's 2,200 ns/row, landing near 5 ns/row),
- times parallel replications (about 6x to 8x on 8 cores),
- gives about 2,400x to 3,200x on wall time for the experiment.

With half the rows per customer, the effective customers per second double again.

**Without compiled code,** the ceiling is about 10x (pure-Python restructuring) times 8x (parallel replications), about 80x. The dispatcher fix is separate: it turns minutes into milliseconds on the pathological models, but doesn't move the common case.

---

## 10. Reproduce

```sh
uv run python bench/throughput.py      # section 1.2 (about 3 min)
uv run python bench/scaling.py         # section 1.3 (about 25 min: stations 1000 times out at 900 s)
uv run python bench/stats_cost.py      # section 1.4 (about 10 min)
uv run python bench/profile_models.py  # sections 2.1 and 2.5 -> docs/perf/deep/profile_*.txt
uv run python bench/layers.py          # section 2.3 -> docs/perf/deep/layers.md
uv run python bench/micro.py           # section 2.4 -> docs/perf/deep/micro.md
uv run python bench/profile_tools.py   # section 7 -> docs/perf/deep/profile_tools.txt
cd bench/floor && cc -O2 -o mm1 mm1.c -lm && ./mm1 1e7 && uv run python mm1_pure.py 1e6 && uv run python mm1_ciw.py 1e5
```

**Caveats:**
- **The hand-written floors** implement exactly M/M/1 with 9 rows per customer, and no general blocks, hooks, or invariants. They are lower bounds on cost, not drop-in replacements.
- **The C floor's rng** is xorshift, not Mersenne Twister. MT19937 costs a few ns per draw; Python's `random` is MT in C, and `expovariate` measured 73.5 ns through the Python call.
- **cProfile overhead** roughly doubles to triples run time (7,056 ns/row profiled against 2,516 unprofiled for M/M/1). Layer shares overweight small, frequent calls.
