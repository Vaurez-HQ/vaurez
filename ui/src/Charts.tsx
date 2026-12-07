import { useEffect, useRef, useState } from 'react'
import uPlot from 'uplot'
import 'uplot/dist/uPlot.min.css'
import { getSeries } from './api'
import { caption, charts, liveValues, upToLive, type Chart } from './charts.ts'
import type { State } from './replay'

const COLORS = ['#0e7a62', '#9ca4b0'] // --accent and --ink-4 of index.css

function Plot({ g, t, end, state }: { g: Chart; t: number; end: number; state: State | null }) {
  const host = useRef<HTMLDivElement>(null)
  const plot = useRef<uPlot | null>(null)
  const cur = useRef(t)
  useEffect(() => {
    const el = host.current!
    const u = new uPlot(
      {
        width: el.clientWidth || 360,
        height: 96,
        legend: { show: false },
        cursor: { show: false },
        scales: { x: { time: false, range: () => [0, end] } },
        // small axes, so the line gets the height
        axes: [{ size: 28 }, { size: 34 }].map((a) => ({ ...a, font: '10px system-ui', stroke: '#6b7482', grid: { stroke: '#e9ecf1', width: 1 }, ticks: { stroke: '#e1e4ea', width: 1 } })),
        series: [{}, ...g.labels.map((label, i) => ({ label, stroke: COLORS[i % COLORS.length], width: 1.5 }))],
        hooks: {
          // Playhead cursor line.
          draw: [(u) => {
            const x = Math.round(u.valToPos(cur.current, 'x', true))
            const { top, height } = u.bbox
            u.ctx.save()
            u.ctx.strokeStyle = '#161a21'
            u.ctx.beginPath()
            u.ctx.moveTo(x, top)
            u.ctx.lineTo(x, top + height)
            u.ctx.stroke()
            u.ctx.restore()
          }],
        },
      },
      [[], ...g.labels.map(() => [])] as uPlot.AlignedData,
      el,
    )
    plot.current = u
    return () => u.destroy()
  }, [g, end])
  useEffect(() => {
    cur.current = t
    const s = upToLive(g.series, t, state ? liveValues(g, state) : null)
    plot.current?.setData([s.t, ...s.y] as uPlot.AlignedData)
  }, [g, t, state])
  return (
    <div className="plot" data-chart={g.name}>
      <h4>{caption(g, state)}</h4>
      <div ref={host} />
    </div>
  )
}

// One small chart per pool, block, exit, and variable. One fetch per rep for the whole run; drawn only up to the playhead.
export function Charts({ rep, end, t, state }: { rep: number; end: number; t: number; state: State | null }) {
  const [groups, setGroups] = useState<Chart[]>([])
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    setGroups([])
    setErr(null)
    getSeries(rep, 0, end, 400).then(
      (s) => {
        if (!live) return
        setGroups(charts(s))
      },
      (e: Error) => live && setErr(e.message),
    )
    return () => { live = false }
  }, [rep, end])
  return (
    <>
      {err && <div className="err">charts: {err}</div>}
      {groups.map((g) => <Plot key={`${g.kind}:${g.name}`} g={g} t={t} end={end} state={state} />)}
    </>
  )
}
