"""Statistics, derived only from the trace."""
import json
import math
import statistics
from collections import defaultdict
from dataclasses import dataclass
from statistics import NormalDist

from vz.core.trace import meta, rows

DELTA = {"create": 1, "enter": 1, "unbatch": 1, "exit": -1, "destroy": -1, "batch": -1}
NAN = math.nan


def t_quantile(p, df):
    """Student t quantile via Cornish-Fisher expansion (error < 0.03 for df >= 3)."""
    z = NormalDist().inv_cdf(p)
    return (z + (z**3 + z) / (4 * df) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * df**2)
            + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / (384 * df**3))


@dataclass(frozen=True)
class Estimate:
    mean: float
    half: float  # 95% CI half-width; NaN with one replication
    n: int
    df: float | None = None  # degrees of freedom of the t interval; None means n - 1

    @property
    def lo(self):
        return self.mean - self.half

    @property
    def hi(self):
        return self.mean + self.half

    def covers(self, x) -> bool:
        return self.lo <= x <= self.hi

    @property
    def half99(self):
        """99% CI half-width, rescaled from the stored 95% one."""
        df = self.df if self.df is not None else self.n - 1
        return self.half * t_quantile(0.995, df) / t_quantile(0.975, df) if df > 0 else NAN

    def __str__(self):
        return _num(self.mean, 4) if math.isnan(self.half) else f"{_num(self.mean, 4)} ± {_num(self.half, 2)}"


def _num(x, sig) -> str:
    """`sig` significant digits, but whole numbers with separators instead of e+NN."""
    return f"{x:,.0f}" if abs(x) >= 10**sig else f"{x:.{sig}g}"


def estimate(values) -> Estimate:
    n = len(values)
    mean = math.fsum(values) / n
    if n < 2 or math.isnan(mean):
        return Estimate(mean, NAN, n)
    return Estimate(mean, t_quantile(0.975, n - 1) * statistics.stdev(values) / math.sqrt(n), n)


def welch(a, b) -> Estimate:
    """mean(a) - mean(b) with a Welch-Satterthwaite t interval (95% in `half`, 99% in `half99`)."""
    va, vb = statistics.variance(a) / len(a), statistics.variance(b) / len(b)
    se2 = va + vb
    df = se2**2 / (va**2 / (len(a) - 1) + vb**2 / (len(b) - 1)) if se2 else math.inf
    mean = statistics.fmean(a) - statistics.fmean(b)
    return Estimate(mean, t_quantile(0.975, df) * math.sqrt(se2), len(a) + len(b), df)


def _mean(xs):
    return math.fsum(xs) / len(xs) if xs else NAN


def per_rep(table) -> list:
    m = meta(table)
    by_rep = defaultdict(list)
    for r in rows(table):
        by_rep[r[0]].append(r)
    blocks = [b["id"] for b in m["graph"]["blocks"]]
    pools = [p["id"] for p in m["graph"].get("pools", [])]
    waits_at = _waits_at(m)
    pops = [p["name"] for p in m["graph"].get("populations", [])]
    services = {b["id"]: b["options"] for b in m["graph"]["blocks"] if b["type"] == "Service"}
    size = {p["id"]: p["size"] for p in m["graph"].get("pools", [])}
    data = {d["name"] for d in m["graph"].get("data", [])}
    return [{**_one_rep(by_rep[rep], blocks, m["until"], m["warmup"]),
             **_waits_rep(by_rep[rep], waits_at, m["warmup"]),
             **_stations_rep(by_rep[rep], services, size, m["until"], m["warmup"]),
             **_pools_rep(by_rep[rep], pools, m["until"], m["warmup"]),
             **_vars_rep(by_rep[rep], m["until"], m["warmup"]),
             **_populations_rep(by_rep[rep], m["until"], m["warmup"], pops),
             **_states_rep(by_rep[rep], m["until"], m["warmup"], m["graph"]),
             **_data_rep(by_rep[rep], m["until"], m["warmup"], m["graph"]),
             **_custom_rep(by_rep[rep], m["warmup"], data)} for rep in range(m["replications"])]


