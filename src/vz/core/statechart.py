"""Statecharts: states and transitions declared as data on an agent type (or Main), run by a small
interpreter on the model's clock. No SimPy process: a timeout or a rate is one `env.timeout` with
a callback, dropped when its state is left.
Spec: docs/superpowers/specs/2026-12-19-statecharts-design.md
"""
import math
import numbers

import vz.core.agent as ag
from vz.core.callables import call
from vz.core.errors import SimError

TRIGGERS = ("timeout", "rate", "condition", "message", "arrival")


class _State:
    def __init__(self, kind, name, parent=None, on_enter=None, on_exit=None, initial=None, fill=None):
        self.kind, self.name, self.parent = kind, name, parent
        self.on_enter, self.on_exit, self.initial, self.fill = on_enter, on_exit, initial, fill

    def __repr__(self):
        return f"{self.kind}({self.name!r})"


def state(name, parent=None, on_enter=None, on_exit=None, initial=None, fill=None):
    """A state. One with children is composite: `initial` names the child entered with it.
    `on_enter` and `on_exit` are callables of the owner. `fill`: the colour its agents are drawn
    in by the replay (a leaf with none takes its nearest ancestor's); it changes no row."""
    return _State("state", name, parent, on_enter, on_exit, initial, fill)


def final(name, parent=None, on_enter=None, fill=None):
    """Entering it ends the statechart for its owner; no transition leaves it."""
    return _State("final", name, parent, on_enter, fill=fill)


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
        # a chart is recorded and looked up by its name, so it must be the attribute's
        if self.name is not None and self.name != name:
            raise TypeError(f"{owner.__name__}: statechart {self.name!r} is assigned to {name!r}; "
                            f"a statechart's name is its attribute's")
        self.name = name

    def __get__(self, obj, owner=None):
        if obj is None:
            return self
        charts = obj.__dict__.get("_charts")
        if charts is None:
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
            if s.fill is not None and not isinstance(s.fill, str):
                fail(f"state {s.name}: fill must be a colour string, got {s.fill!r}")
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
        self.timers = {n: [i for i in out[n] if self.transitions[i].trigger in ("timeout", "rate")] for n in by}
        self.by_kind = {n: {k: [i for i in out[n] if self.transitions[i].trigger == k]
                            for k in ("condition", "message", "arrival")} for n in by}
        self.leaves = [s.name for s in self.states if not children[s.name] and s.kind != "branch"]
        self.first_leaf = self.leaf_of(self.initial)
        # each leaf's fill, or its nearest ancestor's: what the replay draws its agents in
        fills = {n: next((by[a].fill for a in reversed(anc[n]) if by[a].fill is not None), None) for n in self.leaves}
        self.fills = {n: f for n, f in fills.items() if f is not None}

    def leaf_of(self, name):
        """The leaf entered when `name` is entered: down its initial children."""
        while self.children[name]:
            name = self.by[name].initial
        return name


