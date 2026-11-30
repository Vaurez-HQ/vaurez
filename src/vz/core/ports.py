"""Ports and the offer/accept handshake. The ONLY place entities move between blocks."""
from collections import deque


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