def _waits_at(m) -> list:
    """Blocks where entities wait for resources inside: Service and Seize."""
    return [b["id"] for b in m["graph"]["blocks"] if b["type"] in ("Service", "Seize")]


def _waits_rep(rs, waits_at, warm):
    """Per Service and Seize: mean time from enter to first grant, per granted visit."""
    at, enter, waits = set(waits_at), {}, defaultdict(list)
    for _, _, t, kind, e, b, *_ in rs:
        if kind == "enter" and b in at:
            enter[(e, b)] = t
        elif kind == "seize" and (e, b) in enter:
            t0 = enter.pop((e, b))
            if t0 >= warm:
                waits[b].append(t - t0)
    return {("block", b, "mean_wait"): _mean(waits[b]) for b in waits_at}


STATES = ("busy", "blocked", "down", "waiting", "starved")


def _stations_rep(rs, services, size, until, warm):
    """Per Service: time shares of its state, first match wins: busy (an entity holds its units
    and is not blocked), blocked (an entity is blocked on its exit), down (no option can be
    served: some pool of each has too few unfailed units), waiting (entities wait for units),
    starved (empty). Also `preemptions`: preemption events (one per victim and instant, however
    many unit rows)."""
    span = until - warm
    held = {b: defaultdict(int) for b in services}  # entity -> units it holds from this Service
    blocked = {b: set() for b in services}
    level = defaultdict(int)
    failed = defaultdict(int)
    time = {b: dict.fromkeys(STATES, 0.0) for b in services}
    cur = {b: ("starved", 0.0) for b in services}  # state and since when
    watch = defaultdict(list)  # pool -> Services that use it
    for b, opts in services.items():
        for p in dict.fromkeys(p for o in opts for p in o):
            watch[p].append(b)
    preempts = {b: set() for b in services}

    def update(b, t):
        if any(e not in blocked[b] for e in held[b]):  # held only has current holders
            state = "busy"
        elif blocked[b]:
            state = "blocked"
        elif all(any(size[p] - failed[p] < q for p, q in o.items()) for o in services[b]):
            state = "down"
        else:
            state = "waiting" if level[b] else "starved"
        old, since = cur[b]
        if state != old:
            time[b][old] += max(t, warm) - max(since, warm)
            cur[b] = (state, t)

    for _, _, t, kind, e, b, _, res, _, _ in rs:
        if kind in ("fail", "repair"):
            failed[res] += 1 if kind == "fail" else -1
            for sb in watch[res]:
                update(sb, t)
            continue
        if b not in services:
            continue
        if kind in DELTA:
            level[b] += DELTA[kind]
        elif kind in ("seize", "release"):
            held[b][e] += 1 if kind == "seize" else -1
            if not held[b][e]:
                del held[b][e]
        elif kind == "block":
            blocked[b].add(e)
        elif kind == "unblock":
            blocked[b].discard(e)
        elif kind == "preempt":
            if t >= warm:
                preempts[b].add((t, e))
            continue
        else:
            continue
        update(b, t)
    out = {}
    for b in services:
        old, since = cur[b]
        time[b][old] += until - max(since, warm)
        for st in STATES:
            out[("block", b, f"share_{st}")] = time[b][st] / span
        out[("block", b, "preemptions")] = len(preempts[b])
    return out


def _bins_rep(rs, period, bin, sl, warm):
    """Per bin of creation time of day (t % period), for root entities created after warmup:
    arrivals, mean_wait (creation to first grant, granted ones), service_level (share granted
    within `sl`, of all arrivals), and loss_fraction."""
    born, first, lost = {}, {}, set()
    for _, _, t, kind, e, b, *_, data in rs:
        if kind == "create":
            d = json.loads(data)
            if "clone_of" not in d and not d.get("members") and t >= warm:
                born[e] = t
        elif kind == "seize" and e in born and e not in first:
            first[e] = t - born[e]
        elif (kind == "drop" or (kind == "destroy" and data == LOST)) and e in born:
            lost.add(e)
    out = {}
    for start in [i * bin for i in range(round(period / bin))]:
        es = [e for e, t in born.items() if start <= t % period < start + bin]
        key = f"{start:g}"
        out[("bin", key, "arrivals")] = len(es)
        if not es:
            continue
        ws = [first[e] for e in es if e in first]
        if ws:
            out[("bin", key, "mean_wait")] = _mean(ws)
        if sl is not None:
            out[("bin", key, "service_level")] = sum(w <= sl for w in ws) / len(es)
        out[("bin", key, "loss_fraction")] = sum(e in lost for e in es) / len(es)
    return out


