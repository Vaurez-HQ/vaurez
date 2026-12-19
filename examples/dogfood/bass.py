"""Bass diffusion as a statechart: each person is Potential or Adopter. Advertising turns a
potential adopter at rate p; an adopter contacts a random person at rate c, and a potential
adopter told "buy" adopts with probability f (so q = c f). Time is in days.
The numbers are the AnyLogic lab model's (N 5000, p 0.1, c 1, f 0.1). The Output half_adoption is the
day the N/2th person adopted. EXPECTED and results are in
docs/dogfood/bass.md, the acceptance run in bench/bass.py."""
from vz import Agent, Model, state, statechart, transition
from vz.space import Space

COLS = 100  # people stand on a grid this many wide, one metre apart, so the replay shows them


class Person(Agent):
    adoption = statechart(initial="Potential", states=[
        state("Potential", fill="#8ab4f8"),
        state("Adopter", on_enter=lambda self: self.main.count_adopter(), fill="#f28b82"),
    ], transitions=[
        transition("Potential", "Adopter", rate=lambda self: self.main.p, name="ad"),
        transition("Potential", "Adopter", message="buy", guard=lambda self: self.rng.random() < self.main.f,
                   name="word_of_mouth"),
        transition("Adopter", "Adopter", internal=True, rate=lambda self: self.main.c,
                   action=lambda self: self.send("buy", self.population.random()), name="contact"),
    ])


def count_adopter(main):
    main.adopters += 1
    if main.adopters == len(main.people) // 2: main.half_at = main.now  # the half adoption time, for the Output


def make(n=5000, p=0.1, c=1.0, f=0.1, seed=1):
    m = Model(seed=seed)
    m.param("p", p)  # advertising, per day
    m.param("c", c)  # contacts per adopter per day
    m.param("f", f)  # the chance a contact adopts
    m.var("adopters", 0)
    m.var("half_at", None, traced=False)
    m.function(count_adopter)
    m.space = Space(width=COLS, height=-(-n // COLS))
    # by index, not drawn: the replication's random numbers all go to adoption, as without a floor
    m.population("people", Person, size=n, init={"at": lambda i: (i % COLS + 0.5, i // COLS + 0.5)})
    m.output("half_adoption", value=lambda main: main.half_at)  # days until half the people had adopted
    # the file's charts (presentation: in the header, drawn by the replay"s Dashboard and the report)
    m.chart("adoption", "time_stack", [
        {"title": "Potential", "source": ["population", "people", "adoption.Potential"], "color": "#8ab4f8"},
        {"title": "Adopter", "source": ["population", "people", "adoption.Adopter"], "color": "#f28b82"},
    ], title="Potential and Adopter", x=0, y=0, w=480, h=260, legend=True)
    m.run_defaults = {"until": 40, "replications": 30}
    return m


model = make()
