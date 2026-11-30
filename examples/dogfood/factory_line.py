"""Factory line (dogfood model 1).

Problem statement (written before the model):
    A machining line runs two 8-hour shifts a day (06:00 to 22:00), time unit = minute, day = 1440.
    Raw blanks arrive only during shifts, exponential interarrival with mean 2.2 min.
    Five stations in series: cut, mill, drill, weld, inspect. Each station has one machine and
    needs one operator from a shared crew for the whole operation. Process times (triangular
    low/mode/high, min): cut 1.0/1.4/2.0, mill 1.2/1.5/2.1, drill 0.8/1.1/1.6, weld 1.2/1.6/2.0,
    inspect 0.6/0.9/1.2.
    Every machine breaks down: time to failure exponential mean 240 min of operating time (the
    clock runs only while the machine works), repair exponential mean 15.
    Operators: 5 on the day shift (06:00 to 14:00), 4 on the evening shift, none at night.
    Before each station there is a buffer of 4 parts; a full buffer blocks the upstream station.
    Inspection: 90% good, 8% go back to the mill buffer for rework, 2% are scrapped.
    Good parts are stacked on pallets of 12; a pallet leaves after 60 min even if partial.
    A forklift takes 3 min to move a pallet to shipping.
    Questions: parts shipped per day, lead time (blank to shipped), WIP, utilization of each
    machine and of the crew, how often stations are blocked or starved.

    uv run vz run examples/dogfood/factory_line.py --until 14400 --warmup 1440 --reps 10

EXPECTED (back of envelope, before running):
    Arrivals: 960/2.2 = 436 blanks per day.
    Rework loop: rate into mill..inspect = 0.4545 / (1 - 0.08) = 0.494/min during shifts.
    Good fraction per blank = 0.90 / (0.90 + 0.02) = 0.978, so about 427 parts shipped per day,
    scrap about 9 per day.
    Machine availability while working = 240 / 255 = 0.94 (failures per day are about the busy
    minutes per day / 241, so about 3 at mill and weld; on calendar time it was 5.5). Busy fraction during shifts: cut 0.4545*1.467 = 0.67,
    mill 0.494*1.6 = 0.79, drill 0.494*1.167 = 0.58, weld 0.494*1.6 = 0.79, inspect 0.494*0.9 = 0.44.
    Over the whole day (machines exist 24h, work 16h): multiply by 960/1440 = 0.667, so
    mill and weld about 0.53, cut 0.45, drill 0.39, inspect 0.30.
    Crew: busy units = 0.4545*1.467 + 0.494*(1.6+1.167+1.6+0.9) = 3.27 during shifts;
    mean capacity over the day = (5*480 + 4*480)/1440 = 3.0, so crew utilization about
    3.27*0.667/3.0 = 0.73, and higher in the evening shift (3.27/4 = 0.82).
    Lead time: a few minutes per station plus pallet wait (mean about 12/0.47/2 = 13 min) plus
    parts stranded overnight in the line, so a mean of maybe 30 to 60 min with a long tail.
"""
from vz import Model, dist
from vz.blocks import Batch, Delay, Queue, SelectOutput, Service, Sink, Source, Unbatch
from vz.resources import ResourcePool

DAY, SHIFT_END = 1440, 960

model = Model(seed=101)


crew = model.add(ResourcePool("crew", schedule=[(0, 5), (480, 4), (960, 0)], period=DAY))
STATIONS = [("cut", (1.0, 1.4, 2.0)), ("mill", (1.2, 1.5, 2.1)), ("drill", (0.8, 1.1, 1.6)),
            ("weld", (1.2, 1.6, 2.0)), ("inspect", (0.6, 0.9, 1.2))]

source = model.add(Source("blanks", dist.rate_schedule([(0, 1 / 2.2), (SHIFT_END, 0)], period=DAY)))
prev, buffers = source.out, {}
for name, (lo, mode, hi) in STATIONS:
    machine = model.add(ResourcePool(f"{name}_m", 1, failures=(dist.expo(240.0), dist.expo(15.0)), clock="busy"))
    buf = model.add(Queue(f"{name}_buf", capacity=4))
    # a finished part blocked by a full buffer keeps its machine busy; the operator moves on
    st = model.add(Service(name, [machine, crew], dist.tri(lo, mode, hi), capacity=1, release=[machine]))
    model.connect(prev, buf.inp)
    model.connect(buf.out, st.inp)
    buffers[name] = buf
    prev = st.out

verdict = model.add(SelectOutput("verdict", probs=[0.90, 0.08, 0.02]))
scrap = model.add(Sink("scrap"))
pallet = model.add(Batch("palletize", 12, timeout=60.0))
forklift = model.add(Delay("forklift", 3.0, capacity=1))
unload = model.add(Unbatch("unload"))
shipped = model.add(Sink("shipped"))

model.connect(prev, verdict.inp)
model.connect(verdict.outs[0], pallet.inp)
model.connect(verdict.outs[1], buffers["mill"].inp)
model.connect(verdict.outs[2], scrap.inp)
model.connect(pallet.out, forklift.inp)
model.connect(forklift.out, unload.inp)
model.connect(unload.out, shipped.inp)
