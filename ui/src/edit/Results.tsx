// The Results tab (charts and data, stage 3): the last run's Dashboard at its end, any replication,
// with the report one click away. A run with no charts opens on the report, as before.
import { useEffect, useState } from 'react'
import { getMeta, getState } from '../api'
import { Dashboard } from '../Dashboard.tsx'
import { applyRow, type State } from '../replay'

export function Results({ run }: { run: number }) {
  const [meta, setMeta] = useState<{ graph: any; reps: number[]; end: number } | null>(null)
  const [view, setView] = useState<'dash' | 'report'>('report')
  const [rep, setRep] = useState(0)
  const [state, setState] = useState<State | null>(null)
  useEffect(() => {
    getMeta().then((m) => {
      setMeta({ graph: m.meta.graph, reps: m.reps, end: m.end })
      setRep(m.reps[0] ?? 0)
      if (m.meta.graph.charts?.length) setView('dash')
    }, () => {})
  }, [run])
  useEffect(() => {
    if (!meta) return
    let live = true
    setState(null)
    getState(rep, meta.end).then(({ state: s, rows }) => {
      for (const r of rows) applyRow(s, r)
      if (live) setState(s)
    }, () => {})
    return () => { live = false }
  }, [meta, rep])
  const charts = (meta?.graph.charts?.length ?? 0) > 0
  return (
    <div className="tab results">
      <div className="bar results-bar">
        <span className="tabs">
          <button className={view === 'dash' ? 'on' : ''} disabled={!charts} title={charts ? undefined : 'the model has no charts'} onClick={() => setView('dash')}>Dashboard</button>
          <button className={view === 'report' ? 'on' : ''} onClick={() => setView('report')}>Report</button>
        </span>
        {view === 'dash' && meta && meta.reps.length > 1 && (
          <select aria-label="replication" value={rep} onChange={(e) => setRep(+e.target.value)}>
            {meta.reps.map((r, i) => <option key={r} value={r}>Run {i + 1} of {meta.reps.length}</option>)}
          </select>
        )}
        {view === 'dash' && meta && <span className="muted small">at the end of the run, t = {+meta.end.toFixed(2)}</span>}
      </div>
      {view === 'report'
        ? <iframe className="results-body" src={`/api/run/report?run=${run}`} title="Results" />
        : <div className="results-body results-dash">{meta && <Dashboard graph={meta.graph} rep={rep} end={meta.end} t={meta.end} state={state} />}</div>}
    </div>
  )
}
