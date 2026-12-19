"""Statecharts: states and transitions declared as data on an agent type (or Main), run by a small
interpreter on the model's clock. No SimPy process: a timeout or a rate is one `env.timeout` with
a callback, dropped by a token when its state is left.
Spec: docs/superpowers/specs/2026-12-19-statecharts-design.md
"""
import numbers

TRIGGERS = ("timeout", "rate", "condition", "message", "arrival")


class _State:
    def __init__(self, kind, name, parent=None, on_enter=None, on_exit=None, initial=None):
        self.kind, self.name, self.parent = kind, name, parent
        self.on_enter, self.on_exit, self.initial = on_enter, on_exit, initial

    def __repr__(self):
        return f"{self.kind}({self.name!r})"


def state(name, parent=None, on_enter=None, on_exit=None, initial=None):
    """A state. One with children is composite: `initial` names the child entered with it.
    `on_enter` and `on_exit` are callables of the owner."""
    return _State("state", name, parent, on_enter, on_exit, initial)


def final(name, parent=None, on_enter=None):
    """Entering it ends the statechart for its owner; no transition leaves it."""
    return _State("final", name, parent, on_enter)


def branch(name, parent=None):
    """A decision point that takes no time: its transitions carry a condition or `default=True`,
    tried in declaration order."""
    return _State("branch", name, parent)


class transition:
    """A transition from `source` to `target` with exactly one trigger: `timeout` (a time, or a
    callable of the owner worked out on entry), `rate`, `condition` (a callable of the owner),
    `message` (a value equal to the message, or a callable(owner, msg) that is true for it), or
    `arrival=True`. Out of a branch: `condition` or `default=True` only. `guard(owner)` is checked
    when the trigger fires; `action(owner)` runs between the exits and the entries."""

    def __init__(self, source, target, *, timeout=None, rate=None, condition=None, message=None, arrival=False,
                 guard=None, action=None, internal=False, default=False, name=None):
        self.source, self.target, self.guard, self.action = source, target, guard, action
        self.internal, self.default = bool(internal), bool(default)
        self.name = name or f"{source}->{target}"
        given = {k: v for k, v in (("timeout", timeout), ("rate", rate), ("condition", condition),
                                   ("message", message)) if v is not None}
        if arrival:
            given["arrival"] = True
        self._given = given
        self.trigger, self.value = next(iter(given.items()), (None, None))

    def __repr__(self):
        return f"transition {self.name}"


def _number(where, key, v):
    if callable(v):
        return
    if isinstance(v, bool) or not isinstance(v, numbers.Real) or not v >= 0:
        raise ValueError(f"{where}: {key} must be a number >= 0 or a callable, got {v!r}")


class statechart:
    """A statechart of an agent type (a class attribute) or of Main (`model.statechart`). Read
    during a run as `self.<name>`: `.state` is the leaf state's name, `.in_state(name)` is true
    for the leaf and its ancestors."""

    def __init__(self, initial, states, transitions=(), name=None):
        self.name, self.initial = name, initial
        self.states, self.transitions = list(states), list(transitions)
        self._check()

    def __set_name__(self, owner, name):
        self.name = self.name or name

    def __get__(self, obj, owner=None):
        if obj is None:
            return self
        charts = obj.__dict__.get("_charts")
        if charts is None:
            from vz.core.errors import SimError
            raise SimError(f"{obj!r}: statechart {self.name} needs an agent in a population")
        return charts[self.name]

    def _check(self):
        where = f"statechart {self.name}" if self.name else "statechart"

        def fail(msg):
            raise ValueError(f"{where}: {msg}")

        by = {}
        for s in self.states:
            if not isinstance(s, _State):
                fail(f"states must be made with state(), branch(), or final(), got {s!r}")
            if not isinstance(s.name, str) or not s.name:
                fail(f"a state name must be a non-empty string, got {s.name!r}")
            if s.name in by:
                fail(f"two states named {s.name!r}")
            by[s.name] = s
        children = {n: [] for n in by}
        for s in self.states:
            if s.parent is not None:
                if s.parent not in by:
                    fail(f"parent {s.parent!r} is not a state")
                if by[s.parent].kind != "state":
                    fail(f"parent of {s.name} must be a state, not a {by[s.parent].kind}")
                children[s.parent].append(s.name)
        anc = {}
        for n in by:
            path, x = [], n
            while x is not None:
                if x in path:
                    fail(f"parent loop through {x!r}")
                path.append(x)
                x = by[x].parent
            anc[n] = path[::-1]  # root .. n
        for s in self.states:
            if children[s.name]:
                if s.initial is None:
                    fail(f"composite state {s.name} needs an initial child")
                if s.initial not in children[s.name]:
                    fail(f"initial {s.initial!r} of {s.name} is not a child of {s.name}")
                if by[s.initial].kind == "branch":
                    fail(f"initial {s.initial!r} of {s.name} is a branch")
            elif s.initial is not None:
                fail(f"state {s.name} has no children, so no initial")
        if self.initial is None:
            fail("no initial state")
        if self.initial not in by:
            fail(f"initial {self.initial!r} is not a state")
        if by[self.initial].kind == "branch":
            fail(f"initial {self.initial!r} is a branch")
        out = {n: [] for n in by}
        for i, t in enumerate(self.transitions):
            if not isinstance(t, transition):
                fail(f"transitions must be made with transition(), got {t!r}")
            tw = f"transition {t.name}"
            for end in (t.source, t.target):
                if end not in by:
                    fail(f"{tw}: no state {end!r}")
            src = by[t.source]
            if src.kind == "final":
                fail(f"{tw}: no transition leaves final state {t.source}")
            if t.internal and t.source != t.target:
                fail(f"internal {tw}: source and target must be the same state")
            if src.kind == "branch":
                if set(t._given) - {"condition"}:
                    fail(f"{tw}: a transition out of branch {t.source} takes no trigger, only a condition or default")
                if t.internal or t.guard is not None:
                    fail(f"{tw}: a transition out of branch {t.source} has no guard and is not internal")
                if (t.trigger is None) == (not t.default):
                    fail(f"{tw}: out of branch {t.source} it needs a condition or default=True, one of them")
            else:
                if t.default:
                    fail(f"{tw}: default only goes out of a branch")
                if len(t._given) > 1:
                    fail(f"{tw}: two triggers ({' and '.join(t._given)}); give one")
                if not t._given:
                    fail(f"{tw}: needs a trigger: one of {', '.join(TRIGGERS)}")
            if t.trigger in ("timeout", "rate"):
                _number(tw, t.trigger, t.value)
            if t.trigger == "condition" and not callable(t.value):
                fail(f"{tw}: condition must be a callable of the owner, got {t.value!r}")
            out[t.source].append(i)
        for n, s in by.items():
            if s.kind == "branch":
                ts = [self.transitions[i] for i in out[n]]
                if not ts:
                    fail(f"branch {n} has no transition out")
                if any(t.default for t in ts[:-1]):
                    fail(f"branch {n}: default must be the last of its transitions")
        self.by, self.children, self.anc, self.out = by, children, anc, out
        self.depth = {n: len(p) for n, p in anc.items()}
        self.leaves = [s.name for s in self.states if not children[s.name] and s.kind != "branch"]
        self.first_leaf = self.leaf_of(self.initial)

    def leaf_of(self, name):
        """The leaf entered when `name` is entered: down its initial children."""
        while self.children[name]:
            name = self.by[name].initial
        return name
