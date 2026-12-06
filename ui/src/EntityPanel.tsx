import { useEffect, useState } from 'react'
import { getJourney } from './api'

const f = (x: number | null | undefined) => (x == null ? '' : +x.toFixed(2)) // two decimals so the table fits the side panel

interface Step { block: string; in: number; out: number | null; waited: number; outcome: string }

export function EntityPanel({ rep, eid, onClose }: { rep: number; eid: number; onClose: () => void }) {
  const [rows, setRows] = useState<Step[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    setRows(null)
    setErr(null)
    getJourney(rep, eid).then((j) => live && setRows(j), (e: Error) => live && setErr(e.message))
    return () => { live = false }
  }, [rep, eid])
  return (
    <div className="drawer">
      <div className="drawer-head">
        <h3>Entity {eid}</h3>
        <button onClick={onClose}>Close</button>
      </div>
      {err && <div className="err">{err}</div>}
      {rows && (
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
