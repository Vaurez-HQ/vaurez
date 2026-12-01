"""The same M/M/1 in Ciw (another pure-Python DES), records only, for comparison."""
import sys
import time

import ciw

until = float(sys.argv[1]) if len(sys.argv) > 1 else 1e5
N = ciw.create_network(arrival_distributions=[ciw.dists.Exponential(0.9)],
                       service_distributions=[ciw.dists.Exponential(1.0)], number_of_servers=[1])
ciw.seed(1)
t0 = time.perf_counter()
Q = ciw.Simulation(N)
Q.simulate_until_max_time(until)
recs = Q.get_all_records()
wall = time.perf_counter() - t0
print(f"Ciw M/M/1 until {until:g}: {len(recs):,} customer records, {wall:.2f} s, "
      f"{wall / len(recs) * 1e9:,.0f} ns per customer (vz writes about 9.8 rows per customer)")
