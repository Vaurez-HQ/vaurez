import pytest

from vz.cli import load_model

# until chosen so each 2-rep trace has over 20k rows
_CASES = {
    "clinic": ("examples/clinic.py", 10000),
    "assembly": ("examples/assembly.py", 2000),
    "hospital": ("examples/dogfood/hospital_ed.py", 6000),
}


def _trace(name):
    path, until = _CASES[name]
    table = load_model(path).run(until=until, replications=2).trace
    assert table.num_rows > 20_000
    return table


@pytest.fixture(scope="session")
def clinic():
    return _trace("clinic")


@pytest.fixture(scope="session")
def assembly():
    return _trace("assembly")


@pytest.fixture(scope="session")
def hospital():
    return _trace("hospital")