class _Step:
    """Time integral of a step function, clipped to [warm, until]."""

    def __init__(self, warm):
        self.warm, self.level, self.last, self.area = warm, 0, 0.0, 0.0

    def set(self, t, level):
        self.area += self.level * (max(t, self.warm) - max(self.last, self.warm))
        self.last, self.level = t, level


def _pools_rep(rs, pools, until, warm):
    span = until - warm
    busy = {p: _Step(warm) for p in pools}
    cap = {p: _Step(warm) for p in pools}
    down = {p: _Step(warm) for p in pools}
    seizes, failures = defaultdict(int), defaultdict(int)
    for _, _, t, kind, e, b, _, res, unit, data in rs:
        if kind == "seize":
            busy[res].set(t, busy[res].level + 1)
            seizes[res] += t >= warm
        elif kind == "release":
            busy[res].set(t, busy[res].level - 1)
        elif kind == "capacity":
            cap[res].set(t, json.loads(data)["capacity"])
        elif kind == "fail":
            down[res].set(t, down[res].level + 1)
            failures[res] += t >= warm
        elif kind == "repair":
            down[res].set(t, down[res].level - 1)
    out = {}
    for p in pools:
        for s in (busy[p], cap[p], down[p]):
            s.set(until, s.level)
        out[("pool", p, "mean_busy")] = busy[p].area / span
        out[("pool", p, "mean_capacity")] = cap[p].area / span
        out[("pool", p, "utilization")] = busy[p].area / cap[p].area if cap[p].area else NAN
        out[("pool", p, "mean_failed")] = down[p].area / span
        out[("pool", p, "seizes")] = seizes[p]
        out[("pool", p, "failures")] = failures[p]
    return out


def _custom_rep(rs, warm, data=()):
    """Per block (or "model") and numeric field of custom rows after warmup: count, sum, mean.
    The rows of the data elements named in `data` are left out: they have their own metrics."""
    vals = defaultdict(list)
    for _, _, t, kind, e, b, *_, data_ in rs:
        if kind != "custom" or t < warm:
            continue
        d = json.loads(data_)
        if isinstance(d, dict) and not (b is None and d.get("data") in data):
            for f, v in d.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    vals[f"{b or 'model'} {f}"].append(v)
    out = {}
    for k, vs in vals.items():
        out[("custom", k, "count")] = len(vs)
        out[("custom", k, "sum")] = math.fsum(vs)
        out[("custom", k, "mean")] = _mean(vs)
    return out


DATA_METRICS = {"statistics": ("count", "mean", "min", "max", "std"), "histogram": ("count", "mean", "min", "max", "std"),
                "dataset": ("count", "mean", "last"), "output": ("value",)}


