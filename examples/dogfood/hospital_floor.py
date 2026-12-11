"""Hospital emergency department on a floor (dogfood model 6, the first with a space).

Problem statement (written before the model):
    The department of hospital_ed, now with a place for everything, in metres, 60 by 40. One
    corridor runs along y = 20: the door, the triage desk and its line, a hall, then a junction
    with resus on one side and the treatment room on the other, then the lab and the exit.
    Time unit = minute. Patients walk at tri(54, 78, 96) m/min (0.9, 1.3, 1.6 m/s); a stretcher
    to resus goes at 120; a courier takes each lab sample at 90.
    What changes against hospital_ed, because a floor makes it visible: the treatment room has
    8 beds. A triaged patient waits in the waiting room for a bed (most severe first), walks to
    it, waits there for a doctor and a nurse, is treated, waits in the bed for any lab result,
    then frees the bed and walks out. Patience (LWBS) now runs only in the waiting room: nobody
    walks out of a bed.
    Questions: how much of a visit is walking, how busy the beds are, and whether a bed or the
    staff is what people wait for.

    uv run vz run examples/dogfood/hospital_floor.py --until 43200 --warmup 2880 --reps 10

EXPECTED (worked out from the drawing and from hospital_ed's envelope, before running):
    Routes, from the path lengths: door to triage 4; triage to waiting 10 + 12 = 22; waiting to a
    bed 20 + 2 = 22; bed to exit 2 + 16 + 20 = 38: 86 m for a treated patient. Resus: door to
    resus 4 + 10 + 24 + 6 = 44, resus to exit 6 + 16 + 20 = 42: also 86 m. So the system's
    mean_distance is 86.0 exactly, whatever the mix. A patient who gives up walks 4 + 22 + 56 = 82.
    A lab sample goes 10 + 24 + 16 + 12 = 62 m: 0.69 min at 90.
    Walking time: the speed's mean is 76 and its variance 74 (cv 0.113), so E[1/v] is about
    1/76 * (1 + cv^2) = 0.01333, and 86 m takes about 1.15 min for a treated patient (four
    walks, each with its own speed draw). Mean time in each Move: to_triage 0.053, to_waiting
    0.293, to_bed 0.293, to_exit 0.507. Resus: 44 / 120 = 0.367 in, 42 * 0.01333 = 0.56 out.
    So walking is about 1 minute of a visit that takes tens of minutes: in a department this
    small the floor changes what you see far more than what you measure.
    Staff: the same work as hospital_ed, so doctors about 0.74 busy of a mean 4 and nurses about
    0.69 of 5, a little higher if fewer leave.
    Beds: a bed is held for the walk to it (0.3), the wait for staff, treatment (mean 28.5 over
    acuity 2 to 5), and any wait for labs. At 0.097 patients per minute that is at least
    0.097 * 29 = 2.8 beds, and more on nights, when 3 doctors meet a load of about 2.97 and the
    wait for staff grows. Guess 3.5 to 5.5 of 8 busy on average, and full on some nights.
    LWBS: patience no longer runs during the wait for staff, only during the wait for a bed,
    which is short while beds are free. Guess under 5% of acuity 4 and 5, and less than
    hospital_ed gives.
    Throughput about 0.1 per minute less the few who leave.
"""
import math

from vz import Entity, Model, dist, traced
from vz.blocks import Combine, Delay, Move, Release, Seize, SelectOutput, Service, Sink, Source, Split
from vz.resources import ResourcePool
from vz.space import Space, chart, js, oval, rect, text

DAY = 1440
ACUITY_P = [0.03, 0.12, 0.35, 0.35, 0.15]
TREAT = {2: dist.tri(30, 45, 90), 3: dist.tri(20, 30, 60), 4: dist.tri(10, 15, 30), 5: dist.tri(5, 10, 20)}
PATIENCE = {3: dist.expo(240.0), 4: dist.expo(120.0), 5: dist.expo(120.0)}
WALK = dist.tri(54, 78, 96)  # metres per minute


class Patient(Entity):
    acuity = traced(3)
    labs = traced(False)


model = Model(seed=202)

