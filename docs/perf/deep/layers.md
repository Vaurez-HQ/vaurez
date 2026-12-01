# Own time by layer (cProfile tottime share; profiling inflates small calls)

## mm1 (until 100000, 886,811 rows, profiled 6.59 s, 7,427 ns/row profiled)

| layer | share | ns per row (profiled) |
|---|---|---|
| SimPy kernel (simpy/*) | 33.0% | 2,449 |
| block logic (blocks/*.py, core/block.py) | 14.8% | 1,097 |
| ports: offer, transfer, drain | 12.1% | 901 |
| JSON encoding (trace data, attrs) | 12.1% | 896 |
| builtins (isinstance, len, append, sorted, ...) | 11.2% | 834 |
| trace recording (model.record, Recorder.add) | 7.2% | 535 |
| trace to Arrow (Recorder.table) | 4.6% | 338 |
| callables and samplers (rng) | 3.5% | 262 |
| entities (core/entity.py, new_entity) | 1.3% | 95 |
| other | 0.3% | 19 |
| dispatcher (resources/dispatch.py) | 0.0% | 0 |

## mmc_service (until 50000, 1,079,618 rows, profiled 10.12 s, 9,372 ns/row profiled)

| layer | share | ns per row (profiled) |
|---|---|---|
| dispatcher (resources/dispatch.py) | 24.3% | 2,276 |
| SimPy kernel (simpy/*) | 19.2% | 1,800 |
| builtins (isinstance, len, append, sorted, ...) | 14.5% | 1,361 |
| block logic (blocks/*.py, core/block.py) | 9.9% | 924 |
| JSON encoding (trace data, attrs) | 7.7% | 725 |
| ports: offer, transfer, drain | 7.0% | 660 |
| trace recording (model.record, Recorder.add) | 6.2% | 577 |
| callables and samplers (rng) | 3.7% | 343 |
| pools and units (resources/pool.py) | 3.1% | 288 |
| trace to Arrow (Recorder.table) | 2.9% | 271 |
| entities (core/entity.py, new_entity) | 1.4% | 130 |
| other | 0.2% | 16 |

## factory (until 50000, 852,511 rows, profiled 7.39 s, 8,668 ns/row profiled)

| layer | share | ns per row (profiled) |
|---|---|---|
| SimPy kernel (simpy/*) | 33.9% | 2,940 |
| block logic (blocks/*.py, core/block.py) | 14.7% | 1,273 |
| dispatcher (resources/dispatch.py) | 11.2% | 974 |
| builtins (isinstance, len, append, sorted, ...) | 10.3% | 889 |
| ports: offer, transfer, drain | 8.6% | 746 |
| trace recording (model.record, Recorder.add) | 6.4% | 558 |
| JSON encoding (trace data, attrs) | 5.3% | 461 |
| pools and units (resources/pool.py) | 3.7% | 317 |
| trace to Arrow (Recorder.table) | 3.4% | 295 |
| callables and samplers (rng) | 2.0% | 172 |
| entities (core/entity.py, new_entity) | 0.3% | 22 |
| other | 0.2% | 19 |

## stations100 (until 300, 191,845 rows, profiled 14.51 s, 75,627 ns/row profiled)

| layer | share | ns per row (profiled) |
|---|---|---|
| dispatcher (resources/dispatch.py) | 65.8% | 49,792 |
| builtins (isinstance, len, append, sorted, ...) | 21.9% | 16,581 |
| pools and units (resources/pool.py) | 4.6% | 3,446 |
| SimPy kernel (simpy/*) | 2.7% | 2,010 |
| block logic (blocks/*.py, core/block.py) | 1.3% | 1,014 |
| JSON encoding (trace data, attrs) | 1.0% | 770 |
| ports: offer, transfer, drain | 0.9% | 689 |
| trace recording (model.record, Recorder.add) | 0.8% | 578 |
| callables and samplers (rng) | 0.5% | 363 |
| trace to Arrow (Recorder.table) | 0.3% | 239 |
| entities (core/entity.py, new_entity) | 0.2% | 130 |
| other | 0.0% | 16 |

## backlog5000 (until 5001, 40,001 rows, profiled 19.51 s, 487,753 ns/row profiled)

| layer | share | ns per row (profiled) |
|---|---|---|
| dispatcher (resources/dispatch.py) | 70.0% | 341,334 |
| builtins (isinstance, len, append, sorted, ...) | 24.5% | 119,700 |
| pools and units (resources/pool.py) | 4.4% | 21,269 |
| SimPy kernel (simpy/*) | 0.4% | 1,875 |
| block logic (blocks/*.py, core/block.py) | 0.2% | 1,094 |
| ports: offer, transfer, drain | 0.1% | 730 |
| JSON encoding (trace data, attrs) | 0.1% | 720 |
| trace recording (model.record, Recorder.add) | 0.1% | 599 |
| trace to Arrow (Recorder.table) | 0.0% | 190 |
| entities (core/entity.py, new_entity) | 0.0% | 126 |
| callables and samplers (rng) | 0.0% | 97 |
| other | 0.0% | 19 |
