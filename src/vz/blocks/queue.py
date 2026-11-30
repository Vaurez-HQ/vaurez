"""Queue: holds entities until downstream accepts."""
from vz.core.block import Block
from vz.core.errors import SimError
from vz.core.ports import withdraw

DISCIPLINES = ("fifo", "lifo", "priority", "random")


class Queue(Block):
    """`discipline` picks who leaves next: fifo, lifo, priority (highest entity.priority
    first, FIFO on ties), random, or callable(entities, queue) -> entity.
    If the picked entity is blocked downstream and a new arrival changes the pick,
    the blocked offer is withdrawn and the new pick is offered instead."""

    def __init__(self, id, *, discipline="fifo", **kw):
        if not callable(discipline) and discipline not in DISCIPLINES:
            raise ValueError(f"{id}: discipline must be one of {DISCIPLINES} or a callable")
        super().__init__(id, **kw)
        self.discipline = discipline
        self.inp = self._in("inp")
        self.out = self._out("out")

    def params(self):
        return {**super().params(), "discipline": self.discipline}

    def _setup(self):
        super()._setup()
        self._wake = None

    def _start(self):
        self.env.process(self._pump())

    def _entered(self, entity, port):
        self._poke()

    def _removing(self, entity):
        self._poke()

    def _poke(self):
        if self._wake is not None and not self._wake.triggered:
            self._wake.succeed()

    def _pick(self):
        d, c = self.discipline, self.contents
        if d == "fifo":
            return c[0]
        if d == "lifo":
            return c[-1]
        if d == "priority":
            return max(c, key=lambda e: getattr(e, "priority", 0))
        if d == "random":
            return self.model.rng.choice(c)
        e = d(list(c), self)
        if not any(x is e for x in c):
            raise SimError(f"{self.id}: discipline returned {e!r}, which is not in the queue")
        return e

    def _pump(self):
        while True:
            if not self.contents:
                self._wake = self.env.event()
                yield self._wake
                continue
            e = self._pick()
            ev = self.out.send(e)
            while not ev.triggered:
                self._wake = self.env.event()
                yield ev | self._wake
                if not ev.triggered and self._pick() is not e and withdraw(e, self.out):
                    break
