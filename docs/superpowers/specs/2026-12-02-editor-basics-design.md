# Editor basics (round 1 of the gap audit)

Date: 2026-12-02. Source: `docs/canvas/editor-gaps.md`, round 1: F1 to F9, F12, C1, C2, C5, C10, C13, P1, S1, S2, S3, S7, R5. Harshit said "do the round 1"; every choice below is my call unless marked.

## Why

The editor opens one file per server start and cannot make, open, rename, or protect a file. That is below the bar of any desktop app, and it comes before 2D.

## The folder rule

`vz edit` serves one **working folder**. Every file the screen reads or writes is a `.vz.json` inside it, named by a path relative to it.

- `vz edit` (no path): the folder is the current directory; the start screen shows.
- `vz edit FOLDER`: that folder; the start screen shows.
- `vz edit FILE`: the folder is the file's parent; the editor opens on the file (made on first save if missing, as today).
- A name is refused (400) unless, after resolving symlinks, it is inside the folder, ends in `.vz.json`, and has no part starting with a dot. The server never lists, reads, writes, or renames anything else.

Rejected: a free path box (the page could reach the whole disk); the browser's own file picker (no path, so no save in place and no `vz run`).

## Server (`src/vz/serve/edit.py`, `src/vz/cli.py`)

`create_app(root: Path, static_dir, host=None)`. The file in play is named by each request, so two browser tabs can hold two files.

| route | does |
|---|---|
| `GET /api/files` | `{"root": str, "files": [{"file", "name", "modified"}]}`: every `.vz.json` under the folder (recursive, dot folders and `node_modules` skipped, at most 500, newest first). `name` is the document's `name` when cheap to read, else the file stem |
| `GET /api/model?file=F` | as today plus `file`; a missing file gives the empty model with `stamp: null` |
| `PUT /api/model?file=F` | body `{doc, stamp, force, create}`. `create: true` refuses (409) when the file exists: this is New and Save as. Otherwise today's stale-stamp rule. Makes parent folders inside the root |
| `GET /api/stamp?file=F` | `{"stamp": str or null}`: the cheap "did it change on disk" question |
| `POST /api/rename` | `{from, to}`: 404 if `from` is missing, 409 if `to` exists; returns `{file, stamp}` |
| `POST /api/check`, `/api/preview`, `/api/run*` | unchanged. One run at a time for the server |

`modelfile.describe()` gains `"about": {type: {"group": str, "text": str}}` for every catalog type: groups `Flow`, `Resources`, `Batching`, `Control`, `Custom`; one plain line each. Python owns the words, as it owns the fields.

`vz serve` is untouched. The page tells the two servers apart by asking `GET /api/files`.

## Screen

The file in play is in the URL: `/?file=sub/shop.vz.json`. No `file`: the start screen. Back, forward, and reload work.

**Start screen (F3, F4).** The folder path, a New model button, the folder's files (name, path, modified), and Recent (the last 8 opened here, from local storage, missing ones dropped). Examples as copies is round 2 (F10).

**File menu in the top bar (F1, F2, F5).** New, Open (goes to the start screen), Save, Save as, Rename, Download trace, Download report (F12, enabled after a run). New and Save as ask for a name, add `.vz.json` when missing, and write the file at once, so a model always has a file. Leaving a file with unsaved edits asks first.

**Auto save (F6).** A toggle in the top bar, off by default, remembered. On: a save 1 s after the last edit. A stale file stops it and shows the existing Overwrite or Load prompt. A document with problems is still saved: a save keeps work, it does not bless it.

**Drafts (F7).** While there are unsaved edits, the document and the stamp it was based on go to local storage (`vz-draft:<root>:<file>`), at most 1 s behind. A save or a discard clears it. On open, a draft that differs from the file on disk shows a bar: Restore or Discard. Restore puts the draft in as one undoable edit.

**Changed on disk (F8).** When the window gets focus or becomes visible, ask `/api/stamp`. Changed and no unsaved edits: load it and say so. Changed with unsaved edits: the Overwrite or Load prompt.
`ponytail:` no file watcher; focus is when a person comes back from another program. A watcher if someone edits the JSON side by side.

**Tab title (F9).** `shop.vz.json` and a leading `*` when unsaved.

**Preferences (S3).** One local storage key `vz-prefs`: auto save, recent files, closed palette groups.

**Canvas (C1, C2, C5, C10, C13, S1).**
- Right-click menu. Block or pool: Duplicate, Copy, Cut, Delete. Connection: Delete. Empty canvas: Paste here, Select all, Tidy layout. Escape or a click elsewhere closes it.
- Tidy layout: the existing auto layout on demand, one undoable edit, then fit.
- Ctrl+A selects all; Ctrl+X cuts. Neither fires in a text box.
- `?` (outside a text box) and a `?` button open the shortcut list.
- An empty canvas shows three lines: drag a block from the left, connect ports, press Run.

**Palette (P1).** Grouped by `about.group`, groups fold, each chip shows its one-line text as a tooltip and under the name, and a search box filters by name and text.

**Crash (S2).** An error boundary around the editor: the message, Reload, and Download the document as it was. The draft in local storage already holds the edits.

**Replay layout (R5).** In `vz edit`, the Replay tab places blocks where the editor has them (the document that was run). Blocks with no position, and `vz serve`, keep the automatic layout.

## Browser tests (S7)

`@playwright/test` as a dev dependency of `ui/`, `npm --prefix ui run e2e`, not part of `npm test` or pytest. The suite starts `vz edit` on a temp folder and covers: start screen to new model; add two blocks, connect, save, reload; save as and rename; auto save; draft restore; run to Results and Replay; the right-click menu; the stale-file prompt.

## Not in this round

Everything in round 2 and later of the gap audit. No examples gallery, no minimap, no find, no resizable panels.

## Built (2026-12-02, branch `editor-basics`)

All of the above, by three implementers one after another and one whole-branch review. Differences from the text above, and calls made on the way:

- Moving between files is a page load. Leaving with unsaved edits asks, and the edits stay as a draft either way.
- Drafts are written on every edit, not on a timer. Editing past a draft on offer replaces it.
- A restored draft keeps the stamp it was made from, so saving it over a file that changed since asks first.
- Saves go one at a time. Auto save waits while any failed-save notice shows.
- A run belongs to the file it came from: `GET /api/run` carries `replay_of`, and another file does not show that run.
- `GET /api/model` carries `root`, so opening a file does not list the folder. The list looks into at most 2000 folders and returns at most 500 files.
- The canvas keys work only on the Edit tab. A right-click on an unselected block selects it.
- On the Replay tab, connections on the editor's positions are right-angle lines that can cross a block.
- A folder named like a model, a name under a file, and a name too long for the disk are refused with 400.

## Left open

- Renaming through a symlink inside the folder renames its target and leaves the link dangling.
- On a case-insensitive disk, `A.vz.json` and `a.vz.json` are one file with two drafts; a rename that only changes case is refused.
- Create and rename check, then write: a file made in that instant is replaced.
- Two browser tabs on one file: the second to save gets the stale-file prompt; drafts are shared and the last edit wins.
- Changed on disk is noticed on focus only (no watcher).
- While another file's run is going, this file's Run button shows that run's progress.
- The browser suite runs one test at a time and is not part of pytest or CI.
