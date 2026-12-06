"""Resource pools and their units."""
from vz.core.block import place_id
from vz.core.callables import call
from vz.dist import as_sampler


class Unit:
    """One unit of a pool. Set any extra attributes you like (skills, cost, ...)."""

    def __init__(self, pool, index):
        self.pool = pool
        self.index = index
        self.holder = None
        self.holder_block = None
        self.hold_priority = 0
        self.preemptible = False
        self.seized_at = None
        self.on_shift = True
        self.failed = False
        self.fail_pending = None  # event: unit fails as soon as it is released
        self.wake = None  # event: the busy failure clock waits for a grant or a release

    @property
    def available(self) -> bool:
        return self.holder is None and self.on_shift and not self.failed

    def __repr__(self):
        return f"{self.pool.id}[{self.index}]"


CLOCKS = ("calendar", "busy")


class ResourcePool:
    """`capacity` units, or a step `schedule=[(t, k), ...]` (first t = 0) repeating every `period`.
    `failures=(time_to_failure, time_to_repair)`: number, Dist, or callable(unit, t), per unit.
    `clock`: "calendar" (time to failure runs all the time) or "busy" (only while the unit is held).
    A unit whose failure falls due while it is held fails when it is released.
    `unit_attrs`: callable(index) -> dict of attributes set on each unit."""

    def __init__(self, id, capacity=1, *, schedule=None, period=None, failures=None, clock="calendar",
                 unit_attrs=None, place=None):
        if not isinstance(id, str) or not id:
            raise ValueError("pool id must be a non-empty string")
        self.place = place_id(id, place)  # where its units are drawn; nothing in the run reads it
        if clock not in CLOCKS:
            raise ValueError(f"{id}: clock must be one of {CLOCKS}")
        if clock != "calendar" and not failures:
            raise ValueError(f"{id}: a busy clock needs failures")
        if schedule is not None:
            schedule = [(float(t), int(k)) for t, k in schedule]
            ts = [t for t, _ in schedule]
            if not schedule or ts[0] != 0 or ts != sorted(ts) or any(k < 0 for _, k in schedule):
                raise ValueError(f"{id}: schedule must start at t=0, be sorted, and have k >= 0")
            if period is not None and period <= ts[-1]:
                raise ValueError(f"{id}: period must be longer than the last schedule time")
            capacity = schedule[0][1]
            size = max(k for _, k in schedule)
        else:
            if not isinstance(capacity, int) or capacity < 1:
                raise ValueError(f"{id}: capacity must be an int >= 1")
            size = capacity
        if size < 1:
            raise ValueError(f"{id}: pool needs at least one unit")
        self.id = id
        self.capacity = capacity
        self.size = size
        self.schedule = schedule
        self.period = period
        self.failures = failures
        self.clock = clock
        self._ttf, self._ttr = (as_sampler(failures[0], id), as_sampler(failures[1], id)) if failures else (None, None)
        self.unit_attrs = unit_attrs
        self.model = None
        self.units = []

    def params(self) -> dict:
        return {"capacity": self.capacity, "size": self.size, "schedule": self.schedule,
                "period": self.period, "failures": self.failures, "clock": self.clock,
                **({} if self.place is None else {"place": self.place})}

    @property
    def env(self):
        return self.model.env

    def _setup(self):
        self._waits = [b for b in self.model.blocks.values()
                       if any(p is self for p in getattr(b, "signal_on", None) or ())]
        self.units = [Unit(self, i) for i in range(self.size)]
        self._attrs = []
        for u in self.units:
            u.on_shift = u.index < self.capacity
            attrs = call(self.unit_attrs, 1, u.index, rng=self.model.rng) if self.unit_attrs else {}
            self._attrs.append(attrs)
            for k, v in attrs.items():
                setattr(u, k, v)

    def _start(self):
        # the first capacity row also carries the unit attributes, so stats can group units by them
        data = {"capacity": self.capacity, **({"units": self._attrs} if self.unit_attrs else {})}
        self.model.record("capacity", resource=self.id, data=data)
        if self.schedule:
            self.env.process(self._shifts())
        if self.failures:
            for u in self.units:
                self.env.process(self._breakdowns(u))

    def _set_capacity(self, k):
        for u in self.units:
            u.on_shift = u.index < k  # busy units going off shift finish their task first
        self.model.record("capacity", resource=self.id, data={"capacity": k})
        self.model._dispatch.run()
        self._changed()

    def _shifts(self):
        base = 0.0
        while True:
            for t, k in self.schedule:
                if base + t > 0:
                    yield self.env.timeout(base + t - self.env.now)
                    self._set_capacity(k)
            if self.period is None:
                return
            base += self.period

    def _fail(self, u):
        u.failed = True
        self.model.record("fail", resource=self.id, unit=u.index)

    def _changed(self):
        """Units may have become available: re-check the Waits that listen to this pool."""
        for w in self._waits:
            w._signal()

    def _held_changed(self, u):
        """`u` was granted or released: wake its busy failure clock."""
        if u.wake is not None:
            ev, u.wake = u.wake, None
            ev.succeed()

    def _busy_time(self, u, left):
        """Wait until `u` has been held for `left` time units in total."""
        while True:
            u.wake = self.env.event()
            if u.holder is None:
                yield u.wake
                continue
            start = self.env.now
            yield self.env.timeout(left) | u.wake
            if u.wake is not None:  # still held: the time is up
                u.wake = None
                return
            left -= self.env.now - start

    def _breakdowns(self, u):
        while True:
            ttf = self._ttf(self.model, u)
            if self.clock == "busy":
                yield from self._busy_time(u, ttf)
            else:
                yield self.env.timeout(ttf)
            if u.holder is None:
                self._fail(u)
            else:
                u.fail_pending = self.env.event()
                yield u.fail_pending  # release() fails the unit before anyone can grab it
            yield self.env.timeout(self._ttr(self.model, u))
            u.failed = False
            self.model.record("repair", resource=self.id, unit=u.index)
            self.model._dispatch.run()
            self._changed()
