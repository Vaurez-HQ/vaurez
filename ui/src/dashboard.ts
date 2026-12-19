// Port of chart_data in src/vz/serve/series.py: what each chart draws at time `at`. Keep line for
// line; ui/src/__fixtures__/dashboard.json pins the two. Plus liveValue: a source's value at the
// playhead, read from the replay state.
import type { Sampled } from './charts'
import type { State } from './replay'

export type Source = string[]
export interface ChartDecl {
  name: string; kind: string; series: { source: Source; title?: string; color?: string }[]
  title?: string; x?: number; y?: number; w?: number; h?: number; window?: number; y_min?: number; y_max?: number; legend?: boolean
}
export interface Drawn {
  name: string; kind: string
  t?: number[]; y?: (number | null)[][] // time kinds; plot uses y with x
  x?: (number | null)[][]
  edges?: number[]; counts?: number[][] // histogram
  values?: (number | null)[] // bar, stack, pie
}
// An element's points as /api/series sends them: as they are, sampled (each kept point stands for w),
// or, for a Histogram Data with a declared range over the cap, its cumulative bin counts on the grid.
export type Points = { t: number[]; x: (number | null)[]; v: number[]; w?: number }
  | { binned: true; edges: number[]; counts: number[][]; n: number[]; sum: number[] }

// The least and greatest of many numbers, folded: spreading them into Math.min overflows the stack past about 100k.
export const least = (v: number[]) => v.reduce((a, b) => Math.min(a, b), Infinity)
export const most = (v: number[]) => v.reduce((a, b) => Math.max(a, b), -Infinity)

function bisectRight(xs: number[], p: number): number {
  let lo = 0, hi = xs.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (p < xs[mid]) hi = mid
    else lo = mid + 1
  }
  return lo
}

// Each grid point's value: the v of the last point whose x is at or before it, null before any.
export function hold(xs: number[], vs: number[], grid: number[]): (number | null)[] {
  const order = xs.map((_, i) => i).sort((a, b) => xs[a] - xs[b] || a - b)
  const sx = order.map((i) => xs[i]), sv = order.map((i) => vs[i])
  return grid.map((p) => { const i = bisectRight(sx, p); return i ? sv[i - 1] : null })
}

export function chartData(graph: any, s: Sampled & { data?: Record<string, Points> }, at: number): Drawn[] {
  const kinds: Record<string, any> = Object.fromEntries((graph.data ?? []).map((d: any) => [d.name, d]))
  const pts = s.data ?? {}
  let n = 0
  while (n < s.t.length && s.t[n] <= at) n++

  const soFar = (name: string): [(number | null)[], number[], number[]] => {
    const p = pts[name] ?? { t: [], x: [], v: [] }
    if ('binned' in p) {
      const e = p.edges, cs = n ? p.counts[n - 1] : new Array(e.length - 1).fill(0)
      const got: [number, number][] = []
      for (let i = 0; i < e.length - 1; i++) if (cs[i]) got.push([(e[i] + e[i + 1]) / 2, cs[i]])
      return [got.map(() => null), got.map((g) => g[0]), got.map((g) => g[1])]
    }
    let k = 0
    while (k < p.t.length && p.t[k] <= at) k++
    return [p.x.slice(0, k), p.v.slice(0, k), new Array(k).fill(p.w ?? 1)]
  }

  const column = (src: Source): (number | null)[] => {
    const [scope, id] = src
    if (scope === 'var') return s.vars![id]
    if (scope === 'population') {
      if (src[2] === 'size') return s.populations![id]
      const dot = src[2].indexOf('.')
      return s.states![id][src[2].slice(0, dot)][src[2].slice(dot + 1)]
    }
    if (scope === 'pool') {
      const busy = s.busy![id], cap = s.capacity![id]
      return src[2] === 'in_use' ? busy : busy.map((b, i) => (cap[i] ? b / cap[i] : 0))
    }
    if (scope === 'block') return s.contents![id]
    const [xs, vs] = soFar(id)
    return hold(xs as number[], vs, s.t)
  }

  const now = (src: Source): number | null => {
    if (src[0] !== 'data') {
      const col = column(src)
      return n ? col[n - 1] : null
    }
    const d = kinds[src[1]], p = pts[src[1]]
    if (p && 'binned' in p) return n && p.n[n - 1] ? p.sum[n - 1] / p.n[n - 1] : null
    const [, vs] = soFar(src[1])
    if (!vs.length) return null
    if (d.kind === 'dataset' || d.kind === 'output' || d.continuous) return vs[vs.length - 1]
    return vs.reduce((a, b) => a + b, 0) / vs.length
  }

  const out: Drawn[] = []
  for (const c of (graph.charts ?? []) as ChartDecl[]) {
    const srcs = c.series.map((x) => x.source)
    const got: Drawn = { name: c.name, kind: c.kind }
    if (c.kind === 'time_plot' || c.kind === 'time_stack') {
      let lo = 0
      if (c.window !== undefined && c.window !== null) while (lo < n && s.t[lo] < at - c.window) lo++
      got.t = s.t.slice(lo, n)
      got.y = srcs.map((src) => column(src).slice(lo, n))
    } else if (c.kind === 'plot') {
      got.x = []
      got.y = []
      for (const src of srcs) {
        const [xs, vs] = soFar(src[1])
        got.x.push(xs)
        got.y.push(vs)
      }
    } else if (c.kind === 'histogram') {
      const values = srcs.map((src) => soFar(src[1])[1])
      const weights = srcs.map((src) => soFar(src[1])[2])
      const decls = srcs.map((src) => kinds[src[1]])
      const declared = decls.filter((d) => d.kind === 'histogram').map((d) => d.bins as number)
      const bins = declared.length ? Math.max(...declared) : 10 // Statistics declare none
      const lows: number[] = [], highs: number[] = []
      decls.forEach((d, i) => {
        const v = values[i]
        if (d.low != null || v.length) lows.push(d.low != null ? d.low : least(v))
        if (d.high != null || v.length) highs.push(d.high != null ? d.high : most(v))
      })
      if (!lows.length || !highs.length) {
        got.edges = []
        got.counts = srcs.map(() => [])
      } else {
        const low = Math.min(...lows), high = Math.max(...highs)
        const span = high - low
        got.edges = [...Array.from({ length: bins }, (_, i) => low + span * i / bins), high]
        got.counts = values.map((v, j) => {
          const counts = new Array(bins).fill(0)
          v.forEach((x, i) => { if (low <= x && x <= high) counts[span ? Math.min(Math.trunc((x - low) * bins / span), bins - 1) : 0] += weights[j][i] })
          return counts
        })
      }
    } else got.values = srcs.map(now)
    out.push(got)
  }
  return out
}

