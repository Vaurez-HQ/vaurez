import { useEffect, useMemo, useRef, useState } from 'react'
import uPlot from 'uplot'
import 'uplot/dist/uPlot.min.css'
import { getSeries } from './api'
import { stack } from './charts'
import { boxes, chartData, least, live, most, PALETTE, ticks, type ChartDecl, type Drawn } from './dashboard.ts'
import type { State } from './replay'

const fmt = (v: number | null | undefined) => (v === null || v === undefined ? 'none' : String(+v.toFixed(3)))
const short = (v: number) => String(+v.toPrecision(3)) // an x label: 3 significant figures
// label every n-th x tick so labels stand at least 36 pixels apart
const every = (xt: [number, number][]) => (xt.length > 1 ? Math.max(1, Math.ceil(36 / Math.abs(xt[1][1] - xt[0][1] || 36))) : 1)

function TimeChart({ c, d, w, h, start, stop }: { c: ChartDecl; d: Drawn; w: number; h: number; start: number; stop: number }) {
  const host = useRef<HTMLDivElement>(null)
  const plot = useRef<uPlot | null>(null)
  const stacked = c.kind === 'time_stack'
  const n = c.series.length
  const order = c.series.map((_, i) => (stacked ? n - 1 - i : i)) // a stack draws its top band first
  const color = (i: number) => c.series[i].color ?? PALETTE[i % PALETTE.length]
  const range = useRef([start, stop])
  range.current = [start, stop]
  useEffect(() => {
    const u = new uPlot({
      width: w, height: h, legend: { show: false }, cursor: { show: false },
      scales: {
        x: { time: false, range: () => range.current as uPlot.Range.MinMax },
        y: { range: (_u: uPlot, lo: number, hi: number) => [c.y_min ?? (stacked ? 0 : lo), c.y_max ?? (stacked ? Math.max(1, hi) : hi)] as uPlot.Range.MinMax },
      },
      axes: [{ size: 28 }, { size: 52 }].map((a) => ({ ...a, font: '10px system-ui', stroke: '#6b7482', grid: { stroke: '#e9ecf1', width: 1 }, ticks: { stroke: '#e1e4ea', width: 1 } })),
      series: [{}, ...order.map((i) => ({ label: c.series[i].title ?? String(i), stroke: color(i), width: stacked ? 1 : 1.5, ...(stacked ? { fill: color(i) } : {}) }))],
    }, [[], ...order.map(() => [])] as uPlot.AlignedData, host.current!)
    plot.current = u
    return () => u.destroy()
  }, [c, w, h])
  useEffect(() => {
    const y = d.y!.map((col) => col.map((v) => v ?? (stacked ? 0 : null)))
    const cols = stacked && d.t!.length ? stack(y as number[][]) : y
    plot.current?.setData([d.t!, ...order.map((i) => cols[i])] as uPlot.AlignedData)
  }, [d, start, stop])
  return <div ref={host} />
}

