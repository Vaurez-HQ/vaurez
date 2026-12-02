# Editor Basics Implementation Plan

**Goal:** the editor makes, opens, saves as, renames, auto saves, and recovers model files inside one working folder, and gains the basic canvas and palette comforts.

**Architecture:** the server serves a folder and every request names its file; the screen keeps the file in the URL. Python owns the facts (file list, palette words); TypeScript holds the screen. Preferences and drafts live in local storage.

**Spec:** `docs/superpowers/specs/2026-12-02-editor-basics-design.md` (read it first; it is the authority).

**Execution:** branch `editor-basics`. Three implementers one after another, then one whole-branch review.

## Global constraints

- No em or en dashes anywhere. No AI attribution in commits. Git author email harshit@hsbhandari.com.
- Lazy and minimal: no new dependency except `@playwright/test` (dev, task 3). `ponytail:` comment on each deliberate shortcut, naming its ceiling.
- The editor server runs no document code (`compile` only). A value the editor does not understand is never rewritten.
- `vz serve`, `vz run`, and every trace stay as they are. `uv run pytest -q` and `npm --prefix ui run test` stay green.
- Do not create subagents or extra review runs.
- Do not push. Commit on `editor-basics` only.
- Port 8766 is in use by another server. Use 8770 and up for hand checks.

## Review focus

1. A file name that escapes the folder (`../x.vz.json`, an absolute path, a symlink out, `.git/x.vz.json`, a name not ending `.vz.json`): 400 on every route, nothing touched.
2. Save as or New onto a file that exists: 409, the file unchanged.
3. Auto save meeting a file changed on disk: it stops, nothing overwritten, the prompt shows.
4. A draft for a file that has since changed on disk, or a draft that is not valid JSON: no crash, the choice is offered or the draft dropped.
5. Leaving a file (Open, New, back button, another recent file) with unsaved edits: asked first, nothing lost silently.

---

### Task 1: the folder server

**Files:** `src/vz/serve/edit.py`, `src/vz/cli.py`, `src/vz/modelfile.py`, `tests/serve/test_edit.py`, `tests/serve/test_run.py`, `tests/modelfile/test_describe.py`; the smallest UI change that keeps the editor working (`ui/src/edit/api.ts`, `ui/src/main.tsx`, `ui/src/edit/Editor.tsx`): read `file` from the URL, pass it on every call, and with no `file` show a bare list of links from `/api/files`.

**Produces:**
- `edit.inside(root: Path, file: str) -> Path`: the resolved path, or `HTTPException(400)` per the folder rule.
- `edit.files(root) -> list[dict]`, and the routes in the spec's table.
- `create_app(root, static_dir, host=None)`.
- `vz edit [PATH]`: no path, a folder, or a file, per the spec. With `--open` on a file the browser opens `/?file=NAME`.
- `describe()["about"]`.

**Tests (pytest):** review focus 1 as one parametrized test over every route that takes a name; the list (nested file found, dot folder and non-model files skipped, newest first); open a missing file; `create` on an existing file is 409 and leaves it; `create` in a new subfolder; rename happy path, missing source 404, existing target 409 with both files unchanged; stamp before and after an outside write; two files saved in turn do not cross; `vz edit` on a folder and with no path; `about` covers exactly the catalog types.

### Task 2: files on the screen

**Files:** `ui/src/edit/` (new `Start.tsx`, `prefs.ts`, `prefs.test.ts`; `Editor.tsx`, `api.ts`), `ui/src/main.tsx`, `ui/src/index.css`.

**Produces:** the start screen, the File menu, auto save, drafts, changed on disk, the tab title, preferences, the error boundary, and the two download entries, all per the spec.

- `prefs.ts`: `load()`, `save(prefs)`, `recent(prefs, root, file)`, `draftKey(root, file)`, `readDraft`, `writeDraft`, `clearDraft`; every read survives missing, corrupt, or full local storage.
- `fileName(input: string) -> string | null`: trims, adds `.vz.json`, refuses empty, `..`, a leading `/`, and a dot part (the server stays the authority).

**Tests (vitest):** `prefs.test.ts` for the functions above, including corrupt storage and review focus 4. Hand check in a browser with `playwright-cli`: each row of review focus 2 to 5.

### Task 3: canvas, palette, replay layout, browser tests

**Files:** `ui/src/edit/Canvas.tsx`, `Editor.tsx`, new `Menu.tsx`, `Palette.tsx`; `ui/src/layout.ts`, `Flowchart.tsx`, `App.tsx` for the replay positions; `ui/e2e/*.spec.ts`, `ui/playwright.config.ts`, `ui/package.json`.

**Produces:** the right-click menu, Tidy layout, Ctrl+A, Ctrl+X, the shortcut list, the empty-canvas lines, the grouped searchable palette, the Replay tab on the editor's positions, and the Playwright suite listed in the spec (`npm --prefix ui run e2e`; the config builds nothing and starts `uv run vz edit` on a temp folder itself).

**Tests:** vitest for any new pure function (palette filter, layout with given positions); the e2e suite green.

### After the tasks

Whole-branch review against the spec and the review focus, one fix wave, then README, AGENTS.md, the gap audit rows marked, the spec's "Built" section, and BUILD-LOG.
