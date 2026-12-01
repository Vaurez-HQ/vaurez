# Microbenchmarks (best of 5, unprofiled, Apple M3, Python 3.12)

| operation | ns | note |
|---|---|---|
| empty Python for-loop iteration | 8.2 |  |
| Python call of an empty lambda | 18.7 |  |
| build and append one 10-field row tuple | 85.7 |  |
| heappush + heappop (per item) | 1,355.2 | SimPy's scheduler core |
| SimPy: one yielded env.timeout | 357.7 | schedule + pop + generator resume |
| SimPy: one env.event().succeed() then yield | 392.6 |  |
| Recorder.add, data None | 112.3 |  |
| Recorder.add, data dict (JSON-encoded) | 1,048.5 |  |
| vz dumps of a create-row dict | 1,050.2 |  |
| stdlib json.dumps of the same dict | 689.8 |  |
| Entity.traced_values (2 traced attrs) | 1,488.1 |  |
| random.expovariate | 73.5 |  |
| Recorder.table per row (10 columns, from list of tuples) | 241.9 | transpose + lists + Arrow |
| pa.array from a Python float list, per element | 5.4 |  |
| Parquet write per row (1M-row trace, in memory) | 152.1 | 9.7 B/row, 61 MB/s |
| Parquet read per row | 213.3 | 44 MB/s |
| Arrow table.to_pylist per row (dicts) | 643.5 |  |
| vz.core.trace.rows per row (tuples; what stats iterate) | 334.6 |  |

# Object sizes (bytes, sys.getsizeof)

| object | bytes |
|---|---|
| 10-field row tuple (getsizeof) | 120 |
| float | 24 |
| small int (cached below 257) | 28 |
| int above 256 | 28 |
| str 'enter' (interned literal, shared) | 46 |
| JSON data str '{"to": "q"}' | 52 |
| Entity instance (+ __dict__) | 296 |
| simpy Timeout event | 48 |
