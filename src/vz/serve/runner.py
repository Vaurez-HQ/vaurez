"""One run of a model document, as its own process: `python -m vz.serve.runner DOC OUT`.
Builds the document, runs it, writes the trace to OUT, and reports on stdout, one JSON object per
line: {"rep", "reps"} as each replication starts, then one of {"done", "rows"}, {"problems"}, or
{"error", "node"}. The editor server starts this, reads the lines, and kills it to cancel.

`python -m vz.serve.runner --experiment RECIPE OUT` runs an experiment recipe as `vz experiment
RECIPE --out OUT` does, reporting {"cases", "reps"} once checked, {"case", "rep"} as each
replication starts, {"finished": case} after each case, then {"done"} or {"error"}."""
import contextlib
import json
import re
import sys
from pathlib import Path

from vz import experiments, modelfile
from vz.core import trace

DEFAULTS = {"until": 1000.0, "replications": 1, "warmup": 0.0}  # as `vz run`


def node_of(ex, ids) -> str | None:
    """The block or pool an error belongs to: the one the engine noted on it, else the id its
    message starts with (`door.out1 is not connected`)."""
    for text in (*getattr(ex, "__notes__", ()), str(ex)):
        m = re.search(r"raised in (?:block|pool) '([^']+)'", text) or re.match(r"(\w+)[.:]", text)
        if m and m.group(1) in ids:
            return m.group(1)
    return None


def experiment(recipe_path, out_path) -> int:
    out = sys.stdout

    def say(**message):
        print(json.dumps(message), file=out, flush=True)

    with contextlib.redirect_stdout(sys.stderr):
        try:
            model, spec = experiments.load_recipe(recipe_path)
            experiments.run_experiment(model, spec, out=out_path, start=lambda cases, reps: say(cases=cases, reps=reps),
                                       on_rep=lambda case, rep: say(case=case, rep=rep),
                                       progress=lambda case: say(finished=case["case"]))
        except experiments.ExperimentError as ex:  # the recipe, or a case, with where it went wrong
            say(error=str(ex))
            return 1
        except Exception as ex:
            say(error=f"{type(ex).__name__}: {ex}")
            return 1
        say(done=True)
    return 0


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if argv[:1] == ["--experiment"]:
        return experiment(*argv[1:])
    doc_path, out_path = argv
    out = sys.stdout

    def say(**message):
        print(json.dumps(message), file=out, flush=True)

    # What the model's own code prints must not land between the lines the server reads.
    with contextlib.redirect_stdout(sys.stderr):
        try:
            doc = modelfile.read(doc_path)
            model = modelfile.build(doc)
        except modelfile.ModelFileError as ex:
            say(problems=ex.problems)
            return 1
        run = {**DEFAULTS, **model.run_defaults}
        ids = {i.get("id") for key in ("blocks", "pools") for i in doc.get(key, [])}
        try:
            result = model.run(until=float(run["until"]), replications=run["replications"], warmup=float(run["warmup"]),
                               on_rep=lambda rep: say(rep=rep, reps=run["replications"]))
        except Exception as ex:  # anything the model's code or the engine raises is the run's answer
            say(error=f"{type(ex).__name__}: {ex}", node=node_of(ex, ids))
            return 1
        trace.write(result.trace, Path(out_path))
        say(done=True, rows=result.trace.num_rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
