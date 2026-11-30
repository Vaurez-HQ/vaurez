"""Seize, Release, Service."""
from vz.core.block import Block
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