def _data_rep(rs, until, warm, graph):
    """Per data element of the header's `data`, its values after the warmup, every agent of an
    agent type's element pooled: see DATA_METRICS. A continuous Statistics is weighted by time
    over [warm, until], each owner from its first add (or warm) to the end (or its removal): the
    pooled mean is the total area over the total time; min and max are of the levels held then."""
    decls = {d["name"]: d for d in graph.get("data", [])}
    if not decls:
        return {}
    vals, last = defaultdict(list), {}
    count = dict.fromkeys(decls, 0)
    held = {}  # (name, owner) -> [first, last change, level]: continuous statistics
    area, area2, span, levels = defaultdict(float), defaultdict(float), defaultdict(float), defaultdict(list)
    of_owner = defaultdict(list)

    def close(key, t):  # the level held from the last change up to t
        first, t0, level = held[key]
        dt = max(t, warm) - max(t0, warm)
        area[key[0]] += level * dt
        area2[key[0]] += level * level * dt
        if t > warm:
            levels[key[0]].append(level)

    for _, _, t, kind, e, b, *_, data in rs:
        if kind == "destroy" and e in of_owner:
            for key in of_owner.pop(e):
                close(key, t)
                span[key[0]] += max(t, warm) - max(held.pop(key)[0], warm)
            continue
        if kind != "custom" or b is not None or not data or '"data"' not in data:
            continue
        d = json.loads(data)
        name = d.get("data") if isinstance(d, dict) else None
        if name not in decls:
            continue
        v = d["v"]
        if decls[name]["kind"] == "statistics" and decls[name].get("continuous"):
            key = (name, d.get("owner"))
            if key in held:
                close(key, t)
                held[key][1:] = [t, v]
            else:
                held[key] = [t, t, v]
                if key[1] is not None:
                    of_owner[key[1]].append(key)
            if t >= warm:
                count[name] += 1
                levels[name].append(v)
        elif t >= warm and v is not None:
            vals[name].append(v)
            last[name] = v
    for key, (first, _, _) in held.items():
        close(key, until)
        span[key[0]] += until - max(first, warm)
    out = {}
    for name, decl in decls.items():
        metric = lambda m: ("data", name, m)
        xs = vals[name]
        if decl["kind"] == "output":
            out[metric("value")] = _mean(xs)
        elif decl["kind"] == "dataset":
            out[metric("count")], out[metric("mean")], out[metric("last")] = len(xs), _mean(xs), last.get(name, NAN)
        elif decl.get("continuous"):
            t = span[name]
            mean = area[name] / t if t else NAN
            out[metric("count")], out[metric("mean")] = count[name], mean
            out[metric("min")] = min(levels[name], default=NAN)
            out[metric("max")] = max(levels[name], default=NAN)
            out[metric("std")] = math.sqrt(max(0.0, area2[name] / t - mean * mean)) if t else NAN
        else:
            out[metric("count")], out[metric("mean")] = len(xs), _mean(xs)
            out[metric("min")], out[metric("max")] = min(xs, default=NAN), max(xs, default=NAN)
            out[metric("std")] = statistics.stdev(xs) if len(xs) > 1 else NAN
    return out


def _vars_rep(rs, until, warm):
    """Per var: time average, min, and max over [warm, until], and the final value."""
    step, lo, hi = {}, {}, {}
    for _, _, t, kind, *_, data in rs:
        if kind != "var":
            continue
        d = json.loads(data)
        name, v = d["name"], d["value"]
        s = step.setdefault(name, _Step(warm))
        if t > warm and name not in lo:  # the value held at warm, before this change
            lo[name] = hi[name] = s.level
        s.set(t, v)
        if t >= warm:
            lo[name], hi[name] = min(lo.get(name, v), v), max(hi.get(name, v), v)
    out = {}
    for name, s in step.items():
        final = s.level
        s.set(until, final)
        out[("var", name, "mean")] = s.area / (until - warm)
        out[("var", name, "min")] = lo.get(name, final)
        out[("var", name, "max")] = hi.get(name, final)
        out[("var", name, "final")] = final
    return out


LOST = '{"lost": true}'


def _populations_rep(rs, until, warm, pops=()):
    """Per population: agents created and removed after warm, size over [warm, until] (time
    average, max, final), and the mean time alive of removed agents created after warm. Every
    population in `pops` (the header's) starts at size 0, so one that never had an agent has
    its zeros; its mean time alive is missing (NaN), as an average of nothing is."""
    size, peak, created, removed, lives = {p: _Step(warm) for p in pops}, {}, defaultdict(int), defaultdict(int), \
        defaultdict(list)
    member = {}  # agent -> (population, t created)
    for _, _, t, kind, e, b, _, _, _, data in rs:
        if b is not None:
            continue
        if kind == "create" and data and '"population"' in data:
            pop = json.loads(data)["population"]
            member[e] = (pop, t)
            s = size.setdefault(pop, _Step(warm))
            created[pop] += t >= warm
            delta = 1
        elif kind == "destroy" and e in member:
            pop, t0 = member.pop(e)
            s = size[pop]
            removed[pop] += t >= warm
            if t0 >= warm:
                lives[pop].append(t - t0)
            delta = -1
        else:
            continue
        if t > warm and pop not in peak:  # the size held at warm, before this change
            peak[pop] = s.level
        s.set(t, s.level + delta)
        if t >= warm:
            peak[pop] = max(peak.get(pop, s.level), s.level)
    out = {}
    for pop, s in size.items():
        final = s.level
        s.set(until, final)
        out[("population", pop, "created")] = created[pop]
        out[("population", pop, "removed")] = removed[pop]
        out[("population", pop, "mean_size")] = s.area / (until - warm)
        out[("population", pop, "max_size")] = peak.get(pop, final)
        out[("population", pop, "final_size")] = final
        out[("population", pop, "mean_time_alive")] = _mean(lives[pop])
    return out


