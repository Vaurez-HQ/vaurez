import pytest

from vz.core.model import Model
from vz.invariants import check


@pytest.fixture(autouse=True)
def _check_every_trace(monkeypatch):
    """Every Model.run in every test has its trace checked against the invariants."""
    run = Model.run

    def checked(self, *a, **kw):
        result = run(self, *a, **kw)
        check(result.trace)
        return result

    monkeypatch.setattr(Model, "run", checked)
