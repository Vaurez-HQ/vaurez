// An experiment's kept result, below its setup: a chart per metric (uPlot), the summary table, and
// the CSV files `vz experiment` writes.
import { useEffect, useRef, useState } from 'react'
import uPlot from 'uplot'
import 'uplot/dist/uPlot.min.css'
import { csvUrl, getExperimentResult, type ExpResult } from './api'
import { lineTicks, resultViews, type View } from './experiments'

const ACCENT = '#0e7a62', INK = '#6b7482', BAND = '#9ca4b0', DARK = '#161a21' // index.css: --accent, --ink-3, --ink-4
const axis = { font: '10px system-ui', stroke: INK, grid: { stroke: '#e9ecf1', width: 1 }, ticks: { stroke: '#e1e4ea', width: 1 } }
export const fmt = (v: unknown) => (typeof v === 'number' ? String(Number(v.toPrecision(6))) : v === null || v === undefined ? '' : JSON.stringify(v))

// A vertical mark at `x` with its name on top, inside the plot.
function mark(u: uPlot, x: number | null, label: string, color: string, dash: number[] = []) {
  if (x === null) return
  const px = Math.round(u.valToPos(x, 'x', true))
  const { top, height } = u.bbox
  const ctx = u.ctx
  ctx.save()
  ctx.strokeStyle = color
  ctx.fillStyle = color
  ctx.lineWidth = 1.5 * devicePixelRatio
  ctx.setLineDash(dash.map((d) => d * devicePixelRatio))
  ctx.beginPath(); ctx.moveTo(px, top); ctx.lineTo(px, top + height); ctx.stroke()
  ctx.font = `${10 * devicePixelRatio}px system-ui`
  ctx.fillText(label, px + 3 * devicePixelRatio, top + 11 * devicePixelRatio)
  ctx.restore()
}

function plot(view: View, width: number): [uPlot.Options, uPlot.AlignedData] | null {
  const base = { width, height: 200, legend: { show: false }, cursor: { show: false } }
  const bars = uPlot.paths.bars!({ size: [0.6, 60] })
  if (view.kind === 'line') {
    const ticks = lineTicks(view.x)
    const span = (view.x.at(-1)! - view.x[0]) * 0.04 || 0.5 // a little room, so the end ticks and points are not on the edge
    return [{ ...base, scales: { x: { time: false, range: [view.x[0] - span, view.x.at(-1)! + span] } },
      axes: [{ ...axis, label: view.input, labelSize: 14, labelFont: '11px system-ui',
        ...(ticks ? { splits: () => ticks, values: (_u: uPlot, s: number[]) => s.map((v) => String(v)) } : {}) }, { ...axis, size: 50 }],
      series: [{}, { label: 'mean', stroke: ACCENT, width: 2, points: { show: true, size: 6 } },
        { label: 'low', stroke: BAND, dash: [4, 4], width: 1 }, { label: 'high', stroke: BAND, dash: [4, 4], width: 1 }] },
    [view.x, view.mean, view.lo, view.hi] as uPlot.AlignedData]
  }
  if (view.kind === 'bars') {
    const n = view.labels.length, xs = view.labels.map((_, i) => i)
    return [{ ...base, scales: { x: { time: false, range: [-0.5, n - 0.5] } },
      axes: [{ ...axis, splits: () => xs, values: (_u: uPlot, s: number[]) => s.map((i) => view.labels[i] ?? '') }, { ...axis, size: 50 }],
      series: [{}, { label: 'mean', stroke: ACCENT, fill: `${ACCENT}55`, paths: bars, points: { show: false } },
        { label: 'low', stroke: DARK, width: 0, points: { show: true, size: 5, stroke: DARK, fill: DARK } },
        { label: 'high', stroke: DARK, width: 0, points: { show: true, size: 5, stroke: DARK, fill: DARK } }] },
    [xs, view.mean, view.lo, view.hi] as uPlot.AlignedData]
  }
  if (view.kind === 'histogram') {
    const w = (view.hi - view.lo) / view.counts.length || 1
    const xs = view.counts.map((_, i) => view.lo + (i + 0.5) * w)
    return [{ ...base, scales: { x: { time: false, range: [view.lo - w / 2, view.lo + view.counts.length * w + w / 2] } },
      axes: [{ ...axis }, { ...axis, size: 40 }],
      series: [{}, { label: 'count', stroke: ACCENT, fill: `${ACCENT}55`, paths: uPlot.paths.bars!({ size: [0.95, 200] }), points: { show: false } }],
      hooks: { draw: [(u) => { mark(u, view.p05, '5%', INK, [4, 3]); mark(u, view.p95, '95%', INK, [4, 3]); mark(u, view.mean, 'mean', DARK) }] } },
    [xs, view.counts] as uPlot.AlignedData]
  }
  if (view.kind === 'tornado') {
    // Each input a row, its bar from the lowest to the highest mean it gave; the baseline a line.
    const n = view.bars.length
    if (!n) return null
    const lo = Math.min(...view.bars.map((b) => b.low), view.base ?? Infinity), hi = Math.max(...view.bars.map((b) => b.high), view.base ?? -Infinity)
    const pad = (hi - lo) * 0.08 || 1
    // row i sits at n - 1 - i, so the widest swing is on top (a reversed range would drop the axis's names)
    const row = (i: number) => n - 1 - i
    return [{ ...base, height: Math.max(120, 40 + n * 34), scales: { x: { time: false, range: [lo - pad, hi + pad] }, y: { auto: false, range: [-0.5, n - 0.5] } },
      axes: [{ ...axis }, { ...axis, scale: 'y', size: 110, splits: () => view.bars.map((_, i) => i), values: (_u: uPlot, s: number[]) => s.map((i) => view.bars[row(i)]?.axis ?? '') }],
      series: [{}, { label: 'none', scale: 'y', show: true, stroke: 'transparent', points: { show: false } }],
      hooks: { draw: [(u) => {
        const ctx = u.ctx
        ctx.save()
        ctx.fillStyle = `${ACCENT}99`
        view.bars.forEach((b, i) => {
          const x0 = u.valToPos(b.low, 'x', true), x1 = u.valToPos(b.high, 'x', true)
          const y = u.valToPos(row(i), 'y', true), h = 18 * devicePixelRatio
          ctx.fillRect(x0, y - h / 2, Math.max(x1 - x0, devicePixelRatio), h)
        })
        ctx.restore()
        mark(u, view.base, 'baseline', DARK)
      }] } },
    [[lo - pad, hi + pad], [null, null]] as uPlot.AlignedData]
  }
  return null
}

