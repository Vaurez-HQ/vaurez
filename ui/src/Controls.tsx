import { useState } from 'react'
import { Icon } from './look'

export const SPEEDS = [0.25, 0.5, 1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024]
const WHOLE_RUN_S = 60

// The speed that plays the whole run in a minute.
export const wholeRunSpeed = (end: number) => end / WHOLE_RUN_S

export function Controls({ playing, speed, t, end, reps, rep, onPlay, onSpeed, onSeek, onRep }: {
  playing: boolean; speed: number; t: number; end: number; reps: number[]; rep: number
  onPlay: () => void; onSpeed: (s: number) => void; onSeek: (t: number) => void; onRep: (r: number) => void
}) {
  const [preview, setPreview] = useState<number | null>(null) // set while dragging; seek only on release
  const commit = (v: number) => { setPreview(null); onSeek(v) }
  const whole = wholeRunSpeed(end)
  return (
    <div className="bar transport">
      <button className="play primary" onClick={onPlay}><Icon name={playing ? 'pause' : 'play'} />{playing ? 'Pause' : 'Play'}</button>
      <select value={speed} onChange={(e) => onSpeed(+e.target.value)} title="sim units per second">
        {SPEEDS.map((s) => <option key={s} value={s}>{s}x</option>)}
        {!SPEEDS.includes(whole) && <option value={whole}>whole run in {WHOLE_RUN_S} s</option>}
      </select>
      <span className="muted small">sim units per second</span>
      <span className="clock">t = {(preview ?? t).toFixed(2)} / {+end.toFixed(2)}</span>
      <input
        type="range" min={0} max={end} step="any" value={preview ?? t}
        onChange={(e) => setPreview(+e.target.value)}
        onPointerUp={(e) => commit(+e.currentTarget.value)}
        onKeyUp={(e) => commit(+e.currentTarget.value)}
      />
      <label title="Each run is the same model with different random draws.">
        <select value={rep} onChange={(e) => onRep(+e.target.value)}>
          {reps.map((r, i) => <option key={r} value={r}>Run {i + 1} of {reps.length}</option>)}
        </select>
      </label>
    </div>
  )
}