def _states_rep(rs, until, warm, graph):
    """Per population and statechart (the header's `statecharts`): the number of its agents in
    each leaf state over [warm, until] (time average, `<chart>.<state>.mean`) and at the end
    (`.final`). Composite states are not summed."""
    charts = graph.get("statecharts")
    if not charts:
        return {}
    pops = {p["name"]: charts[p["agent"]] for p in graph.get("populations", []) if p["agent"] in charts}
    count = {(p, c, s): _Step(warm) for p, cs in pops.items() for c, leaves in cs.items() for s in leaves}
    now = {}  # agent -> (population, {chart: state})
    for _, _, t, kind, e, b, _, _, _, data in rs:
        if b is not None or (kind != "destroy" and not data):
            continue
        if kind == "create":
            d = json.loads(data)
            pop = d.get("population")
            if pop in pops:
                held = {c: d["attrs"][c] for c in pops[pop]}
                now[e] = (pop, held)
                for c, st in held.items():
                    count[pop, c, st].set(t, count[pop, c, st].level + 1)
        elif kind == "attr" and e in now:
            pop, held = now[e]
            for c, st in json.loads(data).items():
                if c in held:
                    old = count[pop, c, held[c]]
                    old.set(t, old.level - 1)
                    held[c] = st
                    count[pop, c, st].set(t, count[pop, c, st].level + 1)
        elif kind == "destroy" and e in now:
            pop, held = now.pop(e)
            for c, st in held.items():
                count[pop, c, st].set(t, count[pop, c, st].level - 1)
    out = {}
    for (pop, c, st), s in count.items():
        final = s.level
        s.set(until, final)
        out[("population", pop, f"{c}.{st}.mean")] = s.area / (until - warm)
        out[("population", pop, f"{c}.{st}.final")] = final
    return out