// plot, bar, stack, pie, histogram: SVG in a w by h box, with a little room for the axis words.
function Svg({ c, d, w, h }: { c: ChartDecl; d: Drawn; w: number; h: number }) {
  const color = (i: number) => c.series[i].color ?? PALETTE[i % PALETTE.length]
  const L = 40, B = 22, T = 6, R = 18
  const iw = Math.max(1, w - L - R), ih = Math.max(1, h - T - B)
  // y gridlines and labels at round ticks; on x, labels at the given (value, pixel) pairs
  const axis = (lo: number, hi: number, yt = ticks(lo, hi, 4), xt: [number, number][] = []) => (
    <g fontSize="10" fill="#6b7482" className="axis">
      {yt.map((v) => {
        const y = T + ih - ((v - lo) / (hi - lo || 1)) * ih
        return <g key={`y${v}`} className="ytick"><line x1={L} y1={y} x2={L + iw} y2={y} stroke="#eef0f3" /><text x={L - 4} y={y + 3} textAnchor="end">{fmt(v)}</text></g>
      })}
      <line x1={L} y1={T + ih} x2={L + iw} y2={T + ih} stroke="#c9ced6" />
      <line x1={L} y1={T} x2={L} y2={T + ih} stroke="#c9ced6" />
      {xt.map(([v, x], i) => (
        <g key={`x${i}`} className="xtick"><line x1={x} y1={T + ih} x2={x} y2={T + ih + 3} stroke="#c9ced6" />
          {i % every(xt) === 0 && <text x={x} y={T + ih + 14} textAnchor="middle">{short(v)}</text>}</g>
      ))}
    </g>
  )
  if (c.kind === 'pie') {
    const vs = d.values!.map((v) => Math.max(0, v ?? 0))
    const total = vs.reduce((a, b) => a + b, 0)
    const r = Math.min(iw, ih + B) / 2 - 4, cx = w / 2, cy = (h) / 2
    let a0 = -Math.PI / 2
    return (
      <svg width={w} height={h} data-marks={vs.filter((v) => v > 0).length}>
        {total > 0 ? vs.map((v, i) => {
          if (!v) return null
          const a1 = a0 + (v / total) * 2 * Math.PI
          const big = a1 - a0 > Math.PI ? 1 : 0
          const p = v === total
            ? <circle key={i} cx={cx} cy={cy} r={r} fill={color(i)} />
            : <path key={i} d={`M${cx},${cy} L${cx + r * Math.cos(a0)},${cy + r * Math.sin(a0)} A${r},${r} 0 ${big} 1 ${cx + r * Math.cos(a1)},${cy + r * Math.sin(a1)} Z`} fill={color(i)} />
          a0 = a1
          return p
        }) : <text x={cx} y={cy} textAnchor="middle" fontSize="11" fill="#6b7482">no values yet</text>}
      </svg>
    )
  }
  if (c.kind === 'bar' || c.kind === 'stack') {
    const vs = d.values!.map((v) => v ?? 0)
    const top = c.y_max ?? Math.max(1e-9, c.kind === 'stack' ? vs.reduce((a, b) => a + Math.max(0, b), 0) : Math.max(...vs, 0))
    const lo = c.y_min ?? 0
    const y = (v: number) => T + ih - ((v - lo) / (top - lo || 1)) * ih
    if (c.kind === 'bar') {
      const bw = iw / vs.length
      return (
        <svg width={w} height={h} data-marks={vs.length}>
          {axis(lo, top)}
          {vs.map((v, i) => <rect key={i} x={L + i * bw + bw * 0.15} y={Math.min(y(v), y(lo))} width={bw * 0.7} height={Math.abs(y(lo) - y(v))} fill={color(i)} />)}
        </svg>
      )
    }
    let acc = 0
    return (
      <svg width={w} height={h} data-marks={vs.length}>
        {axis(lo, top)}
        {vs.map((v, i) => {
          const a = acc
          acc += Math.max(0, v)
          return <rect key={i} x={L + iw * 0.3} y={y(acc)} width={iw * 0.4} height={y(a) - y(acc)} fill={color(i)} />
        })}
      </svg>
    )
  }
  if (c.kind === 'histogram') {
    const e = d.edges!, counts = d.counts!
    if (!e.length) return <svg width={w} height={h} data-marks={0}><text x={w / 2} y={h / 2} textAnchor="middle" fontSize="11" fill="#6b7482">no values yet</text></svg>
    const yt = ticks(0, Math.max(1, most(counts.flat())), 4).filter(Number.isInteger) // counts are whole
    if (yt[yt.length - 1] < most(counts.flat())) yt.push(yt[yt.length - 1] + (yt.length > 1 ? yt[1] - yt[0] : 1))
    const top = yt[yt.length - 1]
    const nb = e.length - 1, k = counts.length, bw = iw / nb
    // every bin edge when there are 12 bins or fewer, else round ticks over the range
    const xv = nb <= 12 ? e : ticks(e[0], e[nb])
    const xt: [number, number][] = xv.map((v) => [v, L + ((v - e[0]) / (e[nb] - e[0] || 1)) * iw])
    return (
      <svg width={w} height={h} data-marks={counts.flat().reduce((a, b) => a + b, 0)}>
        {axis(0, top, yt, xt)}
        {counts.map((cs, s) => cs.map((n, b) => n ? (
          <rect key={`${s}.${b}`} x={L + b * bw + (s * bw) / k + 1} y={T + ih - (n / top) * ih} width={Math.max(1, bw / k - 2)} height={(n / top) * ih} fill={color(s)} />
        ) : null))}
      </svg>
    )
  }
  // plot: each series' points, joined in the order they were added
  const xs = d.x!.flat().filter((v): v is number => v !== null), ys = d.y!.flat().filter((v): v is number => v !== null)
  if (!xs.length) return <svg width={w} height={h} data-marks={0}><text x={w / 2} y={h / 2} textAnchor="middle" fontSize="11" fill="#6b7482">no values yet</text></svg>
  const x0 = least(xs), x1 = most(xs), y0 = c.y_min ?? least(ys), y1 = c.y_max ?? most(ys)
  const px = (v: number) => L + ((v - x0) / (x1 - x0 || 1)) * iw, py = (v: number) => T + ih - ((v - y0) / (y1 - y0 || 1)) * ih
  return (
    <svg width={w} height={h} data-marks={xs.length}>
      {axis(y0, y1, ticks(y0, y1, 4), ticks(x0, x1, 5).map((v) => [v, px(v)]))}
      {d.x!.map((col, s) => col.map((x, i) => x === null ? null : <circle key={`${s}.${i}`} cx={px(x)} cy={py(d.y![s][i] as number)} r={2.5} fill={color(s)} />))}
    </svg>
  )
}

