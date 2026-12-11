"""Batch / Unbatch: group entities into a batch entity and split it back."""
import functools

from vz.core.block import Block
from vz.core.callables import call
from vz.core.entity import Entity, end
from vz.core.errors import SimError
from vz.dist import as_sampler


class Batch(Block):
    """Collects arriving entities and closes a batch when `size` are present, when
    `close(members, block)` returns true (checked on each arrival), or `timeout` after the first
    member (partial batch). The batch entity (`entity` factory) carries `.members` and leaves
    through `out`. `permanent=True` destroys the members instead. `on_batch(batch, members)`
    may set the batch entity's attributes."""

    def __init__(self, id, size=None, *, close=None, timeout=None, permanent=False, entity=Entity,
                 on_batch=None, **kw):
        if size is None and close is None and timeout is None:
            raise ValueError(f"{id}: give at least one of size, close, or timeout")
        if size is not None and (not isinstance(size, int) or size < 1):
            raise ValueError(f"{id}: size must be an int >= 1")
        super().__init__(id, **kw)
        self.size, self.close, self.timeout = size, close, timeout
        self._t = None if timeout is None else as_sampler(timeout, id)
        self.permanent, self.entity, self.on_batch = permanent, entity, on_batch
        self.inp = self._in("inp")
        self.out = self._out("out")

    def params(self):
        return {**super().params(), "size": self.size, "close": self.close, "timeout": self.timeout,
                "permanent": self.permanent, "entity": self.entity, "on_batch": self.on_batch}

    def _setup(self):
        super()._setup()
        self._members = []
        self._timer = None  # token of the current batch's timeout process

    def _entered(self, entity, port):
        self._members.append(entity)
        if len(self._members) == 1 and self._t is not None:
            self._timer = token = object()
            self.env.process(self._expire(token, self._t(self.model, entity)))
        if (self.size is not None and len(self._members) >= self.size) or (
                self.close is not None and call(self.close, 2, list(self._members), self, rng=self.model.rng)):
            self._close()

    def _expire(self, token, dt):
        yield self.env.timeout(dt)
        if self._timer is token:
            self._close()

    def _removing(self, entity):
        self._members = [m for m in self._members if m is not entity]

    def _close(self):
        members, self._members, self._timer = self._members, [], None
        if not members:
            return
        model = self.model
        b = model.new_entity(self.entity, self)
        if b.at is None:
            b.at = members[0].at  # an unplaced Batch: the batch is where its first member is
        for m in members:
            if self.permanent:
                if m.held:
                    raise SimError(f"{self.id}: {m!r} destroyed in a permanent batch while holding {m.held}")
                model.record("destroy", m, self, data={"into": b.id})
            else:
                model.record("batch", m, self, data={"into": b.id})
            self.contents.remove(m)
            m.block = None
            if self.permanent:
                end(m)
        b.members = [] if self.permanent else members
        self.contents.append(b)
        model.record("create", b, self, data={"type": type(b).__name__, "attrs": b.traced_values(),
                                              "members": [m.id for m in b.members]})
        if self.on_batch:
            self.on_batch(b, members)
        self.env.process(self._send(b))
        self._space_freed()

    def _send(self, entity):
        yield self.out.send(entity)


class Unbatch(Block):
    """Splits a batch entity: its members reappear here in order and leave through `out`; the
    batch entity is destroyed. One level per Unbatch. An entity without members passes through."""

    def __init__(self, id, **kw):
        super().__init__(id, **kw)
        self.inp = self._in("inp")
        self.out = self._out("out")

    def _entered(self, entity, port):
        members = getattr(entity, "members", None)
        if not members:
            self.env.process(self._send(entity))
            return
        model = self.model
        for m in members:
            model.record("unbatch", m, self, data={"from": entity.id})
            self.contents.append(m)
            m.block = self
            m.at = entity.at  # members come out where the batch is
        model.record("destroy", entity, self, data={"unbatched": len(members)})
        self.contents.remove(entity)
        entity.block = None
        entity.members = []
        end(entity)
        for m in members:
            self.env.process(self._send(m))

    def _send(self, entity):
        yield self.out.send(entity)


def _count_ok(n) -> bool:
    return isinstance(n, int) and not isinstance(n, bool) and n >= 0


