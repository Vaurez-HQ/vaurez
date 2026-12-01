"""Part D: determinism across processes with different PYTHONHASHSEED. Ledger: docs/adversarial/findings.md."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MODELS = sorted((ROOT / "examples" / "dogfood").glob("*.py"))


def run_in(hashseed, model, out, until):
    env = {**os.environ, "PYTHONHASHSEED": str(hashseed)}
    cli = "import sys; from vz.cli import main; main(sys.argv[1:])"
    subprocess.run([sys.executable, "-c", cli, "run", str(model), "--until", str(until), "--reps", "2", "--out", str(out)],
                   env=env, check=True, capture_output=True)
    return out.read_bytes()


@pytest.mark.parametrize("model", MODELS, ids=[p.stem for p in MODELS])
def test_engine_traces_ignore_hash_seed(model, tmp_path):
    assert run_in(0, model, tmp_path / "a.jsonl", 500) == run_in(4242, model, tmp_path / "b.jsonl", 500)


USER_SET = '''
from vz import Model
from vz.blocks import Source, SelectOutput, Sink
model = Model()
NAMES = {"alpha", "beta", "gamma", "delta"}
s = model.add(Source("s", 1, limit=20))
so = model.add(SelectOutput("so", choose=lambda e, b: ["alpha", "beta"].count(list(NAMES)[e.id % 4]), n=2))
model.connect(s.out, so.inp)
model.connect(so.outs[0], model.add(Sink("k0")).inp)
model.connect(so.outs[1], model.add(Sink("k1")).inp)
'''


def test_user_set_iteration_depends_on_hash_seed(tmp_path):
    """Documented pitfall (D18): iterating a set of strings in a callback is the user's nondeterminism."""
    f = tmp_path / "userset.py"
    f.write_text(USER_SET)
    assert run_in(0, f, tmp_path / "a.jsonl", 50) != run_in(4242, f, tmp_path / "b.jsonl", 50)
