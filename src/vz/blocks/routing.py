"""Routing blocks."""
from vz.core.block import Block
from vz.core.errors import SimError


class SelectOutput(Block):
    """Routes each entity to one of several outputs (out0, out1, ...), in zero time.
    Give `probs` (one per output, summing to 1) or `choose`: callable(entity, block) -> index, plus `n`."""

    def __init__(self, id, *, probs=None, choose=None, n=None, **kw):
        if (probs is None) == (choose is None):
            raise ValueError(f"{id}: give exactly one of probs or choose")
        if probs is not None:
            probs = list(probs)
            if any(p < 0 for p in probs) or abs(sum(probs) - 1) > 1e-9:
                raise ValueError(f"{id}: probs must be >= 0 and sum to 1")
            n = len(probs)
        elif n is None or n < 1:
            raise ValueError(f"{id}: choose needs n (number of outputs)")
        super().__init__(id, **kw)
        self.probs, self.choose = probs, choose
        self.inp = self._in("inp")
        self.outs = [self._out(f"out{i}") for i in range(n)]

    def params(self):
        return {**super().params(), "probs": self.probs, "choose": self.choose, "n": len(self.outs)}

    def _entered(self, entity, port):
        self.env.process(self._route(entity))

    def _route(self, entity):
        yield self.outs[self._index(entity)].send(entity)

    def _index(self, entity):
        if self.probs is not None:
            r, acc = self.model.rng.random(), 0.0
            for i, p in enumerate(self.probs):
                acc += p
                if r < acc:
                    return i
            return len(self.probs) - 1
        i = self.choose(entity, self)
        if not isinstance(i, int) or not 0 <= i < len(self.outs):
            raise SimError(f"{self.id}: choose returned {i!r}, expected 0..{len(self.outs) - 1}")
        return i
