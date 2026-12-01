"""Seize, Release, Service."""
import simpy

from vz.core.block import Block
from vz.core.ports import lose, offer
from vz.dist import as_sampler
from vz.resources.dispatch import check_where, describe, normalize, release
from vz.resources.pool import ResourcePool


def _priority(p, entity):
    return p(entity) if callable(p) else p


class _Patient(Block):
    """`timeout` (number, Dist, or callable(entity, t)): patience while waiting for the first
    grant. On expiry the request is cancelled and the entity leaves through `timeout_out` with
    exit data {"reason": "timeout"}. A grant at the same t wins. After a preemption the
    patience does not restart."""

    def __init__(self, id, timeout, kw):
        super().__init__(id, **kw)
        self.timeout = timeout
        self._patience = None if timeout is None else as_sampler(timeout, id)
        self.inp = self._in("inp")
        self.out = self._out("out")
        if timeout is not None:
            self.timeout_out = self._out("timeout_out")

    def _setup(self):
        super()._setup()
        self._patient = {}  # entity -> its first request event, while that request waits

    def _request(self, entity, ev):
        """Start the patience timer for `entity`'s first request `ev`."""
        if self._patience is not None and not ev.triggered:
            self._patient[entity] = ev
            self.env.process(self._expire(entity, ev))
        return ev

    def _expire(self, entity, ev):
        yield self.env.timeout(self._patience(self.model, entity))
        yield self.env.timeout(0)  # let every grant due at this t happen first
        if self._patient.get(entity) is not ev or ev.triggered:
            return
        # ponytail: the requesting process stays suspended on `ev`, which never fires; it is garbage
        del self._patient[entity]
        self.model._dispatch.cancel(entity)
        self._timed_out(entity)
        yield offer(entity, self.timeout_out, exit_data={"reason": "timeout"})

    def _timed_out(self, entity):
        """`entity` gave up waiting; forget its process."""

    def _removing(self, entity):
        self._patient.pop(entity, None)
        self.model._dispatch.cancel(entity)


class Seize(_Patient):
    """Acquire units (see Plan 2 request spec), then send on while holding them.
    `priority`: number or callable(entity); higher first. `preempt`: may take units from
    lower-priority preemptible Service holders. `timeout`: see _Patient.
    `where(unit, entity) -> bool`: only matching units are granted (lowest index first) or
    preempted, in every pool of the request. A list gives one filter per alternative, so
    `alternatives=[agents, agents], where=[dedicated, backup]` prefers dedicated units."""

    def __init__(self, id, resources=None, *, alternatives=None, priority=0, preempt=False, timeout=None,
                 where=None, **kw):
        super().__init__(id, timeout, kw)
        self.options = normalize(resources, alternatives)
        self.where = check_where(where, self.options, id)
        self.priority = priority
        self.preempt = preempt

    def params(self):
        return {**super().params(), "options": describe(self.options), "priority": self.priority,
                "preempt": self.preempt, "timeout": self.timeout, "where": self.where}

    def _entered(self, entity, port):
        self.env.process(self._run(entity))

    def _run(self, entity):
        yield self._request(entity, self.model._dispatch.request(
            entity, self, self.options, _priority(self.priority, entity), self.preempt, where=self.where))
        self._patient.pop(entity, None)
        yield self.out.send(entity)

    # ponytail: on removal the waiting process is left suspended on an event that never fires; it is garbage


class Release(Block):
    """Release all held units, or only those of `resources` (a pool or list of pools)."""

    def __init__(self, id, resources=None, **kw):
        super().__init__(id, **kw)
        self.pools = None if resources is None else (list(resources) if isinstance(resources, (list, tuple)) else [resources])
        self.inp = self._in("inp")
        self.out = self._out("out")

    def params(self):
        return {**super().params(), "resources": None if self.pools is None else [p.id for p in self.pools]}

    def _entered(self, entity, port):
        units = [u for u in entity.held if self.pools is None or any(u.pool is p for p in self.pools)]
        release(entity, units, self)
        self.env.process(self._send(entity))

    def _send(self, entity):
        yield self.out.send(entity)


PREEMPTED = (None, "resume", "restart", "drop")
RELEASE = ("before_send", "after_send")


