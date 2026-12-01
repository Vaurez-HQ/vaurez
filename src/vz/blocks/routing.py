"""Routing blocks."""
from vz.core.block import Block
from vz.core.callables import call
from vz.core.errors import SimError
from vz.core.ports import admits

POLICIES = ("round_robin", "shortest_queue", "first_free")


class SelectOutput(Block):
    """Routes each entity to one of several outputs (out0, out1, ...), in zero time.
    Give exactly one of `probs` (one per output, summing to 1), `choose`: callable(entity, block)
    -> index, or `policy`: round_robin, shortest_queue (fewest contents plus waiting offers at the
    target, lowest index on ties), first_free (first target that accepts now, else out0).
    `choose` and `policy` need `n`."""

    def __init__(self, id, *, probs=None, choose=None, policy=None, n=None, **kw):
        if sum(x is not None for x in (probs, choose, policy)) != 1:
            raise ValueError(f"{id}: give exactly one of probs, choose, or policy")
        if policy is not None and policy not in POLICIES:
            raise ValueError(f"{id}: policy must be one of {POLICIES}")
        if probs is not None:
            probs = list(probs)
            if any(p < 0 for p in probs) or abs(sum(probs) - 1) > 1e-9:
                raise ValueError(f"{id}: probs must be >= 0 and sum to 1")
            n = len(probs)
        elif n is None or n < 1:
            raise ValueError(f"{id}: choose and policy need n (number of outputs)")
        super().__init__(id, **kw)
        self.probs, self.choose, self.policy = probs, choose, policy
        self.inp = self._in("inp")
        self.outs = [self._out(f"out{i}") for i in range(n)]

    def params(self):
        return {**super().params(), "probs": self.probs, "choose": self.choose, "policy": self.policy, "n": len(self.outs)}

    def _setup(self):
        super()._setup()
        self._rr = 0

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
        if self.policy == "round_robin":
            i, self._rr = self._rr, (self._rr + 1) % len(self.outs)
            return i
        if self.policy == "shortest_queue":
            sizes = [len(p.target.block.contents) + len(p.target.waiting) for p in self.outs]
            return sizes.index(min(sizes))
        if self.policy == "first_free":
            return next((i for i, p in enumerate(self.outs)
                         if not p.target.waiting and admits(p.target.block, entity)), 0)
        i = call(self.choose, 2, entity, self, rng=self.model.rng)
        if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(self.outs):
            raise SimError(f"{self.id}: choose returned {i!r}, expected 0..{len(self.outs) - 1}")
        return i