class Split(Block):
    """Each entering entity (the original) gets `copies` clones, created here: an int >= 0 or
    `copies(original) -> int`. Clones copy the original's traced attributes, or come from
    `clone(original, i) -> Entity`. The original leaves through `out`, the clones through
    `clones_out`. With 0 copies only the original leaves. The pair belongs to the Combines reachable
    from both outputs; any other Combine lets these clones and this original pass."""

    def __init__(self, id, copies=1, *, clone=None, **kw):
        if not callable(copies) and not _count_ok(copies):
            raise ValueError(f"{id}: copies must be an int >= 0 or a callable")
        super().__init__(id, **kw)
        self.copies, self.clone = copies, clone
        self.inp = self._in("inp")
        self.out = self._out("out")
        self.clones_out = self._out("clones_out")

    def params(self):
        return {**super().params(), "copies": self.copies, "clone": self.clone}

    def _setup(self):
        super()._setup()

        def reach(port):
            seen, todo = set(), [port.target.block]
            while todo:
                b = todo.pop()
                if b not in seen:
                    seen.add(b)
                    todo += [p.target.block for p in b.outputs if p.target is not None]
            return seen
        # ponytail: static wiring only; a reroute (on_full=InPort) or remove(to=...) path is not followed
        self._combines = {b for b in reach(self.out) & reach(self.clones_out) if isinstance(b, Combine)}

    def _entered(self, entity, port):
        model, new = self.model, []
        n = call(self.copies, 1, entity, rng=model.rng) if callable(self.copies) else self.copies
        if not _count_ok(n):
            raise SimError(f"{self.id}: copies returned {n!r}, expected an int >= 0")
        for i in range(n):
            # ponytail: the default clone calls type(original)(**traced attrs); pass clone= for other constructors
            make = functools.partial(call, self.clone, 2, entity, i, rng=model.rng) if self.clone else (
                lambda: type(entity)(**entity.traced_values()))
            c = model.new_entity(make, self)
            c.clone_of, c._by = entity, self
            c.at = entity.at  # a clone starts where its original is
            self.contents.append(c)
            model.record("create", c, self, data={"type": type(c).__name__, "attrs": c.traced_values(),
                                                  "clone_of": entity.id})
            new.append(c)
        entity.clones = [*entity.clones, *new]
        self.env.process(self._send(entity, self.out))
        for c in new:
            self.env.process(self._send(c, self.clones_out))

    def _send(self, entity, port):
        yield port.send(entity)


class Combine(Block):
    """Holds an original and its clones as they arrive. Releases the original once every clone
    still alive has arrived (or when `need(original, arrived_clones)` is true); the arrived clones
    are destroyed. Anything else passes straight through. Only pairs whose Split reaches this
    Combine from both of its outputs count here. Nested pairs combine innermost first: a clone that
    was split again waits here as an original for its own live clones."""

    def __init__(self, id, *, need=None, **kw):
        super().__init__(id, **kw)
        self.need = need
        self.inp = self._in("inp")
        self.out = self._out("out")

    def params(self):
        return {**super().params(), "need": self.need}

    def _setup(self):
        super()._setup()
        self._waiting = {}  # original id -> [original or None, [arrived clones]]

    def _pairs(self, clone) -> bool:
        by = getattr(clone, "_by", None)
        return by is None or self in by._combines

    def _mine(self, original) -> list:
        return [c for c in original.clones if self._pairs(c)]

    def _entered(self, entity, port):
        orig = entity.clone_of
        attached = orig is not None and self._pairs(entity) and any(c is entity for c in orig.clones)
        mine = self._mine(entity)
        # A clone that was split again pairs with its own clones first: its Split is the more recent.
        if mine and (not attached or any(not getattr(c, "_ended", False) for c in mine)):
            self._waiting.setdefault(entity.id, [None, []])[0] = entity
            entity._combine = self
            self._check(entity)
        elif attached and getattr(orig, "_ended", False):
            self._orphan(entity)
        elif attached:
            self._waiting.setdefault(orig.id, [None, []])[1].append(entity)
            self._check(orig)
        else:
            self.env.process(self._send(entity))

    def _check(self, original):
        entry = self._waiting.get(original.id)
        if entry is None or entry[0] is None:
            return
        arrived, mine = entry[1], self._mine(original)
        if self.need is not None:
            go = call(self.need, 2, original, list(arrived), rng=self.model.rng)
        else:
            go = all(getattr(c, "_ended", False) or any(c is a for a in arrived) for c in mine)
        if not go:
            return
        del self._waiting[original.id]
        original.clones = [c for c in original.clones if not any(c is x for x in mine)]
        original._combine = None
        for c in arrived:
            if c.held:
                raise SimError(f"{self.id}: {c!r} combined while holding {c.held}")
            self.model.record("destroy", c, self, data={"combined_into": original.id})
            self.contents.remove(c)
            c.block = None
            end(c)
        self.env.process(self._send(original))
        self._space_freed()

    def _waiting_clone(self, clone):
        entry = self._waiting.get(clone.clone_of.id)
        return entry is not None and any(c is clone for c in entry[1])

    def _orphan(self, clone):
        """`clone`'s original has ended, so nothing will ever combine it: destroy it here."""
        entry = self._waiting.get(clone.clone_of.id)
        if entry is not None:
            entry[1][:] = [c for c in entry[1] if c is not clone]
            if entry[0] is None and not entry[1]:
                del self._waiting[clone.clone_of.id]
        if clone.held:
            raise SimError(f"{self.id}: orphan {clone!r} destroyed while holding {clone.held}")
        self.model.record("destroy", clone, self, data={"reason": "orphan", "clone_of": clone.clone_of.id})
        self.contents.remove(clone)
        clone.block = None
        end(clone)
        self._space_freed()

    def _removing(self, entity):
        orig = entity.clone_of
        entry = self._waiting.get(entity.id) or (self._waiting.get(orig.id) if orig is not None else None)
        if entry is None:
            return
        if entry[0] is entity:
            entry[0] = None
            entity._combine = None
        else:
            entry[1][:] = [c for c in entry[1] if c is not entity]

    def _send(self, entity):
        yield self.out.send(entity)
