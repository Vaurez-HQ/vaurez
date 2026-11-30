"""Batch / Unbatch: group entities into a batch entity and split it back."""
from vz.core.block import Block
from vz.core.entity import Entity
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
        self._t = None if timeout is None else as_sampler(timeout)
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
                self.close is not None and self.close(list(self._members), self)):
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
        for m in members:
            if self.permanent:
                if m.held:
                    raise SimError(f"{self.id}: {m!r} destroyed in a permanent batch while holding {m.held}")
                model.record("destroy", m, self, data={"into": b.id})
                m._ended = True
            else:
                model.record("batch", m, self, data={"into": b.id})
            self.contents.remove(m)
            m.block = None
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
        model.record("destroy", entity, self, data={"unbatched": len(members)})
        self.contents.remove(entity)
        entity.block = None
        entity.members = []
        entity._ended = True
        for m in members:
            self.env.process(self._send(m))

    def _send(self, entity):
        yield self.out.send(entity)
