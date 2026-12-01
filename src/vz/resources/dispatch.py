"""Resource requests, grants, releases, preemption. The ONLY place seize/release/preempt are recorded."""
import numbers

from vz.core.callables import call
from vz.core.errors import SimError
from vz.resources.pool import ResourcePool


def normalize(resources=None, alternatives=None) -> list:
    """pool | [pools] | {pool: qty}, or alternatives=[spec, ...] -> list of {pool: qty} options."""
    if (resources is None) == (alternatives is None):
        raise ValueError("give exactly one of resources or alternatives")
    specs = [resources] if alternatives is None else list(alternatives)
    if not specs:
        raise ValueError("alternatives must not be empty")
    return [_option(s) for s in specs]


def _option(spec) -> dict:
    if isinstance(spec, ResourcePool):
        return {spec: 1}
    if isinstance(spec, dict):
        items = list(spec.items())
    elif isinstance(spec, (list, tuple)):
        items = [(p, 1) for p in spec]
    else:
        raise TypeError(f"expected a ResourcePool, list of pools, or {{pool: qty}}, got {spec!r}")
    out = {}
    for p, q in items:
        if not isinstance(p, ResourcePool):
            raise TypeError(f"expected a ResourcePool, got {p!r}")
        if not isinstance(q, int) or q < 1:
            raise ValueError(f"quantity for {p.id} must be an int >= 1")
        out[p] = out.get(p, 0) + q
    if not out:
        raise ValueError("a resource request needs at least one pool")
    return out


def check_where(where, options, id):
    """`where`: None, one callable(unit, entity) for every option, or a list of one callable (or
    None) per option, in the order of `alternatives` (to prefer some units over others)."""
    if isinstance(where, (list, tuple)):
        if len(where) != len(options) or not all(w is None or callable(w) for w in where):
            raise ValueError(f"{id}: where must be a callable or a list of one callable per alternative")
        return list(where)
    if where is not None and not callable(where):
        raise ValueError(f"{id}: where must be a callable or a list of one callable per alternative")
    return where


def describe(options) -> list:
    return [{p.id: q for p, q in opt.items()} for opt in options]


class Request:
    def __init__(self, entity, block, options, priority, preempt, preemptible, seq, ev, where):
        self.entity, self.block, self.options = entity, block, options
        self.priority, self.preempt, self.preemptible = priority, preempt, preemptible
        self.seq, self.ev, self.where = seq, ev, where

    def fits(self, unit, k, rng) -> bool:
        """`unit` may serve option `k`."""
        w = self.where[k] if isinstance(self.where, list) else self.where
        return w is None or bool(call(w, 2, unit, self.entity, rng=rng))


class Dispatcher:
    """All pending requests of one replication. Grants the best satisfiable request on every change."""

    def __init__(self, model):
        self.model = model
        self.pending = []
        self._seq = 0
        self._running = False
        self._dirty = False

    def request(self, entity, block, options, priority=0, preempt=False, preemptible=False, where=None):
        """Returns an event whose value is the list of granted units. `where(unit, entity)`: only
        matching units are granted (lowest index first) or preempted; a list gives one filter per
        option (see check_where)."""
        if isinstance(priority, bool) or not isinstance(priority, numbers.Real) or priority != priority:
            raise SimError(f"{block.id}: priority must be a number, got {priority!r}")
        self._seq += 1
        ev = self.model.env.event()
        self.pending.append(Request(entity, block, options, priority, preempt, preemptible, self._seq, ev, where))
        self.run()
        return ev

    def cancel(self, entity):
        """Drop `entity`'s pending requests; their events never fire."""
        self.pending = [r for r in self.pending if r.entity is not entity]

    def run(self):
        # ponytail: full scan of pending requests on every change; index by pool if models get huge
        if self._running:
            self._dirty = True
            return
        self._running = True
        try:
            while True:
                self._dirty = False
                granted = False
                for req in sorted(self.pending, key=lambda r: (-r.priority, r.seq)):
                    units = self._find(req) or (self._preempt(req) if req.preempt else None)
                    if units:
                        self.pending.remove(req)
                        self._grant(req, units)
                        granted = True
                        break
                if not granted and not self._dirty:
                    return
        finally:
            self._running = False

    def _find(self, req):
        for k, opt in enumerate(req.options):
            picked = []
            for pool, qty in opt.items():
                idle = [u for u in pool.units if u.available and req.fits(u, k, self.model.rng)]
                if len(idle) < qty:
                    break
                picked += idle[:qty]
            else:
                return picked
        return None

    def _preempt(self, req):
        rng = self.model.rng
        for k, opt in enumerate(req.options):
            victims = {}  # ordered set of entities
            for pool, qty in opt.items():
                need = qty - sum(u.available and req.fits(u, k, rng) for u in pool.units)
                if need <= 0:
                    continue
                cands = sorted((u for u in pool.units if u.holder is not None and u.preemptible
                                and u.on_shift and not u.failed and u.hold_priority < req.priority
                                and req.fits(u, k, rng)),
                               key=lambda u: (u.hold_priority, -u.seized_at, -u.index))
                if len(cands) < need:
                    break
                for u in cands[:need]:
                    victims[u.holder] = None
            else:
                if victims:  # pragma: no branch (_find failed, so some pool of every option needs units)
                    for v in victims:
                        self._evict(v, req.entity)
                    return self._find(req)
        return None

    def _evict(self, victim, by):
        units = [u for u in victim.held if u.preemptible]
        blk = units[0].holder_block
        for u in units:
            self.model.record("preempt", victim, blk, resource=u.pool.id, unit=u.index, data={"by": by.id})
        release(victim, units, blk)
        blk._preempted(victim)

    def _grant(self, req, units):
        now = self.model.env.now
        for u in units:
            u.holder, u.holder_block = req.entity, req.block
            u.hold_priority, u.preemptible, u.seized_at = req.priority, req.preemptible, now
            self.model.record("seize", req.entity, req.block, resource=u.pool.id, unit=u.index)
            u.pool._held_changed(u)
        req.entity.held.extend(units)
        req.ev.succeed(units)


def release(entity, units, block):
    model = block.model
    for u in list(units):
        if u.holder is not entity:
            raise SimError(f"{block.id}: {entity!r} released {u!r}, which it does not hold")
        model.record("release", entity, block, resource=u.pool.id, unit=u.index)
        u.holder = u.holder_block = None
        u.preemptible = False
        entity.held.remove(u)
        u.pool._held_changed(u)
        if u.fail_pending is not None:
            ev, u.fail_pending = u.fail_pending, None
            u.pool._fail(u)
            ev.succeed()
    model._dispatch.run()
    if not model._dispatch._running:  # a preemption hands the units straight to the preemptor
        for pool in dict.fromkeys(u.pool for u in units):
            pool._changed()
