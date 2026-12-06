"""Block base class. Subclass it for new behavior; movement still goes through ports."""
import math

from vz.core.callables import call
from vz.core.errors import SimError
from vz.core.ports import InPort, OutPort, drain, lose, offer, withdraw

ON_FULL = ("block", "drop")


def place_id(id, place):
    """A block's or pool's `place` as a place id: None, a place of the model's space, or its id."""
    place = getattr(place, "id", place)
    if place is not None and (not isinstance(place, str) or not place):
        raise ValueError(f"{id}: place must be a place of the model's space or its id, got {place!r}")
    return place


def _policy_ok(p) -> bool:
    return isinstance(p, InPort) or (isinstance(p, str) and p in ON_FULL)


class Block:
    def __init__(self, id, *, capacity=math.inf, on_full="block", accept=None,
                 on_enter=None, on_exit=None, on_blocked=None, place=None):
        if not isinstance(id, str) or not id:
            raise ValueError("block id must be a non-empty string")
        if isinstance(capacity, bool) or not capacity >= 1:  # also rejects NaN
            raise ValueError(f"{id}: capacity must be >= 1")
        if not _policy_ok(on_full) and not callable(on_full):
            raise ValueError(f"{id}: on_full must be one of {ON_FULL}, an InPort, or a callable")
        self.id = id
        self.place = place_id(id, place)
        self.capacity = capacity
        self.on_full = on_full
        self.accept = accept
        self.on_enter = on_enter
        self.on_exit = on_exit
        self.on_blocked = on_blocked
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

    def full_policy(self, entity):
        """"block", "drop", or an InPort to reroute to."""
        p = call(self.on_full, 2, entity, self, rng=self.model.rng) if callable(self.on_full) else self.on_full
        if not _policy_ok(p):
            raise SimError(f"{self.id}: on_full returned {p!r}, expected one of {ON_FULL} or an InPort")
        return p

    def params(self) -> dict:
        """Parameters written to the trace header. Subclasses extend."""
        return {"capacity": None if self.capacity == math.inf else self.capacity,
                "on_full": repr(self.on_full) if isinstance(self.on_full, InPort) else self.on_full,
                "accept": self.accept,
                **({} if self.place is None else {"place": self.place})}  # absent when unset: old headers stay as they were

    # Lifecycle.
    def _setup(self):
        """Reset runtime state before each replication."""
        self.contents = []
        for p in self.inputs:
            p.waiting.clear()

    def _elaborated(self):
        """The model is wired and about to run: check what needs the whole model (raise SimError)."""

    def _start(self):
        """Start processes at t=0."""

    def _entered(self, entity, port):
        """An entity just entered through `port`."""

    def _signal(self):
        """model.signal() was called: re-check conditions."""

    def remove(self, entity, to=None):
        """Pull `entity` out of this block now. `to=None`: it is lost (exit, drop). `to=InPort`:
        it moves there (exit, enter); a refusal runs the target's on_full, where "block" is an error."""
        if entity.block is not self or not any(x is entity for x in self.contents):
            raise SimError(f"{self.id}: cannot remove {entity!r}, it is not in this block")
        withdraw(entity, resolve=True)
        self._removing(entity)
        if to is None:
            lose(entity, None, self, None, {"reason": "removed"}, sblock=self)
        else:
            offer(entity, None, to, sblock=self)

    def _removing(self, entity):
        """`entity` is about to be removed: cancel this block's work on it (timers, requests)."""

    def _handover(self, entity):
        """`entity` is about to leave (accepted downstream, dropped, or removed); nothing recorded yet."""

    def _remove(self, entity):
        self.contents.remove(entity)

    def _space_freed(self):
        drain(self)
