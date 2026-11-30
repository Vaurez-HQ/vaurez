"""Clinic: urgent patients preempt routine ones; doctors work shifts; the X-ray machine breaks down.

    uv run vz run examples/clinic.py --until 2400 --warmup 240 --reps 10
"""
from vz import Entity, Model, dist, traced
from vz.blocks import Release, Seize, SelectOutput, Service, Sink, Source
from vz.resources import ResourcePool


class Patient(Entity):
    urgent = traced(False)


model = Model(seed=7)
doctors = model.add(ResourcePool("doctors", schedule=[(0, 3), (480, 2), (960, 1)], period=1440))
xray = model.add(ResourcePool("xray", 1, failures=(dist.expo(300.0), dist.expo(30.0))))

routine = model.add(Source("routine", dist.expo(12.0), entity=lambda: Patient(urgent=False)))
urgent = model.add(Source("urgent", dist.expo(60.0), entity=lambda: Patient(urgent=True)))
consult = model.add(Service("consult", doctors, dist.tri(10, 15, 30),
                            priority=lambda p: 1 if p.urgent else 0, preempt=True, on_preempted="resume"))
needs_xray = model.add(SelectOutput("needs_xray", probs=[0.7, 0.3]))
take_xray = model.add(Seize("take_xray", xray, priority=lambda p: 1 if p.urgent else 0))
scan = model.add(Service("scan_read", doctors, dist.uniform(5, 10), priority=lambda p: 1 if p.urgent else 0))
free_xray = model.add(Release("free_xray"))
home = model.add(Sink("home"))
after_xray = model.add(Sink("home_after_xray"))

model.connect(routine.out, consult.inp)
model.connect(urgent.out, consult.inp)
model.connect(consult.out, needs_xray.inp)
model.connect(needs_xray.outs[0], home.inp)
model.connect(needs_xray.outs[1], take_xray.inp)
model.connect(take_xray.out, scan.inp)
model.connect(scan.out, free_xray.inp)
model.connect(free_xray.out, after_xray.inp)
