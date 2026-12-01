"""Custom: a raw SimPy process per entity, with movement and resources still going through ports
and the dispatcher, so everything stays traced and invariant-checked."""
import simpy

from vz.core.block import Block
from vz.core.errors import SimError
from vz.resources.dispatch import check_where, normalize, release


class Custom(Block):
    """For each entering entity, `process(block, entity, port)` runs as a SimPy generator:
    `yield block.env.timeout(..)`, `yield block.send(e, i)`, `yield block.request(e, pools)`,
    `block.release(e)`, `block.create(factory, i)`, `block.model.emit(..)`, `block.remove(..)`. `start(block)` is an optional
    generator started once per replication. Ports: `inp` or `in0..`, `out` or `out0..`."""

    def __init__(self, id, process, *, inputs=1, outputs=1, start=None, **kw):
        if inputs < 0 or outputs < 0:
            raise ValueError(f"{id}: inputs and outputs must be >= 0")
        super().__init__(id, **kw)
        self.process, self.start = process, start
        for single, prefix, n, make in (("inp", "in", inputs, self._in), ("out", "out", outputs, self._out)):
            for name in [single] if n == 1 else [f"{prefix}{i}" for i in range(n)]:
                setattr(self, name, make(name))

    def params(self):
        return {**super().params(), "process": self.process, "start": self.start,
                "inputs": len(self.inputs), "outputs": len(self.outputs)}

    def _setup(self):
        super()._setup()
        self._procs = {}

    def _start(self):
        if self.start is not None:
            self.env.process(self.start(self))

    def _entered(self, entity, port):
        self._procs[entity] = self.env.process(self._run(entity, port))

    def _run(self, entity, port):
        me = self.env.active_process
        gen = self.process(self, entity, port)
        if not hasattr(gen, "__next__"):
            raise SimError(f"{self.id}: process returned {gen!r}; it must be a generator function (use yield)")
        try:
            yield from self._drive(gen)
        except simpy.Interrupt as i:
            if i.cause != "removed":
                raise
        finally:
            if self._procs.get(entity) is me:
                del self._procs[entity]

    def _drive(self, gen):
        """`yield from gen`, refusing a yielded value that is not a SimPy event (SimPy would fail the
        process with no block named)."""
        send = getattr(gen, "send", None) or (lambda v: next(gen))
        throw = getattr(gen, "throw", None)
        value = None
        while True:
            try:
                ev = send(value)
            except StopIteration:
                return
            if not isinstance(ev, simpy.events.Event):
                raise SimError(f"{self.id}: the process yielded {ev!r}, not an event; yield "
                               f"block.env.timeout(..), block.send(..), or block.request(..)")
            try:
                value, send = (yield ev), getattr(gen, "send", None) or (lambda v: next(gen))
            except BaseException as x:  # Interrupt, or the event failed: hand it to the user's process
                if throw is None:
                    raise
                value, send = x, throw

    def _removing(self, entity):
        self.model._dispatch.cancel(entity)
        proc = self._procs.pop(entity, None)
        if proc is not None and proc is not self.env.active_process and proc.is_alive:
            proc.interrupt("removed")

    # Process API.
    def send(self, entity, i=0):
        return self.outputs[i].send(entity)

    def create(self, factory, i=0):
        """Create a root entity here from `factory([rng])` (recorded like a Source arrival) and
        send it through output `i`. Returns the send event."""
        e = self.model.new_entity(factory, self)
        self.contents.append(e)
        self.model.record("create", e, self, data={"type": type(e).__name__, "attrs": e.traced_values()})
        return self.send(e, i)

    def request(self, entity, resources=None, alternatives=None, priority=0, preempt=False, where=None):
        """Event whose value is the list of granted units. `where(unit, entity)`: see Seize."""
        options = normalize(resources, alternatives)
        for opt in options:
            for pool in opt:
                if self.model.pools.get(pool.id) is not pool:
                    raise SimError(f"{self.id}: pool {pool.id!r} was not added to this model")
                if opt[pool] > pool.size:
                    raise SimError(f"{self.id}: asks for {opt[pool]} units of {pool.id!r}, which never has more than {pool.size}")
        return self.model._dispatch.request(entity, self, options, priority, preempt,
                                            where=check_where(where, options, self.id))

    def release(self, entity, units=None):
        """Release `units`, or every unit the entity holds."""
        release(entity, list(entity.held) if units is None else units, self)
