# Replay UI: design pass notes

Collected from Harshit's look at the running UI, 2026-12-02. Each item becomes part of the design pass spec.

## Playback speed
- Speeds past 64x: 128x, 256x, 512x, 1024x.
- A "whole run in 60 s" option that sets the speed from the run length.

## Labels
- "rep 0 / 1" becomes "Run 1 of 2" with a one-line tooltip: same model, different random draws.

## Row fetching follows the speed
- The fetch size is not fixed. It covers a fixed stretch of wall time ahead of the playhead at the current speed: rows wanted = (rows per sim unit, measured from the rows already received) x speed x lookahead seconds (about 5 s).
- Clamp it (about 2,000 to 100,000 rows), so slow speeds stay light and fast speeds never starve. The low-water mark scales the same way.
- The server's per-pull cap (now 20,000) rises to match.
- Changing speed resizes the next fetch; nothing already buffered is thrown away.