def _one_rep(rs, blocks, until, warm):
    span = until - warm
    level, last, area, peak = defaultdict(int), defaultdict(float), defaultdict(float), defaultdict(int)
    entries, exits, drops, times = defaultdict(int), defaultdict(int), defaultdict(int), defaultdict(list)
    since, born, sys_times = {}, {}, []
    created = destroyed = dropped = clones_created = batches_created = 0
    alive = _Step(warm)  # root entities created and not yet ended, batched members included
    batched = _Step(warm)
    blocked = defaultdict(lambda: _Step(warm))  # block -> number of its entities with a blocked offer
    gate = {}  # Hold block -> step of open (1) / closed (0)
    walks = {}  # Move block -> ([lengths], [speeds]) of its walks after warmup
    walked, sys_walked = defaultdict(float), []  # root entity -> distance so far; totals of departed roots
    walking = {}  # entity -> (block, t0, length, time, index in that block's lengths or None) of its walk
    for _, _, t, kind, e, b, _, _, _, data in rs:
        d = DELTA.get(kind)
        if d:
            area[b] += level[b] * (max(t, warm) - max(last[b], warm))
            last[b] = t
            level[b] += d
            peak[b] = max(peak[b], level[b])
        if kind in ("create", "enter", "unbatch"):
            since[(e, b)] = t
            entries[b] += t >= warm
        elif kind in ("exit", "destroy", "batch"):
            t0 = since.pop((e, b))
            if t0 >= warm:
                times[b].append(t - t0)
            exits[b] += t >= warm
        if kind == "block":
            blocked[b].set(t, blocked[b].level + 1)
        elif kind == "unblock":
            blocked[b].set(t, blocked[b].level - 1)
        if kind == "gate":
            gate.setdefault(b, _Step(warm)).set(t, int(json.loads(data)["open"]))
        if kind == "move" and b is not None:  # an agent's walk (block null) is not a Move block's
            d = json.loads(data)
            lengths, speeds = walks.setdefault(b, ([], []))
            if t >= warm:
                lengths.append(d["length"])
                if d["time"] > 0:  # a walk of no time has no speed
                    speeds.append(d["length"] / d["time"])
            if e in born:
                walked[e] += d["length"]
            walking[e] = (b, t, d["length"], d["time"], len(lengths) - 1 if t >= warm else None)
        elif kind == "exit" and e in walking and walking[e][0] == b:
            _, t0, length, time, i = walking.pop(e)
            if t < t0 + time:  # cut short: only the part walked counts
                done = length * (t - t0) / time
                if i is not None:
                    walks[b][0][i] = done
                if e in born:
                    walked[e] -= length - done
        if kind == "batch":
            batched.set(t, batched.level + 1)
        elif kind == "unbatch":
            batched.set(t, batched.level - 1)
        if kind == "create":
            d = json.loads(data)
            if "clone_of" in d:
                clones_created += t >= warm
            elif d.get("members"):  # a permanent batch (members []) is a new product: a root
                batches_created += t >= warm
            else:  # a root entity: the unit of system metrics
                born[e] = t
                created += t >= warm
                alive.set(t, alive.level + 1)
        elif kind in ("destroy", "drop") and e in born:
            t0 = born.pop(e)
            alive.set(t, alive.level - 1)
            if kind == "drop" or data == LOST:
                dropped += t >= warm
            elif data is None:  # left through a Sink
                if t0 >= warm:
                    sys_times.append(t - t0)
                    sys_walked.append(walked[e])
                destroyed += t >= warm
            # ponytail: a root destroyed inside a permanent batch is neither a departure nor a loss
        if kind == "drop" or (kind == "destroy" and data == LOST):
            drops[b] += t >= warm
    out = {}
    for b in blocks:
        area[b] += level[b] * (until - max(last[b], warm))
        out[("block", b, "entries")] = entries[b]
        out[("block", b, "exits")] = exits[b]
        out[("block", b, "drops")] = drops[b]
        out[("block", b, "mean_contents")] = area[b] / span
        out[("block", b, "max_contents")] = peak[b]
        out[("block", b, "mean_time")] = _mean(times[b])
        blocked[b].set(until, blocked[b].level)
        out[("block", b, "mean_blocked")] = blocked[b].area / span
    for b, g in gate.items():
        g.set(until, g.level)
        out[("block", b, "fraction_open")] = g.area / span
    for b, t0, length, time, i in walking.values():  # still walking when the run ended: only the part walked counts
        if i is not None and t0 + time > until:
            walks[b][0][i] = length * (until - t0) / time
    for b, (lengths, speeds) in walks.items():
        out[("block", b, "mean_distance")] = _mean(lengths)
        out[("block", b, "mean_speed")] = _mean(speeds)
    if walks:  # distance walked per root that left through a Sink
        out[("system", "", "mean_distance")] = _mean(sys_walked)
    out[("system", "", "created")] = created
    out[("system", "", "destroyed")] = destroyed
    out[("system", "", "dropped")] = dropped
    out[("system", "", "loss_fraction")] = dropped / created if created else NAN
    out[("system", "", "mean_time_in_system")] = _mean(sys_times)
    out[("system", "", "throughput")] = destroyed / span
    alive.set(until, alive.level)
    out[("system", "", "mean_in_system")] = alive.area / span
    out[("system", "", "clones_created")] = clones_created
    out[("system", "", "batches_created")] = batches_created
    batched.set(until, batched.level)
    out[("system", "", "mean_in_batches")] = batched.area / span
    return out


_MISSING = object()


