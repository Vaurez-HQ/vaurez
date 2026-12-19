"""The floor's Chart shape may show a population's size or a data element (charts and data, stage 3)."""
from vz.space import chart, shapes_problems


def test_a_floor_chart_may_show_a_population_or_a_data_element():
    assert shapes_problems([chart(0, 0, 4, 2, population="passengers"), chart(0, 0, 4, 2, data="trend")], "shapes") == []
    bad = shapes_problems([{"kind": "chart", "x": 0, "y": 0, "w": 4, "h": 2, "of": {"agents": "p"}}], "shapes")
    assert bad == [("shapes[0].of", 'must name one of block, pool, out, var, population, data, as in {"pool": "doctors"}')]
