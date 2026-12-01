"""Queue: holds entities until downstream accepts."""
from vz.core.block import Block
from vz.core.callables import call
from vz.core.errors import SimError
from vz.core.ports import offer, withdraw
from vz.dist import as_sampler

DISCIPLINES = ("fifo", "lifo", "priority", "random")


class Queue(Block):
    """`discipline` picks who leaves next: fifo, lifo, priority (highest first, FIFO on ties),
    random, or callable(entities, queue) -> entity. With "priority", `priority` is the attribute
    name to read (default "priority") or callable(entity) -> number.
    If the picked entity is blocked downstream and a new arrival changes the pick,
    the blocked offer is withdrawn and the new pick is offered instead.
    `timeout` (number, Dist, or callable(entity, t)): patience per entity; on expiry the entity
    leaves through `timeout_out` (reneging). `on_at_head(entity, queue)`: the pick changed."""

    def __init__(self, id, *, discipline="fifo", priority=None, timeout=None, on_at_head=None, **kw):
        if not callable(discipline) and discipline not in DISCIPLINES:
            raise ValueError(f"{id}: discipline must be one of {DISCIPLINES} or a callable")
        if priority is not None and discipline != "priority":
            raise ValueError(f"{id}: priority needs discipline='priority'")
        if priority is not None and not (callable(priority) or isinstance(priority, str)):
            raise ValueError(f"{id}: priority must be an attribute name or callable(entity)")
        super().__init__(id, **kw)
        self.discipline = discipline
        self.priority = priority
        self.timeout = timeout
        self._patience = None if timeout is None else as_sampler(timeout, id)
        self.on_at_head = on_at_head
        self.inp = self._in("inp")
        self.out = self._out("out")
        if timeout is not None:
            self.timeout_out = self._out("timeout_out")

    def params(self):
        return {**super().params(), "discipline": self.discipline, "priority": self.priority, "timeout": self.timeout}

    def _setup(self):
        super()._setup()
        self._wake = None
        self._head = None
        self._visit = {}  # entity -> token of its current visit (stale timers check it)
        self._leaving = set()  # entities offered through timeout_out

    def _start(self):
        self.env.process(self._pump())

    def _entered(self, entity, port):
        if self._patience is not None:
            self._visit[entity] = token = object()
            self.env.process(self._renege(entity, token))
        self._poke()

    def _removing(self, entity):
        self._visit.pop(entity, None)
        self._poke()

    def _remove(self, entity):
        super()._remove(entity)
        self._visit.pop(entity, None)
        self._leaving.discard(entity)
        self._poke()

    def _poke(self):
        if self._wake is not None and not self._wake.triggered:
            self._wake.succeed()

    def _renege(self, entity, token):
        yield self.env.timeout(self._patience(self.model, entity))
        if self._visit.get(entity) is not token:
            return  # left, or removed and back on a new visit
        del self._visit[entity]
        withdraw(entity, self.out)  # if it is the pick; the pump re-picks
        self._leaving.add(entity)
        self._poke()  # its renege offer may block: the next pick must be offered now, not when it leaves
        yield offer(entity, self.timeout_out, exit_data={"reason": "timeout"})

    def _candidates(self):
        return [e for e in self.contents if e not in self._leaving] if self._leaving else self.contents

    def _pick(self):
        d, c = self.discipline, self._candidates()
        if d == "fifo":
            return c[0]
        if d == "lifo":
            return c[-1]
        if d == "priority":
            p = self.priority
            if callable(p):
                return max(c, key=lambda e: call(p, 1, e, rng=self.model.rng))
            return max(c, key=lambda e, a=p or "priority": getattr(e, a, 0))
        if d == "random":
            return self.model.rng.choice(c)
        e = call(d, 2, list(c), self, rng=self.model.rng)
        if not any(x is e for x in c):
            raise SimError(f"{self.id}: discipline returned {e!r}, which is not in the queue")
        return e

    def _pump(self):
        while True:
            if not self._candidates():
                self._head = None
                self._wake = self.env.event()
                yield self._wake
                continue
            e = self._pick()
            if e is not self._head:
                self._head = e
                if self.on_at_head:
                    self.on_at_head(e, self)
                    if e.block is not self or e in self._leaving:
                        continue  # the hook removed it: pick again
            ev = self.out.send(e)
            while not ev.triggered:
                self._wake = self.env.event()
                yield ev | self._wake
                if ev.triggered:
                    break
                if e.block is not self or e in self._leaving:
                    break  # its offer was withdrawn (timeout); that event never fires
                if self._pick() is not e and withdraw(e, self.out):
                    break