def _by_rep(rs, attr, waits_at, until, warm):
    """One replication's metrics grouped by `attr`: per value of the entity attribute (from its
    create row) and per pool and value of the unit attribute (from the first capacity row)."""
    span, scope = until - warm, f"by {attr}"
    val, born = {}, {}
    created, dropped, times = defaultdict(int), defaultdict(int), defaultdict(list)
    enter, waits = {}, defaultdict(list)
    units, busy, cap = {}, {}, {}  # pool -> unit values; (pool, value) -> _Step
    for _, _, t, kind, e, b, _, res, unit, data in rs:
        if kind == "create":
            d = json.loads(data)
            v = d["attrs"].get(attr, _MISSING)
            if v is _MISSING:
                continue
            val[e] = v = str(v)
            if "clone_of" not in d and not d.get("members"):
                born[e] = t
                created[v] += t >= warm
        elif kind == "enter" and b in waits_at and e in val:
            enter[(e, b)] = t
        elif kind == "seize" and (e, b) in enter:
            t0 = enter.pop((e, b))
            if t0 >= warm:
                waits[(val[e], b)].append(t - t0)
        elif kind in ("destroy", "drop") and e in born:
            t0, v = born.pop(e), val[e]
            if kind == "drop" or data == LOST:
                dropped[v] += t >= warm
            elif data is None and t0 >= warm:
                times[v].append(t - t0)
        elif kind == "capacity":
            d = json.loads(data)
            if res not in units:
                if "units" not in d or not any(attr in a for a in d["units"]):
                    units[res] = None
                    continue
                units[res] = [str(a.get(attr, "")) for a in d["units"]]
                for v in set(units[res]):
                    busy[(res, v)], cap[(res, v)] = _Step(warm), _Step(warm)
            if units[res] is not None:
                k = d["capacity"]
                for v in set(units[res]):
                    cap[(res, v)].set(t, sum(1 for i, x in enumerate(units[res]) if x == v and i < k))
        elif kind in ("seize", "release") and units.get(res):
            s = busy[(res, units[res][unit])]
            s.set(t, s.level + (1 if kind == "seize" else -1))
    out = {}
    for v in set(val.values()):
        out[(scope, v, "created")] = created[v]
        if created[v]:
            out[(scope, v, "loss_fraction")] = dropped[v] / created[v]
        if times[v]:
            out[(scope, v, "mean_time_in_system")] = _mean(times[v])
    for (v, b), ws in waits.items():
        out[(scope, v, f"mean_wait {b}")] = _mean(ws)
    for (res, v), s in busy.items():
        c = cap[(res, v)]
        s.set(until, s.level)
        c.set(until, c.level)
        pid = (f"pool {scope}", f"{res} {v}")
        out[(*pid, "mean_busy")] = s.area / span
        out[(*pid, "mean_capacity")] = c.area / span
        out[(*pid, "utilization")] = s.area / c.area if c.area else NAN
    return out


COUNTS = ("created", "arrivals", "count", "sum")  # 0 in a replication without that group or field
INTEGER = {"removed", "max_size", "final_size", "entries", "exits", "drops", "max_contents", "created", "destroyed", "dropped", "clones_created",
           "batches_created", "seizes", "failures", "preemptions", "arrivals", "count"}


def _combine(per) -> dict:
    """Estimates over replications; a key missing from some replication counts 0 if it is a
    count, and is otherwise averaged over the replications that have it. NaN (no data in that
    replication, like the mean time of a block nobody visited) is skipped too; `Estimate.n`
    tells how many replications had data."""
    out = {}
    for k in dict.fromkeys(k for g in per for k in g):
        vals = [g.get(k, 0 if k[2] in COUNTS else None) for g in per]
        vals = [v for v in vals if v is not None and not (isinstance(v, float) and math.isnan(v))]
        out[k] = estimate(vals) if vals else Estimate(NAN, NAN, 0)
    return out


