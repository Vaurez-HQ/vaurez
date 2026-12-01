"""Source, Sink, Delay."""
import simpy

from vz.core.block import Block
from vz.core.entity import Entity, end
from vz.core.errors import SimError
from vz.dist import as_sampler


class Source(Block):
    """Creates entities. `interarrival`: number, Dist, or callable(None, t).
    While downstream blocks, the source holds the entity and arrivals pause."""

    def __init__(self, id, interarrival, *, entity=Entity, limit=None, **kw):
        if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 0):
            raise ValueError(f"{id}: limit must be an int >= 0, or None for no limit")
        super().__init__(id, **kw)
        self.interarrival = interarrival
        self._ia = as_sampler(interarrival, id)
        self.entity = entity
        self.limit = limit
        self.out = self._out("out")

    def params(self):
        return {**super().params(), "interarrival": self.interarrival, "entity": self.entity, "limit": self.limit}

    def _start(self):
        self.env.process(self._run())

    def _run(self):
        n = 0
        while self.limit is None or n < self.limit:
            yield self.env.timeout(self._ia(self.model, None))
            e = self.model.new_entity(self.entity, self)
            self.contents.append(e)
            self.model.record("create", e, self, data={"type": type(e).__name__, "attrs": e.traced_values()})
            n += 1
            yield self.out.send(e)


class Sink(Block):
    """Destroys entities. `lost=True`: they left unserved (reneged, balked, gave up), so stats
    count them as drops and in loss_fraction; the destroy row carries `data={"lost": true}`."""

    def __init__(self, id, *, lost=False, **kw):
        super().__init__(id, **kw)
        self.lost = bool(lost)
        self.inp = self._in("inp")

    def params(self):
        return {**super().params(), "lost": self.lost}

    def _entered(self, entity, port):
        if entity.held:
            raise SimError(f"{self.id}: {entity!r} reached the sink still holding {entity.held}")
        if getattr(entity, "members", None):
            raise SimError(f"{self.id}: batch {entity!r} reached the sink with members inside; unbatch first")
        self.model.record("destroy", entity, self, data={"lost": True} if self.lost else None)
        self.contents.remove(entity)
        entity.block = None
        end(entity)


class Delay(Block):
    """Holds each entity for `delay` (number, Dist, or callable(entity, t)), then sends it on."""

    def __init__(self, id, delay, **kw):
        super().__init__(id, **kw)
        self.delay = delay
        self._d = as_sampler(delay, id)
        self.inp = self._in("inp")
        self.out = self._out("out")

    def params(self):
        return {**super().params(), "delay": self.delay}

    def _setup(self):
        super()._setup()
        self._procs = {}

    def _entered(self, entity, port):
        self._procs[entity] = self.env.process(self._hold(entity))

    def _hold(self, entity):
        try:
            yield self.env.timeout(self._d(self.model, entity))
            yield self.out.send(entity)
        except simpy.Interrupt:
            return
        finally:
            self._procs.pop(entity, None)

    def _removing(self, entity):
        p = self._procs.pop(entity, None)  # none yet if removed from on_enter
        if p is not None and p is not self.env.active_process:  # an on_blocked hook runs inside it
            p.interrupt()
