"""Ports and the offer/accept handshake. The ONLY place entities move between blocks."""
from collections import deque

from vz.core.callables import call
from vz.core.entity import end
from vz.core.errors import SimError


class InPort:
    def __init__(self, block, name):
        self.block = block
        self.name = name
        self.waiting = deque()  # (entity, src OutPort, event, transfer kwargs): offers blocked on this port

    def __repr__(self):
        return f"{self.block.id}.{self.name}"


class OutPort:
    def __init__(self, block, name):
        self.block = block
        self.name = name
        self.target = None  # ponytail: one InPort per OutPort; fan-out goes through SelectOutput

    def __repr__(self):
        return f"{self.block.id}.{self.name}"

    def send(self, entity):
        """Offer `entity` downstream. The returned event fires once it has left this block
        (value True if accepted, False if dropped or removed while blocked)."""
        return offer(entity, self)


def admits(block, entity) -> bool:
    return block.can_accept(entity) and (block.accept is None or bool(call(block.accept, 2, entity, block, rng=block.model.rng)))


def offer(entity, src, dst=None, _seen=None, enter_data=None, sblock=None, exit_data=None):
    """Offer `entity` from `src` to `dst` (default: src.target). A refusal runs the receiving
    block's on_full: block (wait in dst.waiting), drop, or reroute to another InPort.
    `src=None` with `sblock` is a removal: it has nothing to wait in, so "block" is an error."""
    sblock = sblock or src.block
    if entity.block is not sblock:
        raise SimError(f"{sblock.id}: cannot send {entity!r}: it is in "
                       f"{'no block' if entity.block is None else entity.block.id}, not here")
    if getattr(entity, "_waiting_at", None) is not None:
        raise SimError(f"{sblock.id}: cannot send {entity!r}: it is already offered to {entity._waiting_at!r}")
    dst = dst or src.target
    dblock, model = dst.block, sblock.model
    if not dst.waiting and admits(dblock, entity):
        transfer(entity, src, dst, enter_data=enter_data, exit_data=exit_data, sblock=sblock)
        return model.env.event().succeed(True)
    p = dblock.full_policy(entity)
    if isinstance(p, InPort):
        seen = (_seen or set()) | {dst}
        if p in seen:
            raise SimError(f"{dblock.id}: reroute cycle via {p!r}")
        return offer(entity, src, p, seen, {"rerouted_from": dblock.id}, sblock, exit_data)
    if p == "drop":
        lose(entity, src, dblock, dst, {"from": sblock.id}, sblock=sblock, exit_data=exit_data)
        return model.env.event().succeed(False)
    if src is None:
        raise SimError(f"{sblock.id}: cannot move {entity!r} to {dst!r}: it refuses and on_full is 'block'")
    ev = model.env.event()
    model.record("block", entity, sblock, src, data={"to": dblock.id})
    dst.waiting.append((entity, src, ev, {"enter_data": enter_data, "exit_data": exit_data}))
    entity._waiting_at = dst
    if sblock.on_blocked:
        sblock.on_blocked(entity, sblock, dblock)
    return ev


def lose(entity, src, at_block, at_port, data, sblock=None, exit_data=None):
    """Entity leaves `src.block` (or `sblock` when src is None) and the system as lost:
    exit then drop (recorded at `at_block`)."""
    sblock = sblock or src.block
    model = sblock.model
    sblock._handover(entity)
    if entity.held:
        raise SimError(f"{at_block.id}: dropped {entity!r} while it holds {entity.held}")
    if getattr(entity, "members", None):
        # ponytail: a dropped batch would orphan its members; drop them with it if a model needs that
        raise SimError(f"{at_block.id}: dropped batch {entity!r} with members inside; unbatch first")
    model.record("exit", entity, sblock, src, data=exit_data)
    sblock._remove(entity)
    entity.block = None
    model.record("drop", entity, at_block, at_port, data=data)
    end(entity)
    if sblock.on_exit:
        sblock.on_exit(entity, sblock)
    sblock._space_freed()


def transfer(entity, src, dst, enter_data=None, exit_data=None, sblock=None):
    """Move entity across a connection. Records exit then enter back to back; hooks run after."""
    sblock = sblock or src.block
    dblock, model = dst.block, sblock.model
    sblock._handover(entity)
    model.record("exit", entity, sblock, src, data=exit_data)
    sblock._remove(entity)
    dblock.contents.append(entity)
    entity.block = dblock
    if dblock.place is not None:
        entity.at = dblock.place  # in a placed block, it is at that place (a jump, if it was elsewhere)
    model.record("enter", entity, dblock, dst, data=enter_data)
    if sblock.on_exit:
        sblock.on_exit(entity, sblock)
    # a hook may have removed it already (remove() is allowed from any hook)
    if dblock.on_enter and entity.block is dblock:
        dblock.on_enter(entity, dblock)
    if entity.block is dblock:
        dblock._entered(entity, dst)
    sblock._space_freed()


def drain(block):
    """`block` may have room: accept blocked offers, oldest first, port by port."""
    for inp in block.inputs:
        while inp.waiting:
            entity, src, ev, kw = inp.waiting[0]
            if not admits(block, entity):
                break
            inp.waiting.popleft()
            entity._waiting_at = None
            block.model.record("unblock", entity, src.block, src, data={"to": block.id})
            transfer(entity, src, inp, **kw)
            ev.succeed(True)


def withdraw(entity, src=None, resolve=False):
    """Cancel `entity`'s blocked offer (from `src`, or from any port if None). Returns False if
    there is none (already accepted). With `resolve`, the offer's event succeeds with False."""
    dst = getattr(entity, "_waiting_at", None)
    if dst is None:
        return False
    for i, (e, s, ev, _) in enumerate(dst.waiting):
        if e is entity and (src is None or s is src):
            src = s
            del dst.waiting[i]
            entity._waiting_at = None
            src.block.model.record("unblock", entity, src.block, src,
                                   data={"to": dst.block.id, "withdrawn": True})
            if resolve:
                ev.succeed(False)
            return True
    return False  # pragma: no cover (callers pass only the src their blocked offer came from)
