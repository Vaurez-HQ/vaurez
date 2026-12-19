"""The populations table in vz run and the Populations section of the report (agent layer, stage 2)."""
import pytest

from vz import Agent, Model, param
from vz.cli import main
from vz.report import build_report
from vz.space import Space


class Walker(Agent):
    life = param(3.0)

    def on_startup(self):
        self.move_to((5.0, 5.0))  # a point: a move row whose `to` is an object
        self.after(self.life, self.main.walkers.remove, self)


def model():
    m = Model(seed=2)
    sp = m.space = Space()
    sp.point("door", 0, 0)
    m.population("walkers", Walker)
    m.event("arrive", lambda main: main.walkers.add(at="door"), rate=1.0)
    return m


@pytest.fixture
def model_file(tmp_path):
    path = tmp_path / "walkers.py"
    path.write_text("import sys\nsys.path.insert(0, %r)\nfrom test_population_report import model\nmodel = model()\n"
                    % str(__import__("pathlib").Path(__file__).parent))
    return path


def test_vz_run_prints_a_populations_table(model_file, capsys):
    main(["run", str(model_file), "--until", "50", "--reps", "2"])
    text = capsys.readouterr().out
    assert "populations" in text
    row = next(line for line in text.splitlines() if line.startswith("│ walkers"))
    for metric in ("created", "mean_size", "max_size", "mean_time_alive"):
        assert metric in text
    assert row.count("±") >= 3


def test_the_report_has_a_populations_section_with_a_size_chart():
    html = build_report(model().run(until=50, replications=2).trace)
    assert '<section id="populations">' in html
    section = html.split('<section id="populations">')[1].split("</section>")[0]
    assert "walkers" in section and "mean_size" in section and "Population walkers" in section


def test_the_walking_section_counts_move_blocks_only():
    # an agent's walk to a point once crashed the route table (unhashable `to`)
    from vz.blocks import Move, Sink, Source
    m = model()
    src = m.add(Source("src", 2.0, place="door"))
    m.space.point("desk", 3, 4)
    m.space.path("door", "desk")
    walk, sink = m.add(Move("walk", to="desk")), m.add(Sink("sink"))
    m.connect(src.out, walk.inp)
    m.connect(walk.out, sink.inp)
    html = build_report(m.run(until=30).trace)
    walking = html.split('<section id="walking">')[1].split("</section>")[0]
    assert "door" in walking and "(5, 5)" not in walking