class Chart:
    """One owner's statechart during a run. `state` is the leaf's name; `in_state(name)`.
    Timers (timeouts and rates) are pending by transition index with their due time."""

    def __init__(self, decl, owner, index):
        self.decl, self.owner = decl, owner
        self.model = ag._model(owner)
        self.key = (-1 if isinstance(owner, ag.Main) else owner.id, index)  # condition order: creation
        self._path, self._pending, self.done = [], {}, False
        self._via = set()  # branches passed through in the firing under way, to catch a loop of them

    def __repr__(self):
        return f"statechart {self.decl.name} of {self.owner!r} in {self.state}"

    @property
    def state(self):
        return self._path[-1] if self._path else None

    def in_state(self, name) -> bool:
        return name in self._path

    # what the engine calls
    def _start(self):
        # an agent's first state is in its create row; main has none, so it gets its own row
        self._enter(self.decl.anc[self.decl.first_leaf], record=isinstance(self.owner, ag.Main))

    def _stop(self):
        self._pending.clear()
        self.model._conds.discard(self)
        self.done = True

    def _stopped(self) -> bool:
        return self.done or self.owner.__dict__.get("_removing", False)

    def _where(self, what):
        return f"statechart {self.decl.name}, {what}"

    def _run(self, what, fn, *args):
        return ag._act(self.owner, self._where(what), lambda: call(fn, len(args) + 1, self.owner, *args,
                                                                    rng=self.model.rng))

    def _record(self, leaf):
        m = self.model
        if isinstance(self.owner, ag.Main):
            m.record("custom", data={"statechart": self.decl.name, "state": leaf})
        else:
            m.record("attr", self.owner, None, data={self.decl.name: leaf})

    def _enter(self, names, record=True):
        """Enter `names` top-down; each is a child of the path's last state."""
        d = self.decl
        for n in names:
            self._path.append(n)
            s = d.by[n]
            if s.kind == "branch":
                return self._branch(n)
            if not d.children[n] and record:
                self._record(n)
            if s.on_enter is not None:
                self._run(f"state {n} on_enter", s.on_enter)
                if self._stopped():
                    return
            if s.kind == "final":
                return self._stop()
            for i in d.timers[n]:
                self._schedule(i)
        self._sync()

    def _exit(self, n):
        d = self.decl
        for i in d.timers[n]:
            self._pending.pop(i, None)
        s = d.by[n]
        if s.on_exit is not None:
            self._run(f"state {n} on_exit", s.on_exit)
        self._path.pop()

    def _go(self, t):
        """Fire external transition `t`: exits up to the common ancestor, the action, entries down."""
        d = self.decl
        full = d.anc[t.target if d.by[t.target].kind == "branch" else d.leaf_of(t.target)]
        k, lim = 0, min(len(self._path), len(d.anc[t.target]) - 1, len(d.anc[t.source]) - 1)
        while k < lim and self._path[k] == full[k]:
            k += 1
        for n in reversed(self._path[k:]):
            self._exit(n)
            if self._stopped():
                return
        if t.action is not None:
            self._run(f"transition {t.name} action", t.action)
            if self._stopped():
                return
        self._enter(full[k:])

    def _branch(self, n):
        if n in self._via:
            raise SimError(f"{self.owner!r}: statechart {self.decl.name}, branch {n}: its transitions lead back to it "
                           f"at t={self.model.env.now} with no time passing; a branch must reach a state")
        for i in self.decl.out[n]:
            t = self.decl.transitions[i]
            if t.default or self._run(f"transition {t.name} condition", t.value):
                self._via.add(n)
                try:
                    return self._go(t)
                finally:
                    self._via.discard(n)
            if self._stopped():
                return
        raise SimError(f"{self.owner!r}: statechart {self.decl.name}, branch {n}: no transition out of it holds "
                       f"at t={self.model.env.now}")

    def _fire(self, t, i):
        """`t` fires (its guard held): an internal one runs its action and is scheduled again."""
        if not t.internal:
            return self._go(t)
        if t.action is not None:
            self._run(f"transition {t.name} action", t.action)
        if t.trigger in ("timeout", "rate") and not self._stopped():
            self._schedule(i)

    def _held(self, t):
        return t.guard is None or self._run(f"transition {t.name} guard", t.guard)

    def _schedule(self, i):
        t = self.decl.transitions[i]
        v = t.value
        if callable(v):
            v = self._run(f"transition {t.name} {t.trigger}", v)
        m = self.model
        if isinstance(v, bool) or not isinstance(v, numbers.Real) or not v >= 0:
            raise SimError(f"{self.owner!r}: statechart {self.decl.name}, transition {t.name}: {t.trigger} "
                           f"is {v!r} at t={m.env.now}; it must be a number >= 0")
        if t.trigger == "rate":
            if v == 0:
                return  # rate 0 never fires
            v = 0.0 if v == math.inf else m.rng.expovariate(v)
        if t.internal and v == 0:  # it records nothing, so no row limit would stop it
            raise SimError(f"{self.owner!r}: statechart {self.decl.name}, internal transition {t.name} has "
                           f"{t.trigger} {t.value if t.trigger == 'timeout' else 'inf'} at t={m.env.now}: "
                           f"it would fire for ever")
        self._pending[i] = m.env.now + v
        m.env.timeout(v).callbacks.append(lambda _: self._due())

    def _due(self):
        """A timer is due. Of every timer due now, the innermost source fires first, then the one
        declared first. Each due timer has its own callback and each callback fires at most one,
        so every timer that stays valid fires."""
        if self._stopped():
            return
        now, d = self.model.env.now, self.decl
        due = [j for j, t in self._pending.items() if t == now]
        if not due:
            return
        j = min(due, key=lambda j: (-d.depth[d.transitions[j].source], j))
        del self._pending[j]
        t = d.transitions[j]
        ag._act(self.owner, self._where(f"transition {t.name}"), lambda: self._timer(t, j))

    def _timer(self, t, i):
        if self._held(t):
            self._fire(t, i)
        elif t.trigger == "rate" and not self._stopped():
            self._schedule(i)  # a rate whose guard is false draws a fresh gap; a timeout is spent

    def _first(self, kind, match=None):
        """Fire the first transition of `kind` from the leaf up whose match and guard hold. True if one fired."""
        d = self.decl
        for n in reversed(self._path):
            for i in d.by_kind[n][kind]:
                t = d.transitions[i]
                if (match is None or match(t)) and self._held(t):
                    self._fire(t, i)
                    return True
                if self._stopped():
                    return False
        return False

    def _condition(self) -> bool:
        if self._stopped():
            self.model._conds.discard(self)
            return False
        return self._first("condition", lambda t: self._run(f"transition {t.name} condition", t.value))

    def _message(self, msg, sender) -> bool:
        if self._stopped():
            return False

        def match(t):
            v = t.value
            return self._run(f"transition {t.name} message", v, msg) if callable(v) else v == msg

        return self._first("message", match)

    def _arrival(self):
        if not self._stopped():
            self._first("arrival")

    def _sync(self):
        """Keep this chart in the model's set of charts with a condition transition active."""
        if not self._stopped() and any(self.decl.by_kind[n]["condition"] for n in self._path):
            self.model._conds.add(self)
        else:
            self.model._conds.discard(self)