floor = model.space = Space(speed=78, unit="m", width=60, height=40)
floor.point("door", 2, 20)
floor.line("triage_line", [(12, 20), (6, 20)], spacing=0.8)  # the desk is at the head, (12, 20)
floor.point("hall", 16, 20)
floor.area("waiting", 18, 24, 12, 12, anchor=(24, 24),
           spots=[(x, y) for y in (27, 30, 33) for x in (20, 22.5, 25, 27.5)])
floor.point("junction", 40, 20)
floor.area("treatment", 36, 22, 20, 14, anchor=(40, 22), spots=[(x, y) for y in (26, 33) for x in (39, 44, 49, 54)],
           style={"fill": js("s.pool('beds').busy >= s.pool('beds').capacity ? '#fbeaea' : '#f1f3f7'")})
floor.area("resus", 36, 4, 12, 10, anchor=(40, 14), spots=[(39, 8), (45, 8)])
floor.point("east", 56, 20)
floor.point("lab", 56, 8)
floor.point("exit", 58, 38)
floor.area("doctors_room", 18, 4, 8, 6)
floor.area("nurse_station", 27, 4, 7, 6)
floor.path("door", "triage_line")
floor.path("triage_line", "hall")
floor.path("hall", "waiting", points=[(24, 20)])
floor.path("hall", "junction")
floor.path("waiting", "junction", points=[(24, 20)])
floor.path("junction", "resus")
floor.path("junction", "treatment")
floor.path("junction", "east")
floor.path("east", "lab")
floor.path("east", "exit", points=[(58, 20)])
floor.wall([(0, 0), (60, 0), (60, 40), (0, 40), (0, 0)])

# The drawing: for the eye only. No row of the trace depends on it; the page works out each
# js(...) on every frame of the replay.
ACUITY_COLOURS = "['#7a1f1f', '#c2413b', '#e0752d', '#c99a1a', '#3b8ea5']"
floor.draw(
    text(2, 2.6, "Emergency department", size=1.4),
    text(2, 4.4, js("'day ' + (1 + Math.floor(s.t / 1440)) + ', ' + String(Math.floor(s.t % 1440 / 60)).padStart(2, '0')"
                    " + ':' + String(Math.floor(s.t % 60)).padStart(2, '0')"), size=1.1, fill="#6b7482"),
    # a bed under each treatment spot
    rect(js("37.6 + 5 * (i % 4)"), js("i < 4 ? 25.2 : 32.2"), 2.8, 1.6, radius=0.3, repeat=8, fill="#dfe6f1", stroke="#b9c4d6"),
    text(46, 37.5, js("'beds ' + s.pool('beds').busy + ' of ' + s.pool('beds').capacity"), size=1,
         fill=js("s.pool('beds').busy >= s.pool('beds').capacity ? 'crimson' : '#434b58'")),
    text(24, 37.5, js("s.block('get_bed').contents + ' waiting for a bed'"), size=1, align="center",
         fill=js("s.block('get_bed').contents > 6 ? 'crimson' : '#434b58'")),
    rect(53.5, 2.2, 5, 2.2, radius=0.3, fill="#e7e2f4", stroke="#b8add9", on_click="view.chart('lab')"),
    text(56, 3.7, js("'lab ' + s.block('lab').contents"), size=0.9, align="center", fill="#5b4a8a"),
    chart(2, 29, 12, 5, pool="doctors"),
    text(2, 28.4, "doctors busy", size=0.8, fill="#6b7482"),
)
floor.look(entity="Patient", face=True, on_click="view.open(e)", shapes=[
    # shoulders across the heading, then the head; red once a patient has waited 30 minutes for a bed
    oval(0, 0, 0.42, 0.78, fill=js(f"e.block === 'get_bed' && s.t - e.since > 30 ? 'crimson' : {ACUITY_COLOURS}[e.acuity - 1]")),
    oval(0.05, 0, 0.34, 0.34, fill="#f3d9c4"),
])
floor.look(pool="doctors", shapes=[rect(-0.3, -0.3, 0.6, 0.6, radius=0.12, fill=js("u.busy ? '#ffffff' : '#eef1f5'"), stroke="#2f6fde",
                                        stroke_width=2)])
