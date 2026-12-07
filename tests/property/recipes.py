"""Random model recipes for hypothesis. A recipe is a tree of frozen dataclasses, so hypothesis
shrinks it and a failing example prints as a readable model."""
import math
import os
from dataclasses import dataclass

from hypothesis import strategies as st

from vz import Entity, Model, dist, traced
from vz.blocks import (Batch, Combine, Custom, Delay, Hold, Move, Queue, Release, Seize, SelectOutput, Service, Sink,
                       Source, Split, Unbatch)
from vz.resources import ResourcePool
from vz.space import Space


class Job(Entity):
    priority = traced(0)


@dataclass(frozen=True)
class QueueS:
    capacity: float
    discipline: str
    on_full: str


@dataclass(frozen=True)
class DelayS:
    capacity: float
    mean: float
    expo: bool


@dataclass(frozen=True)
class ServiceS:
    size: int
    mean: float
    on_preempted: str | None  # None: no preemption


@dataclass(frozen=True)
class SelectS:
    policy: str
    branches: tuple


@dataclass(frozen=True)
class BatchS:
    size: int
    timeout: float | None
    inner: tuple


@dataclass(frozen=True)
class SplitS:
    copies: int
    inner: tuple
    clone_inner: tuple


@dataclass(frozen=True)
class HoldS:
    period: float


@dataclass(frozen=True)
class MoveS:
    to: int  # the place, by index; a recipe with no space skips the stage
    speed: float
    capacity: float
    straight: bool


@dataclass(frozen=True)
class SeizeS:
    size: int
    inner: tuple


@dataclass(frozen=True)
class Recipe:
    interarrival: float
    stages: tuple
    feedback: float  # probability of looping back to the start; 0 means no feedback edge
    remover: bool  # a Custom start process removes random entities
    places: int = 0  # the space's points, joined in a ring; 0 means no space, and Move stages are skipped


# Part D scales these up for the overnight run: VZ_HYP_DEPTH (nesting) and VZ_HYP_WIDTH (stages per chain).
DEPTH = int(os.environ.get("VZ_HYP_DEPTH", 2))
WIDTH = int(os.environ.get("VZ_HYP_WIDTH", 3))

CAP = st.sampled_from([1, 2, 3, math.inf])
MEAN = st.sampled_from([0.0, 0.5, 1.0, 2.0])


def leaf(can_drop):
    """`can_drop` is False inside Batch and Seize pairs: dropping a batch with members or an entity
    holding units is a SimError by design (spec, Plan 3 decisions), so a valid recipe never does it."""
    return st.one_of(
        st.builds(QueueS, CAP, st.sampled_from(["fifo", "lifo", "priority", "random"]),
                  st.sampled_from(["block", "drop"] if can_drop else ["block"])),
        st.builds(DelayS, CAP, MEAN, st.booleans()),
        st.builds(ServiceS, st.integers(1, 3), MEAN,
                  st.sampled_from([None, "resume", "restart", *(["drop"] if can_drop else [])])),
        st.builds(HoldS, st.sampled_from([1.0, 3.0, 7.0])),
        st.builds(MoveS, st.integers(0, 4), st.sampled_from([0.5, 2.0, math.inf]), CAP, st.booleans()),
    )


def chains(depth, can_drop, min_size=0):
    if depth == 0:
        return st.lists(leaf(can_drop), min_size=min_size, max_size=WIDTH).map(tuple)
    sub = lambda drop: chains(depth - 1, drop)
    pair = st.one_of(
        st.builds(SelectS, st.sampled_from(["probs", "round_robin", "shortest_queue", "first_free"]),
                  st.lists(sub(can_drop), min_size=2, max_size=3).map(tuple)),
        st.builds(BatchS, st.integers(1, 3), st.sampled_from([None, 2.0]), sub(False)),
        st.builds(SplitS, st.integers(1, 2), sub(can_drop), sub(can_drop)),
        st.builds(SeizeS, st.integers(1, 2), sub(False)),
    )
    return st.lists(st.one_of(leaf(can_drop), pair), min_size=min_size, max_size=WIDTH).map(tuple)


recipes = st.builds(Recipe, st.sampled_from([0.3, 1.0, 2.5]), chains(DEPTH, True, min_size=1),
                    st.sampled_from([0.0, 0.0, 0.2]), st.booleans(), st.sampled_from([0, 0, 2, 3, 5]))