class Service(_Patient):
    """Seize, delay, release, send, in one block; waiting entities stay in its contents.
    Capacity is unlimited by default, so a finite Queue in front never fills and never blocks
    upstream; set `capacity=1` (one in service) to make such a buffer real.
    `preempt`: this block's requests may take units from lower-priority preemptible holders.
    `on_preempted`: None (not preemptible), "resume" (remaining time), "restart" (fresh sample),
    or "drop" (entity leaves as lost). `timeout`: see _Patient. `where`: see Seize.
    `release`: "before_send" (units are freed when the delay ends), "after_send" (units stay
    held, and not preemptible, until downstream accepts, so a blocked machine stays busy), or a
    list of pools whose units stay held that way while the others are freed when the delay ends
    (the machine waits with the blocked part, the operator walks away)."""

    def __init__(self, id, resources=None, delay=0.0, *, alternatives=None, priority=0, preempt=False,
                 on_preempted=None, timeout=None, release="before_send", where=None, **kw):
        if on_preempted not in PREEMPTED:
            raise ValueError(f"{id}: on_preempted must be one of {PREEMPTED}")
        if isinstance(release, (list, tuple)):
            if not release or not all(isinstance(p, ResourcePool) for p in release):
                raise ValueError(f"{id}: release must be one of {RELEASE} or a non-empty list of pools")
        elif release not in RELEASE:
            raise ValueError(f"{id}: release must be one of {RELEASE} or a non-empty list of pools")
        super().__init__(id, timeout, kw)
        self.options = normalize(resources, alternatives)
        self.delay = delay
        self._d = as_sampler(delay, id)
        self.priority = priority
        self.preempt = preempt
        self.on_preempted = on_preempted
        self.release = release
        self.where = check_where(where, self.options, id)

    def params(self):
        return {**super().params(), "options": describe(self.options), "delay": self.delay,
                "priority": self.priority, "preempt": self.preempt, "on_preempted": self.on_preempted,
                "timeout": self.timeout, "where": self.where,
                "release": [p.id for p in self.release] if isinstance(self.release, (list, tuple)) else self.release}

    def _setup(self):
        super()._setup()
        self._procs = {}
        self._held = {}

    def _entered(self, entity, port):
        self._procs[entity] = self.env.process(self._serve(entity))

    def _serve(self, e):
        remaining = None
        first = True
        while True:
            dur = start = None
            try:
                ev = self.model._dispatch.request(
                    e, self, self.options, _priority(self.priority, e), self.preempt, self.on_preempted is not None,
                    self.where)
                units = yield (self._request(e, ev) if first else ev)
                first = False
                self._patient.pop(e, None)
                self._held[e] = units
                dur = remaining if remaining is not None else self._d(self.model, e)
                start = self.now
                yield self.env.timeout(dur)
                break
            except simpy.Interrupt as i:
                if i.cause == "removed":
                    return
                if self.on_preempted == "drop":
                    del self._procs[e]
                    lose(e, self.out, self, None, {"reason": "preempted"})
                    return
                resume = self.on_preempted == "resume" and start is not None
                remaining = dur - (self.now - start) if resume else None
        del self._procs[e]
        units = self._held.pop(e)
        if self.release == "after_send":
            keep = units
        elif self.release == "before_send":
            keep = []
        else:
            keep = [u for u in units if any(u.pool is p for p in self.release)]
        release(e, [u for u in units if u not in keep], self)
        if keep:  # _handover frees them once downstream accepts
            self._held[e] = keep
            for u in keep:
                u.preemptible = False
        yield self.out.send(e)

    def _handover(self, entity):
        if entity in self._held:
            release(entity, self._held.pop(entity), self)

    def _timed_out(self, entity):
        del self._procs[entity]

    def _removing(self, entity):
        proc = self._procs.pop(entity, None)
        if proc is None:  # served or timed out, blocked on its send: remove() withdraws that
            return
        super()._removing(entity)
        if entity in self._held:
            release(entity, self._held.pop(entity), self)
        proc.interrupt("removed")

    def _preempted(self, entity):
        """Called by the dispatcher after it released this entity's units."""
        self._held.pop(entity, None)
        self._procs[entity].interrupt()
