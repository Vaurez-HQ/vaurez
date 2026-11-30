"""M/M/1: arrivals every 2 on average, service 1 on average. Theory: L = 1, W = 2.

    uv run vz run examples/mm1.py --until 5000 --warmup 500 --reps 10
"""
from vz import Model, dist
from vz.blocks import Delay, Queue, Sink, Source

model = Model(seed=1)
src = model.add(Source("arrivals", dist.expo(2.0)))
q = model.add(Queue("queue"))
server = model.add(Delay("server", dist.expo(1.0), capacity=1))
sink = model.add(Sink("done"))
model.connect(src.out, q.inp)
model.connect(q.out, server.inp)
model.connect(server.out, sink.inp)
