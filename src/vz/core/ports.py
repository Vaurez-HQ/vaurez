"""Ports and the offer/accept handshake. The ONLY place entities move between blocks."""
from collections import deque

from vz.core.errors import SimError


class InPort:
    def __init__(self, block, name):
        self.block = block
        self.name = name
        self.waiting = deque()  # (entity, src OutPort, event): offers blocked on this port


class OutPort:
    def __init__(self, block, name):
        self.block = block
        self.name = name
        self.target = None  # ponytail: one InPort per OutPort; fan-out goes through SelectOutput

    def send(self, entity):
        """Offer `entity` downstream. The returned event fires once it has left this block
        (value True if accepted, False if dropped)."""
        return offer(entity, self)


def offer(entity, src):
    sblock, dst = src.block, src.target
    dblock, model = dst.block, sblock.model
    ev = model.env.event()
    if not dst.waiting and dblock.can_accept(entity):
        transfer(entity, src, dst)
        return ev.succeed(True)
    if dblock.full_policy(entity) == "drop":
        lose(entity, src, dblock, dst, {"from": sblock.id})
        return ev.succeed(False)
    model.record("block", entity, sblock, src, data={"to": dblock.id})
    dst.waiting.append((entity, src, ev))
    return ev


def lose(entity, src, at_block, at_port, data):
    """Entity leaves `src.block` and the system as lost: exit then drop (recorded at `at_block`)."""
    sblock, model = src.block, src.block.model
    if entity.held:
        raise SimError(f"{at_block.id}: dropped {entity!r} while it holds {entity.held}")
    model.record("exit", entity, sblock, src)
    sblock._remove(entity)
    entity.block = None
    model.record("drop", entity, at_block, at_port, data=data)
    if sblock.on_exit:
        sblock.on_exit(entity, sblock)
    sblock._space_freed()


def transfer(entity, src, dst):
    """Move entity across a connection. Records exit then enter back to back; hooks run after."""
    sblock, dblock, model = src.block, dst.block, src.block.model
    model.record("exit", entity, sblock, src)
    sblock._remove(entity)
    dblock.contents.append(entity)
    entity.block = dblock
    model.record("enter", entity, dblock, dst)
    if sblock.on_exit:
        sblock.on_exit(entity, sblock)
    if dblock.on_enter:
        dblock.on_enter(entity, dblock)
    dblock._entered(entity, dst)
    sblock._space_freed()


def drain(block):
    """`block` may have room: accept blocked offers, oldest first, port by port."""
    for inp in block.inputs:
        while inp.waiting:
            entity, src, ev = inp.waiting[0]
            if not block.can_accept(entity):
                break
            inp.waiting.popleft()
            block.model.record("unblock", entity, src.block, src, data={"to": block.id})
            transfer(entity, src, inp)
            ev.succeed(True)


def withdraw(entity, src):
    """Cancel a blocked offer. Returns False if it was already accepted."""
    waiting = src.target.waiting
    for i, (e, s, _) in enumerate(waiting):
        if e is entity and s is src:
            del waiting[i]
            src.block.model.record("unblock", entity, src.block, src,
                                   data={"to": src.target.block.id, "withdrawn": True})
            return True
    return False
