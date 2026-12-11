"""Entities: arbitrary Python objects that flow through blocks."""


class traced:
    """Entity field whose changes are recorded as `attr` trace events.

        class Patient(Entity):
            acuity = traced(1)
    """

    def __init__(self, default=None):
        self.default = default

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, obj, owner=None):
        if obj is None:
            return self
        return obj.__dict__.get(self.name, self.default)

    def __set__(self, obj, value):
        obj.__dict__[self.name] = value
        model = obj.__dict__.get("_model")
        if model is not None:
            model.record("attr", obj, obj.block, data={self.name: value})


class Entity:
    clone_of = None  # the original entity, for a clone made by Split
    clones = ()  # live clones of this original, set by Split
    at = None  # where it is in the model's space: None, a place id, (path id, distance), or ("xy", x, y)

    def __init__(self, **attrs):
        self.id = None
        self.block = None
        self.created_at = None
        for k, v in attrs.items():
            setattr(self, k, v)

    def traced_values(self) -> dict:
        names = {n for c in type(self).__mro__ for n, v in vars(c).items() if isinstance(v, traced)}
        return {n: getattr(self, n) for n in sorted(names)}

    def __repr__(self):
        return f"{type(self).__name__}#{self.id}"


def end(entity):
    """End of life (destroyed or dropped). A clone that ends tells the Combine waiting on its original.
    An original that ends orphans its clones: those waiting in a Combine are destroyed now, the
    rest when they reach one."""
    entity._ended = True
    for c in list(entity.clones):
        waiting = getattr(c.block, "_waiting_clone", None)  # a Combine holding it as a clone
        if waiting is not None and not getattr(c, "_ended", False) and waiting(c):
            c.block._orphan(c)
    orig = entity.clone_of
    comb = getattr(orig, "_combine", None) if orig is not None else None
    if comb is not None:
        comb._check(orig)
