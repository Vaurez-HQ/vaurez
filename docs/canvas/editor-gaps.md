# Editor gaps: what a complete editor needs before 2D

Audit of `vz edit` on main, 2026-12-02, read from the code in `ui/src/edit/` and `src/vz/serve/edit.py`.

**Round 1 is built** (branch `editor-basics`, spec `docs/superpowers/specs/2026-12-02-editor-basics-design.md`): F1 to F9, F12, C1, C2, C5, C10, C13, P1, S1, S2, S3, S7, R5. Rounds 2 and later are open. The "Today" column below is the state before round 1.

Today the editor has: one file per server start, Save (button and Ctrl+S), undo and redo, copy, paste, duplicate, delete, drag and connect, a settings panel, a problems bar, Run with cancel, and the Replay and Results tabs.

## 1. Files (the app cannot manage its own files)

| # | Gap | Today |
|---|---|---|
| F1 | New model from the screen | only by starting `vz edit` on a path that does not exist |
| F2 | Open a file from the screen | the path is fixed when the server starts; opening another file means restarting it |
| F3 | `vz edit` with no path | an error; should open a start screen |
| F4 | Start screen: new, open, recent files, the examples | none |
| F5 | Save as, and rename the file | none |
| F6 | Auto save toggle | none; Save is manual only |
| F7 | Draft recovery after a crash or a closed tab | edits are lost; only a browser "leave page?" warning |
| F8 | Notice when the file changes on disk | found only when you press Save (409) |
| F9 | File name and unsaved mark in the browser tab title | not checked, likely missing |
| F10 | Open from the examples as a copy, so the originals stay clean | none |
| F11 | Export: the model as Python, the canvas as a picture | none |
| F12 | Download the trace and the report of a run | the routes exist, no button |

F2 and F5 need a decision: the server reads and writes paths the browser names. Proposed rule: one working folder (where `vz edit` started), files only inside it, a server-side file list instead of the browser's own file picker.

## 2. Canvas (basic comfort)

| # | Gap | Today |
|---|---|---|
| C1 | Right-click menu on a block, an edge, and the empty canvas | none |
| C2 | Tidy layout button | auto layout runs only for a file with no positions |
| C3 | Snap to grid, align, distribute | none |
| C4 | Minimap | none |
| C5 | Select all (Ctrl+A), box select hint | no Ctrl+A |
| C6 | Find a block by name (Ctrl+F), jump to it | none |
| C7 | Drag from a port to empty space to add and connect a block | none |
| C8 | Drop a block onto an edge to insert it | none |
| C9 | Port names shown on the block or edge | only a hover tooltip |
| C10 | Cut (Ctrl+X) | copy, paste, and duplicate only |
| C11 | Notes on the canvas (text boxes) | one `notes` string in the model panel |
| C12 | Block icon and colour per type | plain boxes |
| C13 | A shortcut list (the `?` key) | none |
| C14 | Undo history survives a reload | lost |

## 3. Palette and settings panel

| # | Gap | Today |
|---|---|---|
| P1 | Palette grouped (flow, resources, batching, custom) with a one-line description each and a search box | a flat list of type names |
| P2 | Human field labels and help text | Python names, no help |
| P3 | Display name for a block, apart from its id | ids are Python identifiers; `Pack Station 1` is not allowed |
| P4 | A real code editor (highlighting, indent) | a plain text box |
| P5 | Resizable and collapsible side panels | fixed widths |
| P6 | Time unit shown beside every time field | no units (map unknown 8) |
| P7 | Entity attributes with random values, no code | needs a Python factory (map unknown 3) |

## 4. Run and results

| # | Gap | Today |
|---|---|---|
| R1 | Results as a native screen | the HTML report in a frame |
| R2 | Click a block on the canvas after a run to see its numbers | none |
| R3 | Run history, and comparing two runs | only the last run is kept |
| R4 | Progress inside a replication | per replication only |
| R5 | Replay uses the editor's layout | lays the flowchart out again |
| R6 | Parameter sweep or experiment | none |
| R7 | The trust prompt remembered per file across sessions | per browser session |

## 5. App shell

| # | Gap | Today |
|---|---|---|
| S1 | Empty-canvas guidance for a new model | a blank canvas |
| S2 | Error boundary: a crash shows a message and keeps the document | a white screen |
| S3 | Remembered preferences (auto save, panel sizes, last file) | none |
| S4 | Dark theme | none |
| S5 | Keyboard reach and labels for screen readers | not checked |
| S6 | Help link and the version shown | none |
| S7 | Browser tests in the repo | none; the hand checks were thrown away |

## Proposed cut

**Round 1, the app basics (must, before anything else):** F1 to F9, F12, C1, C2, C5, C10, C13, P1, S1, S2, S3, S7, R5.

**Round 2, comfort:** C3, C4, C6, C7, C8, C9, C12, C14, F10, P2, P3, P5, R2, R7.

**Later, own phases:** F11, C11, P4, P6, P7, R1, R3, R4, R6, S4, S5, S6.
