"""Warehouse fulfillment (dogfood model 4).

Problem statement (written before the model):
    Time unit = minute, day = 1440. Orders arrive around the clock, exponential interarrival
    mean 2 min (720 per day). Each order has 1 to 8 lines, uniform.
    Every line is picked separately and in parallel by a picker from one pool: 12 pickers from
    06:00 to 22:00, 6 at night. Pick time per line tri(2, 3, 6) min.
    When all lines of an order are picked they are consolidated into the order.
    Orders are packed in waves of 4 (or whatever is there 15 min after the first one arrives).
    One of 2 packers packs a wave in 1 + 0.5 * (total lines in the wave) min.
    Packed orders wait at the dock. Trucks leave at 08:00, 14:00, and 20:00 and take every
    order waiting at the dock.
    Questions: order lead time (arrival to truck), picker and packer utilization, orders per
    truck, lines picked per day.

    uv run vz run examples/dogfood/warehouse.py --until 14400 --warmup 1440 --reps 10

EXPECTED (back of envelope, before running):
    720 orders/day * 4.5 lines = 3240 lines/day * 3.67 min = 11880 picker-min/day.
    Picker-min on shift = 12*960 + 6*480 = 14400, utilization about 0.83 (day shift a bit
    lower load share; night 6 pickers vs 720/1440*4.5*3.67 = 8.25 busy: overloaded at night,
    backlog cleared in the morning).
    Packing: 180 waves/day * (1 + 0.5*18) = 1800 min on 2 packers = 2880, utilization 0.63.
    Dock wait: truck gaps 6, 6, 12 h, mean residual = (6^2+6^2+12^2)/(2*24) = 4.5 h = 270 min.
    Lead time = picking (about 10 to 20 min, more for orders arriving at night) + wave wait
    (about 4 min) + packing (about 10 min) + dock 270, so roughly 300 min, often more for
    night orders. Orders per truck: 08:00 truck carries the night (12 h, about 360),
    the others about 180.
"""
from vz import Entity, Model, dist, traced
from vz.blocks import Batch, Combine, Custom, SelectOutput, Service, Sink, Source, Split, Unbatch, Wait
from vz.resources import ResourcePool

DAY, MAX_LINES = 1440, 8

model = Model(seed=404)


class Order(Entity):
    lines = traced(1)


class Line(Entity):
    index = traced(0)


def new_order():
    return Order(lines=model.rng.randint(1, MAX_LINES))


pickers = model.add(ResourcePool("pickers", schedule=[(0, 6), (360, 12), (1320, 6)], period=DAY))
packers = model.add(ResourcePool("packers", 2))

orders = model.add(Source("orders", dist.expo(2.0), entity=new_order))
# Split has a fixed clone count, so make the maximum and discard the unused ones right away.
split = model.add(Split("split_lines", MAX_LINES - 1, clone=lambda o, i: Line(index=i + 1)))
used = model.add(SelectOutput("line_used", choose=lambda c, b: 0 if c.index < c.clone_of.lines else 1, n=2))
unused = model.add(Sink("unused_line"))
pick_first = model.add(Service("pick_first_line", pickers, dist.tri(2, 3, 6)))
pick = model.add(Service("pick_line", pickers, dist.tri(2, 3, 6)))
consolidate = model.add(Combine("consolidate"))


def wave_lines(wave, members):
    wave.lines = sum(o.lines for o in members)


wave = model.add(Batch("wave", 4, timeout=15.0, entity=Order, on_batch=wave_lines))
pack = model.add(Service("pack", packers, lambda w, t: 1 + 0.5 * w.lines))
unwave = model.add(Unbatch("unwave"))
dock = model.add(Wait("dock"))
shipped = model.add(Sink("shipped"))


def trucks(block):
    """A Hold opened and closed at departure lets only the head order through (Queue offers
    one at a time), so trucks use Wait.free_all()."""
    while True:
        tod = block.now % DAY
        nxt = min((d for d in (480, 840, 1200) if d > tod), default=480 + DAY)
        yield block.env.timeout(nxt - tod)
        model.emit({"truck": len(dock.contents)}, block=block)
        dock.free_all()


model.add(Custom("truck_clock", None, inputs=0, outputs=0, start=trucks))

model.connect(orders.out, split.inp)
model.connect(split.out, pick_first.inp)
model.connect(split.clones_out, used.inp)
model.connect(used.outs[0], pick.inp)
model.connect(used.outs[1], unused.inp)
model.connect(pick_first.out, consolidate.inp)
model.connect(pick.out, consolidate.inp)
model.connect(consolidate.out, wave.inp)
model.connect(wave.out, pack.inp)
model.connect(pack.out, unwave.inp)
model.connect(unwave.out, dock.inp)
model.connect(dock.out, shipped.inp)
