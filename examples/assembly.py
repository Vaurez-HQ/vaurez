"""Assembly: impatient orders renege from the backlog; each kit splits into a frame and an
electronics subassembly that are joined; QA is gated shut during each shift's break; finished
units are packed in cartons of 6 (or whatever is ready after 60 min) and shipped.

    uv run vz run examples/assembly.py --until 4800 --warmup 480 --reps 10
"""
from vz import Model, dist
from vz.blocks import Batch, Combine, Custom, Delay, Hold, Queue, Service, Sink, Source, Split, Unbatch
from vz.resources import ResourcePool

SHIFT, BREAK_AT, BREAK_LEN = 480, 240, 30

model = Model(seed=3)
kitters = model.add(ResourcePool("kitters", 1))
welders = model.add(ResourcePool("welders", 2))

orders = model.add(Source("orders", dist.expo(4.0)))
backlog = model.add(Queue("backlog", timeout=dist.expo(20.0)))
cancelled = model.add(Sink("cancelled"))
kit = model.add(Service("kit", kitters, dist.tri(2, 3, 5), capacity=1))
split = model.add(Split("split", 1))
frame = model.add(Service("frame", welders, dist.tri(4, 6, 9)))
electronics = model.add(Delay("electronics", dist.expo(6.0)))
join = model.add(Combine("join"))
qa_gate = model.add(Hold("qa_gate"))
qa = model.add(Delay("qa", 1.0, capacity=1))
pack = model.add(Batch("pack", 6, timeout=60.0))
ship_prep = model.add(Delay("ship_prep", 5.0))
unpack = model.add(Unbatch("unpack"))
shipped = model.add(Sink("shipped"))


def breaks(block):
    """Close the QA gate for the break in every shift."""
    while True:
        yield block.env.timeout(BREAK_AT)
        qa_gate.close()
        yield block.env.timeout(BREAK_LEN)
        qa_gate.open()
        yield block.env.timeout(SHIFT - BREAK_AT - BREAK_LEN)


model.add(Custom("shift_clock", None, inputs=0, outputs=0, start=breaks))

model.connect(orders.out, backlog.inp)
model.connect(backlog.timeout_out, cancelled.inp)
model.connect(backlog.out, kit.inp)
model.connect(kit.out, split.inp)
model.connect(split.out, frame.inp)
model.connect(split.clones_out, electronics.inp)
model.connect(frame.out, join.inp)
model.connect(electronics.out, join.inp)
model.connect(join.out, qa_gate.inp)
model.connect(qa_gate.out, qa.inp)
model.connect(qa.out, pack.inp)
model.connect(pack.out, ship_prep.inp)
model.connect(ship_prep.out, unpack.inp)
model.connect(unpack.out, shipped.inp)