floor.look(pool="nurses", shapes=[oval(0, 0, 0.6, 0.6, fill=js("u.busy ? '#0e7a62' : '#bfe3d8'"))])
floor.look(pool="beds", shapes=[])  # the beds are drawn on the floor above
floor.look(pool="resus_bays", shapes=[])


def new_patient(rng):
    r, acc = rng.random(), 0.0
    for a, p in enumerate(ACUITY_P, start=1):
        acc += p
        if r < acc:
            break
    return Patient(acuity=a, labs=a in (2, 3) and rng.random() < 0.5)


def patience(p, t, rng):
    """LWBS: only acuity 3 to 5 give up, and only while waiting for a bed."""
    return PATIENCE[p.acuity].sample(rng) if p.acuity in PATIENCE else math.inf


doctors = model.add(ResourcePool("doctors", schedule=[(0, 3), (480, 5), (960, 4)], period=DAY, place="doctors_room"))
nurses = model.add(ResourcePool("nurses", schedule=[(0, 4), (480, 6), (960, 5)], period=DAY, place="nurse_station"))
bays = model.add(ResourcePool("resus_bays", 2, place="resus"))
beds = model.add(ResourcePool("beds", 8, place="treatment"))

arrive = model.add(Source("arrivals", dist.expo(10.0), entity=new_patient, place="door"))
door = model.add(SelectOutput("door", choose=lambda p, b: 0 if p.acuity == 1 else 1, n=2))

to_resus = model.add(Move("to_resus", speed=120))
resus = model.add(Service("resus", [doctors, nurses, bays], dist.tri(30, 60, 120), priority=100, preempt=True,
                          place="resus"))
resus_out = model.add(Move("resus_out", to="exit", speed=WALK))

to_triage = model.add(Move("to_triage", speed=WALK))
triage = model.add(Service("triage", nurses, dist.uniform(3, 7), priority=lambda p: 50 + 6 - p.acuity,
                           place="triage_line"))
labs_q = model.add(SelectOutput("needs_labs", choose=lambda p, b: 0 if p.labs else 1, n=2))
draw = model.add(Split("draw_labs", 1))
courier = model.add(Move("courier", speed=90))
lab = model.add(Delay("lab", dist.expo(45.0), place="lab"))

to_waiting = model.add(Move("to_waiting", speed=WALK))
get_bed = model.add(Seize("get_bed", beds, priority=lambda p: 6 - p.acuity, timeout=patience, place="waiting"))
to_bed = model.add(Move("to_bed", speed=WALK))
treat = model.add(Service("treat", [doctors, nurses], lambda p, t, rng: TREAT[p.acuity].sample(rng),
                          priority=lambda p: 6 - p.acuity, on_preempted="resume", place="treatment"))
join = model.add(Combine("await_labs"))
free_bed = model.add(Release("free_bed", beds))
to_exit = model.add(Move("to_exit", to="exit", speed=WALK))
home = model.add(Sink("discharged"))
give_up = model.add(Move("give_up", to="exit", speed=WALK))
lwbs = model.add(Sink("lwbs", lost=True))

model.connect(arrive.out, door.inp)
model.connect(door.outs[0], to_resus.inp)
model.connect(to_resus.out, resus.inp)
model.connect(resus.out, resus_out.inp)
model.connect(resus_out.out, home.inp)
model.connect(door.outs[1], to_triage.inp)
model.connect(to_triage.out, triage.inp)
model.connect(triage.out, labs_q.inp)
model.connect(labs_q.outs[0], draw.inp)
model.connect(labs_q.outs[1], to_waiting.inp)
model.connect(draw.out, to_waiting.inp)
model.connect(draw.clones_out, courier.inp)
model.connect(courier.out, lab.inp)
model.connect(lab.out, join.inp)
model.connect(to_waiting.out, get_bed.inp)
model.connect(get_bed.out, to_bed.inp)
model.connect(get_bed.timeout_out, give_up.inp)
model.connect(give_up.out, lwbs.inp)
model.connect(to_bed.out, treat.inp)
model.connect(treat.out, join.inp)
model.connect(join.out, free_bed.inp)
model.connect(free_bed.out, to_exit.inp)
model.connect(to_exit.out, home.inp)
