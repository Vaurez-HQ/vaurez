"""Hold and Wait: gates driven by explicit calls or by conditions re-checked at model.signal()."""
from vz.core.block import Block
from vz.core.callables import call
from vz.core.ports import drain, offer
from vz.dist import as_sampler
from vz.resources.pool import ResourcePool


class Hold(Block):
    """A gate entities pass in zero time. While closed it refuses offers, so upstream blocks.
    `open()`, `close()`, `toggle()`, or `condition(block) -> bool` re-evaluated at model.signal().
    Upstream offers one entity at a time, so opening and closing at the same instant passes only
    one. To let a whole group go at once, hold them in a Wait and call `Wait.free_all()`."""

    def __init__(self, id, open=True, *, condition=None, **kw):
        if "on_full" in kw:
            raise ValueError(f"{id}: a Hold always blocks upstream; on_full is fixed")
        super().__init__(id, **kw)
        self.initially_open, self.condition = bool(open), condition
        self.is_open = self.initially_open
        self.inp = self._in("inp")
        self.out = self._out("out")

    def params(self):
        return {**super().params(), "gate": {"open": self.initially_open, "condition": self.condition}}

    def can_accept(self, entity):
        return self.is_open and super().can_accept(entity)

    def _setup(self):
        super()._setup()
        self.is_open = self.initially_open if self.condition is None else bool(call(self.condition, 1, self, rng=self.model.rng))

    def _start(self):
        self.model.record("gate", block=self, data={"open": self.is_open})

    def _entered(self, entity, port):
        self.env.process(self._send(entity))

    def _send(self, entity):
        yield self.out.send(entity)

    def _set(self, state):
        if state == self.is_open:
            return
        self.is_open = state
        self.model.record("gate", block=self, data={"open": state})
        if state:
            drain(self)

    def open(self):
        self._set(True)

    def close(self):
        self._set(False)

    def toggle(self):
        self._set(not self.is_open)

    def _signal(self):
        if self.condition is not None:
            self._set(bool(call(self.condition, 1, self, rng=self.model.rng)))


class Wait(Block):
    """Entities stay until `free(entity)` / `free_all()`, until `condition(entity, block)` is true,
    or until `timeout` expires (they then leave through `timeout_out`).
    The condition is checked on arrival, at model.signal(), and, for pools in `signal_on`, after
    every release, capacity change, and repair in them. A check walks the contents in order, once,
    and each check sees the effects of earlier frees. `on_free(entity, block)` runs at once when
    an entity is freed (not on timeout): put side effects there and keep the condition pure."""

    def __init__(self, id, *, condition=None, timeout=None, signal_on=None, on_free=None, **kw):
        if signal_on is not None and not (isinstance(signal_on, (list, tuple))
                                          and all(isinstance(p, ResourcePool) for p in signal_on)):
            raise ValueError(f"{id}: signal_on must be a list of pools")
        super().__init__(id, **kw)
        self.condition, self.timeout = condition, timeout
        self.signal_on, self.on_free = signal_on, on_free
        self._patience = None if timeout is None else as_sampler(timeout, id)
        self.inp = self._in("inp")
        self.out = self._out("out")
        if timeout is not None:
            self.timeout_out = self._out("timeout_out")

    def params(self):
        return {**super().params(), "condition": self.condition, "timeout": self.timeout,
                "signal_on": None if self.signal_on is None else [p.id for p in self.signal_on],
                "on_free": self.on_free}

    def _setup(self):
        super()._setup()
        self._visit = {}  # entity -> token while it waits (not yet freed or timed out)

    def _entered(self, entity, port):
        self._visit[entity] = token = object()
        if self._patience is not None:
            self.env.process(self._expire(entity, token))
        if self.condition is not None and call(self.condition, 2, entity, self, rng=self.model.rng):
            self.free(entity)

    def free(self, entity):
        if self._visit.pop(entity, None) is not None:
            if self.on_free:
                self.on_free(entity, self)
            self.env.process(self._send(entity, self.out))

    def free_all(self):
        for e in [e for e in self.contents if e in self._visit]:
            self.free(e)

    def _signal(self):
        if self.condition is not None:
            for e in [e for e in self.contents if e in self._visit]:
                if call(self.condition, 2, e, self, rng=self.model.rng):
                    self.free(e)

    def _expire(self, entity, token):
        yield self.env.timeout(self._patience(self.model, entity))
        if self._visit.get(entity) is token:
            del self._visit[entity]
            yield offer(entity, self.timeout_out, exit_data={"reason": "timeout"})

    def _send(self, entity, port):
        yield port.send(entity)

    def _removing(self, entity):
        self._visit.pop(entity, None)
