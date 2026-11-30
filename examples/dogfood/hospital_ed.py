"""Hospital emergency department (dogfood model 2).

Problem statement (written before the model):
    Time unit = minute, day = 1440. Patients arrive around the clock, exponential interarrival
    mean 10 min (144 per day). Acuity 1 (most severe) to 5 with probabilities
    0.03, 0.12, 0.35, 0.35, 0.15.
    Acuity 1 goes straight to resuscitation: one doctor, one nurse, and one of 2 resus bays,
    tri(30, 60, 120) min. Resus takes a doctor away from a lower-acuity patient if none is free
    (that patient's treatment resumes later where it stopped).
    Everyone else is triaged first by a nurse, uniform(3, 7) min, then waits for treatment.
    Treatment needs one doctor and one nurse together; most severe first, then first come.
    Treatment time by acuity: 2: tri(30, 45, 90), 3: tri(20, 30, 60), 4: tri(10, 15, 30),
    5: tri(5, 10, 20).
    Half of the acuity 2 and 3 patients get labs drawn at triage. Lab turnaround is exponential
    mean 45 min and runs in parallel with waiting and treatment; the patient is discharged only
    when both treatment and labs are done.
    Left without being seen (LWBS): acuity 3 patients give up after exponential mean 240 min of
    waiting for treatment, acuity 4 and 5 after mean 120 min. Acuity 1 and 2 never leave.
    Staff shifts (00:00, 08:00, 16:00): doctors 3, 5, 4; nurses 4, 6, 5.
    Questions: door-to-discharge time per acuity, LWBS rate per acuity, doctor and nurse
    utilization, how often resus preempts a treatment.

    uv run vz run examples/dogfood/hospital_ed.py --until 43200 --warmup 2880 --reps 10

EXPECTED (back of envelope, before running):
    Arrival rate 0.1/min. Mean treatment (tri mean = sum/3): resus 70, a2 55, a3 36.7,
    a4 18.3, a5 11.7.
    Doctor load = 0.1 * (0.03*70 + 0.12*55 + 0.35*36.7 + 0.35*18.3 + 0.15*11.7) = 2.97 busy,
    minus LWBS. Doctor capacity mean = (3+5+4)/3 = 4, utilization about 0.74; at night
    2.97 > 3 * 0.99, so a queue builds overnight and drains in the morning.
    Nurse load = doctor load + triage 0.1*0.97*5 = 3.46 busy; capacity mean 5, about 0.69.
    Resus bays: 0.1*0.03*70 = 0.21 busy of 2.
    Resus preemptions: about 4.3 resus patients per day; most of them find no free doctor at
    night, so maybe 1 to 3 preemptions per day.
    LWBS: low priority waits are long at night; guess 5 to 15% of acuity 4 and 5, a few % of
    acuity 3, 0 for 1 and 2.
    Door to discharge: acuity 1 about 70 to 80 min; acuity 2 about 60 to 90 (labs add when
    the lab is slower than treatment); acuity 4 and 5 dominated by waiting, maybe 60 to 150 min.
"""
from vz import Entity, Model, dist, traced
from vz.blocks import Combine, Delay, Queue, SelectOutput, Service, Sink, Source, Split
from vz.resources import ResourcePool

DAY = 1440
ACUITY_P = [0.03, 0.12, 0.35, 0.35, 0.15]
TREAT = {2: dist.tri(30, 45, 90), 3: dist.tri(20, 30, 60), 4: dist.tri(10, 15, 30), 5: dist.tri(5, 10, 20)}
PATIENCE = {3: dist.expo(240.0), 4: dist.expo(120.0), 5: dist.expo(120.0)}


class Patient(Entity):
    acuity = traced(3)
    labs = traced(False)



model = Model(seed=202)


def new_patient():
    r, acc = model.rng.random(), 0.0
    for a, p in enumerate(ACUITY_P, start=1):
        acc += p
        if r < acc:
            break
    return Patient(acuity=a, labs=a in (2, 3) and model.rng.random() < 0.5)


doctors = model.add(ResourcePool("doctors", schedule=[(0, 3), (480, 5), (960, 4)], period=DAY))
nurses = model.add(ResourcePool("nurses", schedule=[(0, 4), (480, 6), (960, 5)], period=DAY))
bays = model.add(ResourcePool("resus_bays", 2))

arrive = model.add(Source("arrivals", dist.expo(10.0), entity=new_patient))
door = model.add(SelectOutput("door", choose=lambda p, b: 0 if p.acuity == 1 else 1, n=2))
resus = model.add(Service("resus", [doctors, nurses, bays], dist.tri(30, 60, 120), priority=100, preempt=True))
triage = model.add(Service("triage", nurses, dist.uniform(3, 7), priority=lambda p: 50 + 6 - p.acuity))
labs_q = model.add(SelectOutput("needs_labs", choose=lambda p, b: 0 if p.labs else 1, n=2))
draw = model.add(Split("draw_labs", 1))
lab = model.add(Delay("lab", dist.expo(45.0)))


def lwbs_watch(p, block):
    """LWBS while waiting for a doctor and nurse: Service has no patience option, so start a
    timer on enter and pull the patient out if they still hold nothing when it fires."""
    if p.acuity not in PATIENCE:
        return

    def watch():
        yield block.env.timeout(PATIENCE[p.acuity].sample(model.rng))
        if p.block is block and not p.held:
            block.remove(p, to=lwbs.inp)

    block.env.process(watch())


treat = model.add(Service("treat", [doctors, nurses], lambda p, t: TREAT[p.acuity].sample(model.rng),
                          priority=lambda p: 6 - p.acuity, on_preempted="resume", on_enter=lwbs_watch))
lwbs = model.add(Sink("lwbs", lost=True))
join = model.add(Combine("await_labs"))
home = model.add(Sink("discharged"))

model.connect(arrive.out, door.inp)
model.connect(door.outs[0], resus.inp)
model.connect(door.outs[1], triage.inp)
model.connect(resus.out, home.inp)
model.connect(triage.out, labs_q.inp)
model.connect(labs_q.outs[0], draw.inp)
model.connect(labs_q.outs[1], treat.inp)
model.connect(draw.out, treat.inp)
model.connect(draw.clones_out, lab.inp)
model.connect(lab.out, join.inp)
model.connect(treat.out, join.inp)
model.connect(join.out, home.inp)
