# Model file (3a): rulings and follow-ups

From the build of `docs/superpowers/plans/2026-12-02-model-file.md`, 2026-12-02. Five tasks, each reviewed, then a whole-branch review and one fix wave.

## Rulings made during the build (correct any)

| Ruling | Why | Cost if wrong |
|---|---|---|
| Number fields are type-checked by the static check; ranges are the constructor's job at build. `run` values are the exception and are range-checked statically | no constructor sees `run` | a block's range error shows at build, not while typing |
| Ports are looked up by name in a block's inputs and outputs, not by attribute | attributes cannot reach `out0..n`; these are the names in the trace header | none seen |
| A callable's text reaches the trace header only for callables the document itself made | otherwise one file's text leaks onto shared vz objects | a vz object named in a field shows as `module.name` |
| A bad model file exits `vz run` with status 1 | matches a bad `.py` model | a script checking for 2 sees 1 |
| Ids are Python identifiers; attr defaults are plain values or lists; duplicate keys, NaN, and Infinity are refused | tightening later would break files that exist | `Pack Station 1` as an id needs a label field |
| Any exception from a constructor is reported as a located problem, with its type | a located message beats a traceback for a file user | an engine bug can look like a file problem |
| Code is field-level only: a list mixing plain items and code is one code value | keeps the check simple | slightly more code text in some fields |
| Subagents ran without a model override until Harshit asked for Opus 5.5 | his standing rule | the first implementer ran on Fable |

## For the 3b (editor) spec: format additions, all backward compatible

- `code` as a list of lines. One escaped string cannot be read or diffed by hand. (Done in 3b slice 2.)
- A `notes` or description key. The dogfood EXPECTED numbers live only in the `.py` files. (Done in 3b slice 2.)
- Code for a var's initial value.
- `null` for Custom `process` (today a clock-only Custom needs `{"code": "None"}`). (Done in 3b slice 2.)
- A structured `path` on each problem (`["blocks", 2, "delay"]`), so the editor can map a problem to a field.
- Port information per block type in the catalog. Port names depend on settings (`n`, `inputs`, `timeout`).
- Catalog: declare the special shapes (`on_full` port, `release` pool list) and expose defaults. (Defaults and ports done in 3b slice 1: `modelfile.describe()`, `modelfile.ports()`. The special shapes are slice 2.)
- Positions for pools, if pools sit on the canvas. (Done in 3b slice 1: optional `x`, `y` on pools.)
- Infinity: a file cannot write it. Leave the field out, or use code.

## Small things left open

- `run.until` as a huge integer (`10**400`) passes the check and fails in the CLI with a raw OverflowError.
- A document's own `BaseException` subclass still escapes `build` (marked `ponytail:`).
- A constructor problem is located at the block, not the field.
- A reroute to a block that failed to build reports a second "no block" problem.
- An entity type named after a builtin (`int`, `list`) is not refused.
- `vz run X.VZ.JSON` (uppercase) is treated as Python.
- A SyntaxError raised at run time inside the code block is mislocated.
- The pair test does not catch a `.vz.json` with no `.py`.
- `modelfile.py` is near 550 lines; split the check from the build if it grows.
