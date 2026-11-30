"""Block base class. Subclass it for new behavior; movement still goes through ports."""
import math

from vz.core.errors import SimError
from vz.core.ports import InPort, OutPort, drain

ON_FULL = ("block", "drop")


class Block:
    def __init__(self, id, *, capacity=math.inf, on_full="block", on_enter=None, on_exit=None):
        if not isinstance(id, str) or not id:
            raise ValueError("block id must be a non-empty string")
        if not capacity >= 1:  # also rejects NaN
            raise ValueError(f"{id}: capacity must be >= 1")
        if not callable(on_full) and on_full not in ON_FULL:
            raise ValueError(f"{id}: on_full must be one of {ON_FULL} or a callable")
        self.id = id
        self.capacity = capacity
        self.on_full = on_full
        self.on_enter = on_enter
        self.on_exit = on_exit
        self.model = None
        self.contents = []
        self.inputs = []
        self.outputs = []

    def _in(self, name):
        p = InPort(self, name)
        self.inputs.append(p)
        return p

    def _out(self, name):
        p = OutPort(self, name)
        self.outputs.append(p)
        return p

    @property
    def env(self):
        return self.model.env

    @property
    def now(self):
        return self.model.env.now

    # Policies. Override in a subclass for per-entity logic.
    def can_accept(self, entity) -> bool:
        return len(self.contents) < self.capacity

    def full_policy(self, entity) -> str:
        p = self.on_full(entity, self) if callable(self.on_full) else self.on_full
        if p not in ON_FULL:
            raise SimError(f"{self.id}: on_full returned {p!r}, expected one of {ON_FULL}")
        return p

    def params(self) -> dict:
        """Parameters written to the trace header. Subclasses extend."""
        return {"capacity": None if self.capacity == math.inf else self.capacity, "on_full": self.on_full}

    # Lifecycle.
    def _setup(self):
        """Reset runtime state before each replication."""
        self.contents = []
        for p in self.inputs:
            p.waiting.clear()

    def _start(self):
        """Start processes at t=0."""

    def _entered(self, entity, port):
        """An entity just entered through `port`."""

    def _remove(self, entity):
        self.contents.remove(entity)

    def _space_freed(self):
        drain(self)