ROUNDS = 1000  # condition rounds at one time before a run is called a loop
ZERO_TIME_LIMIT = 1_000_000  # messages delivered in one settling, as the model's limit on rows at one time


def settle(m):
    """After an action: fire condition transitions, in creation order, until none fires; then
    deliver the next message, and again, until no message is left."""
    m._depth += 1
    try:
        rounds = delivered = 0
        while True:
            while m._conds:
                fired = [c for c in sorted(m._conds, key=lambda c: c.key) if c._condition()]
                if not fired:
                    break
                rounds += 1
                if rounds > ROUNDS:
                    who = ", ".join(sorted({repr(c.owner) for c in fired}))
                    raise SimError(f"statechart conditions still firing after {ROUNDS} rounds at t={m.env.now}: "
                                   f"{who}; a condition that stays true after its transition loops")
            if not m._mail:
                return
            rounds = 0  # the limit is on rounds in a row; each delivery starts again
            delivered += 1
            if delivered > ZERO_TIME_LIMIT:  # messages record nothing, so no row limit would stop a loop of them
                raise SimError(f"{ZERO_TIME_LIMIT:,} messages delivered at t={m.env.now} without time advancing: "
                               f"do two agents answer each other's messages for ever?")
            deliver(m, *m._mail.popleft())
    finally:
        m._depth -= 1


def deliver(m, msg, to, sender):
    if isinstance(to, ag.Agent) and (to.__dict__.get("_removing") or to.__dict__.get("_gone")):
        return  # a message to an agent removed before delivery is dropped

    def take():
        for c in to.__dict__.get("_charts", {}).values():
            c._message(msg, sender)
        on_message = getattr(type(to), "on_message", None) if isinstance(to, ag.Agent) else None
        if on_message is not None and not to.__dict__.get("_removing"):
            on_message(to, msg, sender)

    ag._act(to, "on_message", take)


def send(sender, msg, to):
    """Queue `msg` to `to` (an agent, main, or a population: each agent in it, in creation order),
    delivered after the current action, in send order."""
    m = ag._model(sender)
    if m.env is None:
        raise SimError(f"{ag._label(sender)}: send works during a run")
    if isinstance(to, ag.Population):
        targets = list(to)
    elif isinstance(to, (ag.Agent, ag.Main)):
        targets = [to]
    else:
        raise SimError(f"{ag._label(sender)}: send needs an agent, main, or a population, got {to!r}")
    m._mail.extend((msg, r, sender) for r in targets)
    if not m._depth:
        settle(m)
