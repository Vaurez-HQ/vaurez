import { useEffect, useRef, useState } from 'react'
import uPlot from 'uplot'
import 'uplot/dist/uPlot.min.css'
import { getSeries } from './api'
import { caption, charts, liveValues, stack, upToLive, type Chart } from './charts.ts'
import type { State } from './replay'

const COLORS = ['#0e7a62', '#9ca4b0'] // --accent and --ink-4 of index.css

function Plot({ g, t, end, state }: { g: Chart; t: number; end: number; state: State | null }) {
  const host = useRef<HTMLDivElement>(null)
  const plot = useRef<uPlot | null>(null)
  const cur = useRef(t)
  // A states chart is stacked: each band's top is a running sum, drawn top band first, each filled
  // to zero, so the bands below paint over the ones above.
  const stacked = g.kind === 'states'
  const order = g.labels.map((_, i) => (stacked ? g.labels.length - 1 - i : i))
  const color = (i: number) => g.colors?.[i] ?? COLORS[i % COLORS.length]
  useEffect(() => {
    const el = host.current!
    const u = new uPlot(
      {
        width: el.clientWidth || 360,
        height: 96,
        legend: { show: false },
        cursor: { show: false },
        // a stacked chart's bands stand on zero, so their heights read as counts
        scales: { x: { time: false, range: () => [0, end] }, ...(stacked ? { y: { range: (_u: uPlot, _lo: number, hi: number) => [0, Math.max(1, hi)] as uPlot.Range.MinMax } } : {}) },
        // small axes, so the line gets the height
        axes: [{ size: 28 }, { size: 34 }].map((a) => ({ ...a, font: '10px system-ui', stroke: '#6b7482', grid: { stroke: '#e9ecf1', width: 1 }, ticks: { stroke: '#e1e4ea', width: 1 } })),
        series: [{}, ...order.map((i) => ({ label: g.labels[i], stroke: color(i), width: stacked ? 1 : 1.5, ...(stacked ? { fill: color(i) } : {}) }))],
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
    const y = stacked && s.t.length ? stack(s.y) : s.y
    plot.current?.setData([s.t, ...order.map((i) => y[i])] as uPlot.AlignedData)
  }, [g, t, state])
  return (
    <div className="plot" data-chart={g.name} data-kind={g.kind}>
      <h4>{caption(g, state)}</h4>
      <div ref={host} />
      {stacked && <div className="plot-legend">{g.labels.map((l, i) => <span key={l}><i style={{ background: color(i) }} />{l}</span>)}</div>}
    </div>
  )
}

// One small chart per pool, block, exit, and variable. One fetch per rep for the whole run; drawn only up to the playhead.
export function Charts({ rep, end, t, state, graph }: { rep: number; end: number; t: number; state: State | null; graph?: any }) {
  const [groups, setGroups] = useState<Chart[]>([])
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    setGroups([])
    setErr(null)
    getSeries(rep, 0, end, 400).then(
      (s) => {
        if (!live) return
        setGroups(charts(s, graph))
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
