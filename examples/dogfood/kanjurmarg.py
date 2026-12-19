"""Kanjurmarg station: who crosses which foot overbridge (FOB) in the evening peak.

An agent model, the acceptance of the agent layer. Passengers come in six Poisson streams (three
west entrances, entering and leaving), each takes a route at random (straight to PF1, or over FOB
2 or FOB 3; FOB 1 is closed), and walks it way-point by way-point. Crossings are counted when a
passenger reaches an FOB's mid-point. Time is in minutes, length in metres.

Reference: an AnyLogic model of the same station (credit: github.com/biprabhanu/Kanjurmarg-simulation).
EXPECTED numbers and the comparison: docs/dogfood/kanjurmarg.md.

    uv run vz run examples/dogfood/kanjurmarg.py --until 60 --reps 30
    uv run vz experiment examples/dogfood/kanjurmarg_scenarios.vzexp.json --out /tmp/kanjurmarg
"""
from vz import Agent, Model, param, var
from vz.space import Space

ENTRANCES = {"naval": 16, "huma": 46, "gandhi": 78}  # y of each west entrance
RATES = {("naval", True): 10.00, ("naval", False): 42.00, ("huma", True): 27.20, ("huma", False): 50.00,
         ("gandhi", True): 33.33, ("gandhi", False): 6.66}  # passengers a minute
ROUTES = ["pf1", "fob2", "fob3"]
SHARES = [65.89 / 169.19, 70.00 / 169.19, 33.30 / 169.19]
FOBS = {"fob2": 32, "fob3": 62}  # y of each open FOB
CAPACITY = {"fob2": 5.36 * 60, "fob3": 6.0 * 60}  # width (m) times 60 passengers per metre per minute


def draw_route(u):
    """Inverse CDF of the route shares."""
    total = 0.0
    for route, share in zip(ROUTES, SHARES):
        total += share
        if u < total:
            return route
    return ROUTES[-1]


def waypoints(entrance, entering, route):
    """Place ids in walking order: entrance, concourse, then PF1, or the FOB's foot, mid-point, top
    on PF2, and the landing. Leaving passengers walk it in reverse."""
    path = [f"ent_{entrance}", f"con_{entrance}"]
    path += [f"pf1_{entrance}"] if route == "pf1" else [f"foot_{route}", f"mid_{route}", f"top_{route}", f"land_{route}"]
    return path if entering else path[::-1]


def floor():
    sp = Space(speed=78.0)  # 1.3 m/s in metres a minute
    for e, y in ENTRANCES.items():
        sp.point(f"ent_{e}", 4, y)
        sp.point(f"con_{e}", 12, y)
        sp.point(f"pf1_{e}", 24, y)
    for f, y in FOBS.items():
        sp.point(f"foot_{f}", 12, y)
        sp.point(f"mid_{f}", 36, y)
        sp.point(f"top_{f}", 48, y)
        sp.point(f"land_{f}", 48, y + 6)
    return sp


class Passenger(Agent):
    entrance = param("naval")
    entering = param(True)
    route = param("pf1")
    speed = param(78.0)
    path = var([], traced=False)
    leg = var(0, traced=False)

    def on_startup(self):
        self.path = waypoints(self.entrance, self.entering, self.route)
        self.leg = 1
        self.move_to(self.path[1])

    def on_arrival(self):
        here = self.path[self.leg]
        if here.startswith("mid_"):
            self.main.crossed(self.route)
        if self.leg == len(self.path) - 1:
            self.main.passengers.remove(self)
        else:
            self.leg += 1
            self.move_to(self.path[self.leg])


def arrive(main, entrance, entering):
    route = draw_route(main.rng.random())
    if route == "pf1":
        main.direct_pf1 += 1
    start = waypoints(entrance, entering, route)[0]  # the street entrance, or the platform for those leaving
    main.passengers.add(entrance=entrance, entering=entering, route=route, at=start)


def crossed(main, fob):
    if fob == "fob2":
        main.fob2 += 1
        main.fob2_minute += 1
        main.fob2_mean_util = 100 * main.fob2 / (main.horizon * CAPACITY["fob2"])
    else:
        main.fob3 += 1
        main.fob3_minute += 1
        main.fob3_mean_util = 100 * main.fob3 / (main.horizon * CAPACITY["fob3"])


def minute(main):
    """Each minute's utilization of each FOB, into its var and its Histogram Data, then a new minute."""
    main.fob2_util = 100 * main.fob2_minute / CAPACITY["fob2"]
    main.fob3_util = 100 * main.fob3_minute / CAPACITY["fob3"]
    main.fob2_util_hist.add(main.fob2_util)
    main.fob3_util_hist.add(main.fob3_util)
    main.fob2_minute = 0
    main.fob3_minute = 0


def make(multiplier=1.0, seed=1001):
    m = Model(seed=seed)
    m.space = floor()
    m.param("multiplier", multiplier)
    m.param("horizon", 60.0)  # minutes the mean utilization is over: the run's length
    for name in ("fob2", "fob3", "direct_pf1", "fob2_mean_util", "fob3_mean_util", "fob2_util", "fob3_util"):
        m.var(name, 0)
    m.var("fob2_minute", 0, traced=False)
    m.var("fob3_minute", 0, traced=False)
    m.function(arrive)
    m.function(crossed)
    m.function(minute)
    m.population("passengers", Passenger)
    m.histogram_data("fob2_util_hist", bins=10)  # each minute's utilization, as the AnyLogic model's Histogram Data
    m.histogram_data("fob3_util_hist", bins=10)
    for (e, entering), rate in RATES.items():
        m.event(f"{e}_{'in' if entering else 'out'}", lambda main, e=e, entering=entering: main.arrive(e, entering),
                rate=lambda main, rate=rate: rate * main.multiplier)
    m.event("minute_tick", lambda main: main.minute(), every=1.0, first=1.0)
    # the file's charts (presentation: in the header, drawn by the replay"s Dashboard and the report)
    m.chart("utilization", "time_plot", [
        {"title": "FOB 2", "source": ["var", "fob2_util"], "color": "#1f77b4"},
        {"title": "FOB 3", "source": ["var", "fob3_util"], "color": "#ff7f0e"},
    ], title="FOB utilization each minute (%)", x=0, y=0, w=480, h=260, legend=True)
    m.chart("utilization_histogram", "histogram", [
        {"title": "FOB 2", "source": ["data", "fob2_util_hist"], "color": "#1f77b4"},
        {"title": "FOB 3", "source": ["data", "fob3_util_hist"], "color": "#ff7f0e"},
    ], title="Minute utilization (%)", x=500, y=0, w=480, h=260, legend=True)
    m.run_defaults = {"until": 60, "replications": 30}
    return m


def scenarios(inputs, seed):
    """The experiment factory: `vz.experiments.run_experiment(scenarios, recipe)`."""
    return make(inputs["multiplier"], seed)


model = make()
