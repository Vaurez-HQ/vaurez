"""Move: a walk through the model's space."""
import math
import numbers

import simpy

from vz.core.block import Block, place_id
from vz.core.callables import call
from vz.core.errors import SimError
from vz.dist import as_sampler

VIA = ("paths", "straight")


class Move(Block):
    """Walks each entity from where it is to the place `to`, which takes length / speed.
    `to`: a place or its id, `callable(entity[, rng])` returning one, or None for the place of the
    block after this one. `speed`: number, Dist, or callable(entity, t[, rng]), above 0 (inf: no
    time); None is the space's speed. `via`: "paths" (the shortest route over the paths) or
    "straight". Each walk records one `move` row with its route, length, and time. An entity
    removed mid-walk is at the point it had reached."""

    def __init__(self, id, to=None, *, speed=None, via="paths", **kw):
        super().__init__(id, **kw)
        if via not in VIA:
            raise ValueError(f"{id}: via must be one of {VIA}, got {via!r}")
        if isinstance(speed, numbers.Real) and not speed > 0:  # also NaN
            raise ValueError(f"{id}: speed must be above 0, got {speed!r}")
        self.to = to if callable(to) and not hasattr(to, "id") else place_id(id, to)
        self.speed, self.via = speed, via
        self._v = None if speed is None else as_sampler(speed, id)
        self.inp = self._in("inp")
        self.out = self._out("out")

    def params(self):
        return {**super().params(), "to": self.to, "speed": self.speed, "via": self.via}

    def _elaborated(self):
        space = self.model.space
        if space is None:
            raise SimError(f"{self.id}: a Move needs a space (set model.space)")
        self._to = self.to
        if self.to is None:
            after = self.out.target.block
            if after.place is None:
                raise SimError(f"{self.id}: has no `to`, and {after.id}, the block after it, has no place")
            self._to = after.place
        elif not callable(self.to) and self.to not in space.places:
            raise SimError(f"{self.id}: no place {self.to!r} in the model's space")

    def _setup(self):
        super()._setup()
        self._procs = {}
        self._walks = {}  # entity -> (t0, time, start, paths, to, length), while it walks

    def _entered(self, entity, port):
        self._procs[entity] = self.env.process(self._walk(entity))

    def _destination(self, entity) -> str:
        if not callable(self._to):
            return self._to
        got = call(self._to, 1, entity, rng=self.model.rng)
        to = getattr(got, "id", got)
        if not isinstance(to, str) or to not in self.model.space.places:
            raise SimError(f"{self.id}: to returned {got!r}, which is not a place of the model's space")
        return to

    def _walk(self, entity):
        try:
            space, start = self.model.space, entity.at
            if start is None:
                raise SimError(f"{self.id}: {entity!r} has no location to walk from; give the block that "
                               f"creates it (or one before this Move) a place")
            to = self._destination(entity)
            try:
                paths, length = space.route(start, to) if self.via == "paths" else ([], space.straight(start, to))
            except SimError as ex:
                raise SimError(f"{self.id}: {entity!r}: {str(ex).removeprefix('space: ')}") from None
            v = space.speed if self._v is None else self._v(self.model, entity)
            if not v > 0:
                raise SimError(f"{self.id}: speed {v!r} at t={self.now}; a speed must be above 0")
            time = 0.0 if length == 0 or v == math.inf else length / v
            self.model.record("move", entity, self, data={"from": _json(start), "to": to, "paths": paths,
                                                          "length": float(length), "time": time})
            self._walks[entity] = (self.now, time, start, paths, to, length)
            yield self.env.timeout(time)
            del self._walks[entity]
            entity.at = to
            yield self.out.send(entity)
        except simpy.Interrupt:
            return
        finally:
            self._procs.pop(entity, None)

    def _removing(self, entity):
        walk = self._walks.pop(entity, None)
        if walk is not None:  # cut short: it is at the point it had reached
            t0, time, start, paths, to, length = walk
            done = length * (self.now - t0) / time if time else length
            entity.at = self.model.space.reached(start, paths, to, done)
        p = self._procs.pop(entity, None)
        if p is not None and p is not self.env.active_process:
            p.interrupt()


def _json(at):
    """A location as row data: a place id, {"path", "at"}, or {"x", "y"}."""
    if isinstance(at, str):
        return at
    return {"x": at[1], "y": at[2]} if len(at) == 3 else {"path": at[0], "at": at[1]}