// A source's value at the playhead, from the replay state (exact, between the sampled grid points).
// A data element gives its last value (a Data Set, an Output, a continuous Statistics) or its mean.
export function liveValue(src: Source, graph: any, st: State): number | null {
  const [scope, id] = src
  if (scope === 'var') return Number(st.vars[id] ?? 0)
  if (scope === 'population') {
    if (src[2] === 'size') return Object.values(st.agents ?? {}).filter((p) => p === id).length
    const dot = src[2].indexOf('.')
    return st.charts?.[id]?.[src[2].slice(0, dot)]?.[src[2].slice(dot + 1)] ?? 0
  }
  if (scope === 'pool') {
    const p = st.pools[id]
    const busy = Object.keys(p?.busy ?? {}).length
    return src[2] === 'in_use' ? busy : (p?.capacity ? busy / p.capacity : 0)
  }
  if (scope === 'block') return Object.values(st.where).filter((w) => w === id).length
  const d = st.data?.[id]
  const decl = (graph.data ?? []).find((x: any) => x.name === id)
  if (!d || !d.n) return null
  if (decl?.kind === 'dataset' || decl?.kind === 'output' || decl?.continuous) return d.v
  return d.sum / d.n
}

export const PALETTE = ['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd', '#8c564b', '#e377c2', '#7f7f7f']

// Where a chart stands on the Dashboard: its own x, y, w, h, or for one with none, the next spot in
// rows of two 480 by 260 below the placed ones.
export function boxes(charts: ChartDecl[]): { x: number; y: number; w: number; h: number }[] {
  const placed = charts.filter((c) => c.x !== undefined && c.y !== undefined)
  const below = placed.reduce((m, c) => Math.max(m, c.y! + (c.h ?? 260)), 0) + (placed.length ? 20 : 0)
  let k = 0
  return charts.map((c) => {
    if (c.x !== undefined && c.y !== undefined) return { x: c.x, y: c.y, w: c.w ?? 480, h: c.h ?? 260 }
    const i = k++
    return { x: (i % 2) * 500, y: below + Math.floor(i / 2) * 280, w: c.w ?? 480, h: c.h ?? 260 }
  })
}

// A drawing at the playhead: the time kinds reach the playhead with the state's values (between
// grid points), and bar, stack, and pie show the state's values.
export function live(d: Drawn, c: ChartDecl, graph: any, st: State | null, t: number): Drawn {
  if (!st) return d
  const now = c.series.map((x) => liveValue(x.source, graph, st))
  if (d.values) return { ...d, values: now.map((v, i) => v ?? d.values![i]) }
  if (d.t && d.y && (!d.t.length || d.t[d.t.length - 1] < t)) {
    // a Data Set series keeps its grid value: its last point may be later than the grid but not at t
    const at = c.series.map((x, i) => (x.source[0] === 'data' ? d.y![i][d.y![i].length - 1] ?? null : now[i]))
    return { ...d, t: [...d.t, t], y: d.y.map((col, i) => [...col, at[i]]) }
  }
  return d
}

// Axis ticks: about `want` round steps (1, 2, or 5 times a power of ten) inside [lo, hi].
export function ticks(lo: number, hi: number, want = 6): number[] {
  if (!(hi > lo)) return [lo]
  const raw = (hi - lo) / want, mag = 10 ** Math.floor(Math.log10(raw)), norm = raw / mag
  const step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10) * mag
  const out: number[] = []
  for (let i = Math.ceil(lo / step - 1e-9); i * step <= hi + step * 1e-9; i++) out.push(+(i * step).toFixed(12))
  return out
}
