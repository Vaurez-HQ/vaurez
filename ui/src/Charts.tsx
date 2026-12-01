import { useEffect, useRef, useState } from 'react'
import uPlot from 'uplot'
import 'uplot/dist/uPlot.min.css'
import { getSeries } from './api'
import { liveValues, upToLive, type Series } from './charts.ts'
import type { State } from './replay'

interface Group { title: string; names: string[]; series: Series }

const COLORS = ['#2563eb', '#dc2626', '#16a34a', '#d97706', '#7c3aed', '#0891b2', '#db2777', '#65a30d']

function toGroup(title: string, o: Record<string, number[]> | undefined, t: number[]): Group | null {
  const names = Object.keys(o ?? {})
  return names.length ? { title, names, series: { t, y: names.map((n) => o![n]) } } : null
}

function Plot({ g, t, end, state }: { g: Group; t: number; end: number; state: State | null }) {
  const host = useRef<HTMLDivElement>(null)
  const plot = useRef<uPlot | null>(null)
  const cur = useRef(t)
  useEffect(() => {
    const el = host.current!
    const u = new uPlot(
      {
        width: el.clientWidth || 360,
        height: 130,
        legend: { show: false },
        cursor: { show: false },
        scales: { x: { time: false, range: () => [0, end] } },
        series: [{}, ...g.names.map((label, i) => ({ label, stroke: COLORS[i % COLORS.length], width: 1.5 }))],
        hooks: {
          // Playhead cursor line.
          draw: [(u) => {
            const x = Math.round(u.valToPos(cur.current, 'x', true))
            const { top, height } = u.bbox
            u.ctx.save()
            u.ctx.strokeStyle = '#111'
            u.ctx.beginPath()
            u.ctx.moveTo(x, top)
            u.ctx.lineTo(x, top + height)
            u.ctx.stroke()
            u.ctx.restore()
          }],
        },
      },
      [[], ...g.names.map(() => [])] as uPlot.AlignedData,
      el,
    )
    plot.current = u
    return () => u.destroy()
  }, [g, end])
  useEffect(() => {
    cur.current = t
    const s = upToLive(g.series, t, state ? liveValues(g.title, g.names, state) : null)
    plot.current?.setData([s.t, ...s.y] as uPlot.AlignedData)
  }, [g, t, state])
  return (
    <div className="plot">
      <h4>{g.title}: {g.names.join(', ')}</h4>
      <div ref={host} />
    </div>
  )
}

// One fetch per rep for the whole run; drawn only up to the playhead.
export function Charts({ rep, end, t, state }: { rep: number; end: number; t: number; state: State | null }) {
  const [groups, setGroups] = useState<Group[]>([])
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    setGroups([])
    setErr(null)
    getSeries(rep, 0, end, 400).then(
      (s) => {
        if (!live) return
        setGroups([toGroup('Contents', s.contents, s.t), toGroup('Busy', s.busy, s.t), toGroup('Cumulative out', s.out, s.t)].filter((g): g is Group => g !== null))
      },
      (e: Error) => live && setErr(e.message),
    )
    return () => { live = false }
  }, [rep, end])
  return (
    <>
      {err && <div className="err">charts: {err}</div>}
      {groups.map((g) => <Plot key={g.title} g={g} t={t} end={end} state={state} />)}
    </>
  )
}
