import { useState } from 'react'

export const SPEEDS = [0.25, 0.5, 1, 2, 4, 8, 16, 32, 64]

export function Controls({ playing, speed, t, end, reps, rep, onPlay, onSpeed, onSeek, onRep }: {
  playing: boolean; speed: number; t: number; end: number; reps: number[]; rep: number
  onPlay: () => void; onSpeed: (s: number) => void; onSeek: (t: number) => void; onRep: (r: number) => void
}) {
  const [preview, setPreview] = useState<number | null>(null) // set while dragging; seek only on release
  const commit = (v: number) => { setPreview(null); onSeek(v) }
  return (
    <div className="bar">
      <button onClick={onPlay}>{playing ? 'Pause' : 'Play'}</button>
      <select value={speed} onChange={(e) => onSpeed(+e.target.value)} title="sim units per second">
        {SPEEDS.map((s) => <option key={s} value={s}>{s}x</option>)}
      </select>
      <span>sim units per second</span>
      <span className="clock">t = {(preview ?? t).toFixed(2)}</span>
      <input
        type="range" min={0} max={end} step="any" value={preview ?? t}
        onChange={(e) => setPreview(+e.target.value)}
        onPointerUp={(e) => commit(+e.currentTarget.value)}
        onKeyUp={(e) => commit(+e.currentTarget.value)}
      />
      <label>rep <select value={rep} onChange={(e) => onRep(+e.target.value)}>{reps.map((r) => <option key={r} value={r}>{r}</option>)}</select></label>
    </div>
  )
}