def build(recipe, seed) -> Model:
    m = Model(seed=seed)
    n = iter(range(10**6))
    name = lambda kind: f"{kind}{next(n)}"
    flow = []  # blocks entities flow through, for the remover

    def add(block):
        flow.append(block)
        return m.add(block)

    def link(outs, inp):
        for o in outs:
            m.connect(o, inp)

    def chain(stages, outs):
        for s in stages:
            outs = stage(s, outs)
        return outs

    def stage(s, outs):
        if isinstance(s, MoveS):
            if not recipe.places:
                return outs
            b = add(Move(name("move"), to=f"p{s.to % recipe.places}", speed=s.speed, capacity=s.capacity,
                         via="straight" if s.straight else "paths"))
        elif isinstance(s, QueueS):
            b = add(Queue(name("queue"), capacity=s.capacity, discipline=s.discipline, on_full=s.on_full))
        elif isinstance(s, DelayS):
            b = add(Delay(name("delay"), dist.expo(s.mean) if s.expo and s.mean else s.mean, capacity=s.capacity))
        elif isinstance(s, ServiceS):
            pool = m.add(ResourcePool(name("pool"), s.size))
            b = add(Service(name("service"), pool, dist.expo(s.mean) if s.mean else 0.0,
                            priority=lambda e: getattr(e, "priority", 0),
                            preempt=s.on_preempted is not None, on_preempted=s.on_preempted))
        elif isinstance(s, HoldS):
            b = add(Hold(name("hold")))

            def toggle(_, hold=b, period=s.period):
                while True:
                    yield hold.env.timeout(period)
                    hold.toggle()
            m.add(Custom(name("toggler"), None, inputs=0, outputs=0, start=toggle))
        elif isinstance(s, SelectS):
            k = len(s.branches)
            kw = dict(probs=[1 / k] * k) if s.policy == "probs" else dict(policy=s.policy, n=k)
            sel = add(SelectOutput(name("select"), **kw))
            link(outs, sel.inp)
            return [o for i, br in enumerate(s.branches) for o in chain(br, [sel.outs[i]])]
        elif isinstance(s, BatchS):
            b = add(Batch(name("batch"), s.size, timeout=s.timeout))
            link(outs, b.inp)
            u = add(Unbatch(name("unbatch")))
            link(chain(s.inner, [b.out]), u.inp)
            return [u.out]
        elif isinstance(s, SplitS):
            b = add(Split(name("split"), s.copies))
            link(outs, b.inp)
            c = add(Combine(name("combine")))
            link(chain(s.inner, [b.out]), c.inp)
            link(chain(s.clone_inner, [b.clones_out]), c.inp)
            return [c.out]
        elif isinstance(s, SeizeS):
            pool = m.add(ResourcePool(name("pool"), s.size))
            b = add(Seize(name("seize"), pool))
            link(outs, b.inp)
            r = add(Release(name("release")))
            link(chain(s.inner, [b.out]), r.inp)
            return [r.out]
        link(outs, b.inp)
        return [b.out]

    if recipe.places:  # points on a ring, so every place is reachable; the Source is at the first
        sp = m.space = Space()
        for i in range(recipe.places):
            sp.point(f"p{i}", 3.0 * i, (7 * i) % 5)
        for i in range(recipe.places - (recipe.places == 2)):
            sp.path(f"p{i}", f"p{(i + 1) % recipe.places}")
    src = add(Source("src", dist.expo(recipe.interarrival), entity=lambda: Job(priority=m.rng.randint(0, 2)),
                     place="p0" if recipe.places else None))
    sink = m.add(Sink("sink"))
    if recipe.feedback:
        entry = add(Delay("entry", 0.0))
        m.connect(src.out, entry.inp)
        loop = add(SelectOutput("loop", probs=[recipe.feedback, 1 - recipe.feedback]))
        link(chain(recipe.stages, [entry.out]), loop.inp)
        m.connect(loop.outs[0], entry.inp)
        m.connect(loop.outs[1], sink.inp)
    else:
        link(chain(recipe.stages, [src.out]), sink.inp)

    if recipe.remover:
        def remove_randomly(blk):
            while True:
                yield blk.env.timeout(m.rng.expovariate(1 / 5))
                cands = [(b, e) for b in flow for e in b.contents if not e.held and not getattr(e, "members", None)]
                if cands:
                    b, e = m.rng.choice(cands)
                    b.remove(e)
        m.add(Custom("remover", None, inputs=0, outputs=0, start=remove_randomly))
    return m