def summarize(table, by=(), period=None, bin=None, sl=None) -> dict:
    """Mean ± CI over replications of every per-replication metric. `by`: attribute names to
    group by (see _by_rep). `period` and `bin`: time-of-day bins (see _bins_rep), with `sl` the
    service level threshold. A grouped metric averages over the replications that have it,
    except counts, which are 0 where missing."""
    if (period is None) != (bin is None):
        raise ValueError("give both period and bin")
    if period is not None and abs(period / bin - round(period / bin)) > 1e-9:
        raise ValueError("bin must divide period")
    out = _combine(per_rep(table))
    if by or period:
        m = meta(table)
        waits_at = set(_waits_at(m))
        by_rep = defaultdict(list)
        for r in rows(table):
            by_rep[r[0]].append(r)
        grouped = []
        for i in range(m["replications"]):
            g = {k: v for a in by for k, v in _by_rep(by_rep[i], a, waits_at, m["until"], m["warmup"]).items()}
            if period:
                g.update(_bins_rep(by_rep[i], period, bin, sl, m["warmup"]))
            grouped.append(g)
        out.update(_combine(grouped))
    return out


def levels(table, block, rep=0) -> list:
    """Contents of `block` over time as a step series [(t, level), ...]."""
    out, lvl = [(0.0, 0)], 0
    for r in rows(table):
        if r[0] == rep and r[5] == block and r[3] in DELTA:
            lvl += DELTA[r[3]]
            out.append((r[2], lvl))
    return out


def var_levels(table, name, rep=0) -> list:
    """Values of var `name` over time as a step series [(t, value), ...]."""
    return [(r[2], d["value"]) for r in rows(table)
            if r[0] == rep and r[3] == "var" and (d := json.loads(r[9]))["name"] == name]


def pool_levels(table, pool, rep=0) -> dict:
    """Busy, capacity, and failed units of `pool` over time, each a step series [(t, level), ...]."""
    out = {"busy": [(0.0, 0)], "capacity": [(0.0, 0)], "failed": [(0.0, 0)]}
    for r in rows(table):
        if r[0] != rep or r[7] != pool:
            continue
        kind, t = r[3], r[2]
        if kind in ("seize", "release"):
            out["busy"].append((t, out["busy"][-1][1] + (1 if kind == "seize" else -1)))
        elif kind in ("fail", "repair"):
            out["failed"].append((t, out["failed"][-1][1] + (1 if kind == "fail" else -1)))
        elif kind == "capacity":
            out["capacity"].append((t, json.loads(r[9])["capacity"]))
    return out


def state_levels(table, pop, chart, rep=0) -> dict:
    """Per leaf state of `chart`, the count of population `pop`'s agents in it over time, as step
    series {leaf: [(t, count), ...]} in the header's order of leaves."""
    g = meta(table)["graph"]
    agent = next(p["agent"] for p in g["populations"] if p["name"] == pop)
    out = {leaf: [(0.0, 0)] for leaf in g["statecharts"][agent][chart]}
    now = {}  # agent -> its leaf

    def step(leaf, t, d):
        out[leaf].append((t, out[leaf][-1][1] + d))

    for r in rows(table):
        if r[0] != rep or r[5] is not None or r[3] not in ("create", "attr", "destroy"):
            continue
        e, t = r[4], r[2]
        if r[3] == "create":
            d = json.loads(r[9])
            if d.get("population") == pop:
                now[e] = d["attrs"][chart]
                step(now[e], t, 1)
        elif e in now and r[3] == "attr":
            leaf = json.loads(r[9]).get(chart)
            if leaf is not None:
                step(now[e], t, -1)
                now[e] = leaf
                step(leaf, t, 1)
        elif e in now:
            step(now.pop(e), t, -1)
    return out


def population_levels(table, name, rep=0) -> list:
    """Size of population `name` over time as a step series [(t, size), ...]."""
    out, members = [(0.0, 0)], set()
    for r in rows(table):
        if r[0] != rep or r[5] is not None:
            continue
        if r[3] == "create" and r[9] and json.loads(r[9]).get("population") == name:
            members.add(r[4])
            out.append((r[2], out[-1][1] + 1))
        elif r[3] == "destroy" and r[4] in members:
            members.discard(r[4])
            out.append((r[2], out[-1][1] - 1))
    return out
