"""Call center (dogfood model 3).

Problem statement (written before the model):
    Time unit = minute, day = 1440, the center is open 24h. Calls arrive as a Poisson process
    whose rate changes by hour of day (calls/min): 00-07 0.4, 07-09 1.5, 09-12 3.0, 12-14 2.5,
    14-17 3.0, 17-21 1.5, 21-24 0.6.
    Each call is billing (60%) or tech (40%), and Spanish-speaking with probability 0.15.
    Handle time: billing gamma(2, 2.5) (mean 5), tech gamma(2, 4) (mean 8).
    Agents come in three skill groups, staffed by time of day (00, 07, 12, 13, 17, 21):
      billing_en 3, 14, 10, 14, 8, 3 (the 12-13 dip is the lunch break)
      tech_en    2,  9,  6,  9, 5, 2
      bilingual  1,  5,  4,  5, 3, 1 (handles billing and tech, English and Spanish)
    Routing: English billing goes to billing_en, overflowing to bilingual when no billing_en
    agent is free; English tech likewise with tech_en; Spanish only to bilingual.
    Callers hang up after exponential patience mean 4 min of waiting (abandonment).
    Callback: a caller who arrives when 5 or more callers already wait for the same group is
    offered a callback; half accept. Callbacks wait in a list and are released to the group
    whenever one of its agents finishes a call and an agent is free; a released callback
    waits with low priority and never abandons.
    Questions: service level (answered within 20 s) by hour, abandonment rate, average speed
    of answer, agent utilization per group, callbacks per day.

    uv run vz run examples/dogfood/call_center.py --until 10080 --warmup 1440 --reps 10

EXPECTED (back of envelope, before running):
    Calls per day = 0.4*420 + 1.5*120 + 3*180 + 2.5*120 + 3*180 + 1.5*240 + 0.6*180 = 2196.
    Work = 2196 * (0.6*5 + 0.4*8) = 13615 agent-min/day. Agent-min on shift per day:
    billing_en 11880, tech_en 7620, bilingual 4260, total 23760, so overall utilization
    about 0.57 (a bit less after abandonment).
    Peak 09-12: billing_en 7.65 Erlangs on 14 (fine), tech_en 8.16 on 9 (tight, overflows),
    Spanish 2.79 on 5 bilingual plus overflow: bilingual runs hot.
    Lunch 12-13 at 2.5/min: tech_en 6.8 Erlangs on 6 agents is overloaded, so abandonment and
    callbacks concentrate there. Guess abandonment 3 to 8% overall, mostly tech and lunch;
    service level above 80% at night and in the afternoon, well below it at lunch.
"""
from vz import Entity, Model, dist, traced
from vz.blocks import Custom, SelectOutput, Service, Sink, Source, Wait
from vz.resources import ResourcePool

DAY = 1440
RATES = [(0, 0.4), (420, 1.5), (540, 3.0), (720, 2.5), (840, 3.0), (1020, 1.5), (1260, 0.6)]
LMAX = 3.0
HANDLE = {"billing": dist.gamma(2, 2.5), "tech": dist.gamma(2, 4.0)}

model = Model(seed=303)


def rate(t):
    tod = t % DAY
    return [r for s, r in RATES if s <= tod][-1]


def interarrival(_, t):
    """Nonhomogeneous Poisson by thinning (vz has no built-in)."""
    s = t
    while True:
        s += model.rng.expovariate(LMAX)
        if model.rng.random() < rate(s) / LMAX:
            return s - t


class Call(Entity):
    topic = traced("billing")
    spanish = traced(False)
    callback = traced(False)


def new_call():
    return Call(topic="billing" if model.rng.random() < 0.6 else "tech", spanish=model.rng.random() < 0.15)


def staff(*ks):
    return ResourcePool(ks[0], schedule=list(zip((0, 420, 720, 780, 1020, 1260), ks[1:])), period=DAY)


billing_en = model.add(staff("billing_en", 3, 14, 10, 14, 8, 3))
tech_en = model.add(staff("tech_en", 2, 9, 6, 9, 5, 2))
bilingual = model.add(staff("bilingual", 1, 5, 4, 5, 3, 1))
GROUPS = {"billing": [billing_en, bilingual], "tech": [tech_en, bilingual], "spanish": [bilingual]}


def group(c):
    return "spanish" if c.spanish else c.topic


def waiting(svc):
    return sum(1 for e in svc.contents if not e.held)


def abandon_watch(c, block):
    """Service has no patience option (see F13): timer plus remove()."""
    if c.callback:
        return

    def watch():
        yield block.env.timeout(model.rng.expovariate(1 / 4.0))
        if c.block is block and not c.held:
            block.remove(c, to=abandoned.inp)

    block.env.process(watch())


def agent_free(c, block):
    return any(u.available for p in GROUPS[group(c)] for u in p.units)


calls = model.add(Source("calls", interarrival, entity=new_call))
svcs = {g: model.add(Service(f"answer_{g}", alternatives=pools, delay=lambda c, t: HANDLE[c.topic].sample(model.rng),
                             priority=lambda c: -1 if c.callback else 0, on_enter=abandon_watch,
                             on_exit=lambda c, b: model.signal()))
        for g, pools in GROUPS.items()}
names = list(svcs)


def route(c, block):
    """0..2: straight to a group; 3: offered a callback and accepted."""
    i = names.index(group(c))
    if not c.callback and waiting(svcs[names[i]]) >= 5 and model.rng.random() < 0.5:
        return 3
    return i


router = model.add(SelectOutput("router", choose=route, n=4))
callbacks = model.add(Wait("callbacks", condition=agent_free))


def mark_callback(block, c, port):
    c.callback = True
    yield block.send(c)


take_cb = model.add(Custom("take_callback", mark_callback))
abandoned = model.add(Sink("abandoned", lost=True))
done = model.add(Sink("done"))

model.connect(calls.out, router.inp)
for i, g in enumerate(names):
    model.connect(router.outs[i], svcs[g].inp)
    model.connect(svcs[g].out, done.inp)
model.connect(router.outs[3], take_cb.inp)
model.connect(take_cb.out, callbacks.inp)
model.connect(callbacks.out, router.inp)
