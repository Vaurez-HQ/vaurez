import { useEffect, useState } from 'react'
import { getEntity, type AgentHistory } from './api'

const f = (x: number | null | undefined) => (x == null ? '' : +x.toFixed(2)) // two decimals so the table fits the side panel
const v = (x: any) => (typeof x === 'number' ? +x.toFixed(4) : JSON.stringify(x))

interface Step { block: string; in: number; out: number | null; waited: number; outcome: string }

// Each statechart's state at the playhead (null before the agent was made) and its changes up to it.
export function chartsAt(charts: Record<string, [number, string][]> | undefined, t: number) {
  return Object.entries(charts ?? {}).map(([chart, steps]) => {
    const changes = steps.filter(([ct]) => ct <= t)
    return { chart, now: changes.length ? changes[changes.length - 1][1] : null, changes }
  })
}

// An agent: its type and population, its values when made (params and traced vars), and each
// change of a var up to the playhead.
function Agent({ a, t }: { a: AgentHistory; t: number }) {
  const now = { ...a.attrs }
  for (const [ct, name, value] of a.changes) if (ct <= t) now[name] = value
  const changes = a.changes.filter(([ct]) => ct <= t)
  const charts = chartsAt(a.charts, t)
  return (
    <>
      <p className="agent-meta">
        {a.population}, made at {f(a.created)}{a.removed != null ? `, removed at ${f(a.removed)}` : ''}; {a.walks} walk{a.walks === 1 ? '' : 's'}
      </p>
      {charts.map(({ chart, now, changes: steps }) => (
        <table key={chart} className="agent-chart" data-chart={chart}>
          <thead><tr><th>t</th><th>{chart}: {now ?? ''}</th></tr></thead>
          <tbody>{steps.map(([ct, st], i) => <tr key={i}><td>{f(ct)}</td><td>{st}</td></tr>)}</tbody>
        </table>
      ))}
      {Object.keys(now).length > 0 && (
        <table>
          <thead><tr><th>name</th><th>at start</th><th>now</th></tr></thead>
          <tbody>
            {Object.keys(now).sort().map((k) => <tr key={k}><td>{k}</td><td>{v(a.attrs[k])}</td><td>{v(now[k])}</td></tr>)}
          </tbody>
        </table>
      )}
      {changes.length > 0 && (
        <table>
          <thead><tr><th>t</th><th>var</th><th>value</th></tr></thead>
          <tbody>{changes.map(([ct, name, value], i) => <tr key={i}><td>{f(ct)}</td><td>{name}</td><td>{v(value)}</td></tr>)}</tbody>
        </table>
      )}
    </>
  )
}

export function EntityPanel({ rep, eid, t = Infinity, onClose }: { rep: number; eid: number; t?: number; onClose: () => void }) {
  const [rows, setRows] = useState<Step[] | null>(null)
  const [agent, setAgent] = useState<AgentHistory | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    setRows(null)
    setAgent(null)
    setErr(null)
    getEntity(rep, eid).then((r) => { if (live) { setRows(r.journey); setAgent(r.agent) } }, (e: Error) => live && setErr(e.message))
    return () => { live = false }
  }, [rep, eid])
  return (
    <div className="drawer">
      <div className="drawer-head">
        <h3>{agent ? `${agent.type} ${eid}` : `Entity ${eid}`}</h3>
        <button onClick={onClose}>Close</button>
      </div>
      {err && <div className="err">{err}</div>}
      {agent && <Agent a={agent} t={t} />}
      {rows && !agent && (
        <table>
          <thead><tr><th>block</th><th>in</th><th>out</th><th>waited</th><th>outcome</th></tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}><td>{r.block}</td><td>{f(r.in)}</td><td>{f(r.out)}</td><td>{f(r.waited)}</td><td>{r.outcome}</td></tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