function Chart({ metric, view }: { metric: string; view: View }) {
  const host = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const p = plot(view, host.current!.clientWidth || 460)
    if (!p) return
    const u = new uPlot(p[0], p[1], host.current!)
    return () => u.destroy()
  }, [view])
  const marks = view.kind === 'histogram' ? { 'data-mean': view.mean ?? '', 'data-p05': view.p05 ?? '', 'data-p95': view.p95 ?? '' }
    : view.kind === 'tornado' ? { 'data-order': view.bars.map((b) => b.axis).join(',') }
    : view.kind === 'line' ? { 'data-x': view.x.join(','), 'data-ticks': (lineTicks(view.x) ?? []).join(',') } : {}
  return (
    <div className="exp-chart" data-chart={metric} data-kind={view.kind} {...marks}>
      <h4>{metric}{view.kind === 'line' || view.kind === 'bars' ? <span className="muted small"> mean, with its 95% interval</span> : null}</h4>
      {view.kind === 'none' ? <div className="muted small">No values to draw.</div> : <div ref={host} />}
    </div>
  )
}

export function Results({ file, name, refresh }: { file: string; name: string; refresh: string }) {
  const [result, setResult] = useState<ExpResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    getExperimentResult(file, name).then((r) => { setResult(r); setError(null) },
      (e: Error & { status?: number }) => { setResult(null); setError(e.status === 404 ? null : e.message) })
  }, [file, name, refresh])
  if (error) return <div className="err">{error}</div>
  if (!result) return <div className="muted small" data-result="none">No result kept yet: Run experiment makes one.</div>
  const views = resultViews(result)
  const sens = result.settings.mode === 'sensitivity'
  return (
    <div className="exp-results" data-result={result.settings.mode}>
      {(result.recipe_changed || result.model_changed) && (
        <div className="note" data-stale>
          {result.recipe_changed ? 'Setup changed since this result.' : ''} {result.model_changed ? 'The model has changed since this result.' : ''} Run the experiment again to bring it up to date.
        </div>
      )}
      <div className="exp-downloads">
        <a href={csvUrl(file, name, 'summary')} download>Download summary CSV</a>
        <a href={csvUrl(file, name, 'replications')} download>Download replications CSV</a>
      </div>
      <div className="exp-charts">{Object.entries(views).map(([m, v]) => <Chart key={m} metric={m} view={v} />)}</div>
      <table className="exp-table" aria-label="summary">
        <thead><tr>
          <th>Case</th><th>Inputs</th>{sens && <><th>Axis</th><th>Value</th></>}<th>Metric</th>
          <th className="num">n</th><th className="num">mean</th><th className="num">95% half</th><th className="num">low</th><th className="num">high</th>{sens && <th className="num">change</th>}
        </tr></thead>
        <tbody>
          {result.summary.map((r, i) => (
            <tr key={i} data-case={r.case} data-metric={r.metric}>
              <td>{r.case}</td>
              <td className="mono small">{Object.entries(r.inputs).map(([k, v]) => `${k}=${fmt(v)}`).join(' ')}</td>
              {sens && <><td>{r.axis}</td><td className="mono">{fmt(r.value)}</td></>}
              <td>{r.metric}</td>
              <td className="num">{r.n}</td>
              {(['mean', 'half', 'lo', 'hi', ...(sens ? ['delta'] : [])] as const).map((k) => (
                <td key={k} className="num" data-stat={k} data-value={r[k as keyof typeof r] === null || r[k as keyof typeof r] === undefined ? '' : String(r[k as keyof typeof r])}
                  title={String(r[k as keyof typeof r] ?? '')}>{fmt(r[k as keyof typeof r])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