// A chart's drawing in a w by h box at time t: the Dashboard's, and the editor's preview of the last run.
export function ChartBody({ c, d, w, h, t, end }: { c: ChartDecl; d: Drawn; w: number; h: number; t: number; end: number }) {
  return d.t ? <TimeChart c={c} d={d} w={w} h={h} start={c.window ? Math.max(0, t - c.window) : 0} stop={c.window ? Math.max(t, c.window) : end} />
    : <Svg c={c} d={d} w={w} h={h} />
}

function Panel({ c, d, box, t, end }: { c: ChartDecl; d: Drawn; box: { x: number; y: number; w: number; h: number }; t: number; end: number }) {
  const legend = c.legend !== false
  const head = 24, foot = legend ? 20 : 0
  const w = box.w - 16, h = Math.max(40, box.h - head - foot - 12)
  const marks = d.t ? d.t.length : undefined
  return (
    <div className="dash-chart" data-chart={c.name} data-kind={c.kind} data-points={marks} style={{ left: box.x, top: box.y, width: box.w, height: box.h }}>
      <h4>{c.title ?? c.name}</h4>
      <ChartBody c={c} d={d} w={w} h={h} t={t} end={end} />
      {legend && (
        <div className="plot-legend">
          {c.series.map((s, i) => {
            const v = d.values?.[i]
            return <span key={i}><i style={{ background: s.color ?? PALETTE[i % PALETTE.length] }} />{s.title ?? s.source.slice(1).join(' ')}{d.values ? `: ${fmt(v)}` : ''}</span>
          })}
        </div>
      )}
    </div>
  )
}

// The model's charts, where the modeller put them, live at the playhead. One fetch per rep.
export function Dashboard({ graph, rep, end, t, state }: { graph: any; rep: number; end: number; t: number; state: State | null }) {
  const [s, setS] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    let alive = true
    setS(null)
    setErr(null)
    getSeries(rep, 0, end, 400).then((x) => alive && setS(x), (e: Error) => alive && setErr(e.message))
    return () => { alive = false }
  }, [rep, end])
  const charts: ChartDecl[] = graph.charts ?? []
  const at = useMemo(() => boxes(charts), [graph])
  if (err) return <div className="err">dashboard: {err}</div>
  if (!s) return <div className="loading">Loading the charts</div>
  const drawn = chartData(graph, s, t)
  return (
    <div className="dashboard">
      <div className="dash-sheet" style={{ width: Math.max(...at.map((b) => b.x + b.w)) + 24, height: Math.max(...at.map((b) => b.y + b.h)) + 24 }}>
        {charts.map((c, i) => <Panel key={c.name} c={c} d={live(drawn[i], c, graph, state, t)} box={at[i]} t={t} end={end} />)}
      </div>
    </div>
  )
}
