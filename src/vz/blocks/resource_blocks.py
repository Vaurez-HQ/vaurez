"""Seize, Release, Service."""
import simpy

from vz.core.block import Block
from vz.core.ports import lose
from vz.dist import as_sampler
from vz.resources.dispatch import describe, normalize, release


def _priority(p, entity):
    return p(entity) if callable(p) else p


class Seize(Block):
    """Acquire units (see Plan 2 request spec), then send on while holding them.
    `priority`: number or callable(entity); higher first. `preempt`: may take units from
    lower-priority preemptible Service holders."""

    def __init__(self, id, resources=None, *, alternatives=None, priority=0, preempt=False, **kw):
        super().__init__(id, **kw)
        self.options = normalize(resources, alternatives)
        self.priority = priority
        self.preempt = preempt
        self.inp = self._in("inp")
        self.out = self._out("out")

    def params(self):
        return {**super().params(), "options": describe(self.options), "priority": self.priority, "preempt": self.preempt}

    def _entered(self, entity, port):
        self.env.process(self._run(entity))

    def _run(self, entity):
        yield self.model._dispatch.request(entity, self, self.options, _priority(self.priority, entity), self.preempt)
        yield self.out.send(entity)

    def _removing(self, entity):
        # ponytail: the waiting process is left suspended on an event that never fires; it is garbage
        self.model._dispatch.cancel(entity)


class Release(Block):
    """Release all held units, or only those of `resources` (a pool or list of pools)."""

    def __init__(self, id, resources=None, **kw):
        super().__init__(id, **kw)
        self.pools = None if resources is None else (list(resources) if isinstance(resources, (list, tuple)) else [resources])
        self.inp = self._in("inp")
        self.out = self._out("out")

    def params(self):
        return {**super().params(), "resources": None if self.pools is None else [p.id for p in self.pools]}

    def _entered(self, entity, port):
        units = [u for u in entity.held if self.pools is None or any(u.pool is p for p in self.pools)]
        release(entity, units, self)
        self.env.process(self._send(entity))

    def _send(self, entity):
        yield self.out.send(entity)


PREEMPTED = (None, "resume", "restart", "drop")


class Service(Block):
    """Seize, delay, release, send, in one block; waiting entities stay in its contents.
    `preempt`: this block's requests may take units from lower-priority preemptible holders.
    `on_preempted`: None (not preemptible), "resume" (remaining time), "restart" (fresh sample),
    or "drop" (entity leaves as lost)."""

    def __init__(self, id, resources=None, delay=0.0, *, alternatives=None, priority=0, preempt=False,
                 on_preempted=None, **kw):
        if on_preempted not in PREEMPTED:
            raise ValueError(f"{id}: on_preempted must be one of {PREEMPTED}")
        super().__init__(id, **kw)
        self.options = normalize(resources, alternatives)
        self.delay = delay
        self._d = as_sampler(delay)
        self.priority = priority
        self.preempt = preempt
        self.on_preempted = on_preempted
        self.inp = self._in("inp")
        self.out = self._out("out")

    def params(self):
        return {**super().params(), "options": describe(self.options), "delay": self.delay,
                "priority": self.priority, "preempt": self.preempt, "on_preempted": self.on_preempted}

    def _setup(self):
        super()._setup()
        self._procs = {}
        self._held = {}

    def _entered(self, entity, port):
        self._procs[entity] = self.env.process(self._serve(entity))

    def _serve(self, e):
        remaining = None
        while True:
            dur = start = None
            try:
                units = yield self.model._dispatch.request(
                    e, self, self.options, _priority(self.priority, e), self.preempt, self.on_preempted is not None)
                self._held[e] = units
                dur = remaining if remaining is not None else self._d(self.model, e)
                start = self.now
                yield self.env.timeout(dur)
                break
            except simpy.Interrupt as i:
                if i.cause == "removed":
                    return
                if self.on_preempted == "drop":
                    del self._procs[e]
                    lose(e, self.out, self, None, {"reason": "preempted"})
                    return
                resume = self.on_preempted == "resume" and start is not None
                remaining = dur - (self.now - start) if resume else None
        release(e, self._held.pop(e), self)
        del self._procs[e]
        yield self.out.send(e)

    def _removing(self, entity):
        proc = self._procs.pop(entity, None)
        if proc is None:  # already released, blocked on its send: remove() withdraws that
            return
        self.model._dispatch.cancel(entity)
        if entity in self._held:
            release(entity, self._held.pop(entity), self)
        proc.interrupt("removed")

    def _preempted(self, entity):
        """Called by the dispatcher after it released this entity's units."""
        self._held.pop(entity, None)
        self._procs[entity].interrupt()
