import { fillsOf } from './floor/scene'
import type { State } from './replay'
export interface Series { t: number[]; y: number[][] }

// Points at or before t. Columns stay aligned with t.
export function upTo(s: Series, t: number): Series {
  let n = 0
  while (n < s.t.length && s.t[n] <= t) n++
  return { t: s.t.slice(0, n), y: s.y.map((c) => c.slice(0, n)) }
}

// upTo plus one point at t from the live state, so the line reaches the playhead between grid points.
export function upToLive(s: Series, t: number, live: number[] | null): Series {
  const r = upTo(s, t)
  const last = r.t[r.t.length - 1]
  if (!live || (last !== undefined && last >= t)) return r
  return { t: [...r.t, t], y: r.y.map((c, i) => [...c, live[i]]) }
}

// What /api/series answers: one sampled column per block, pool, or variable.
export interface Sampled {
  t: number[]
  contents?: Record<string, number[]>
  busy?: Record<string, number[]>
  capacity?: Record<string, number[]>
  out?: Record<string, number[]>
  vars?: Record<string, number[]>
  populations?: Record<string, number[]>
  states?: Record<string, Record<string, Record<string, number[]>>> // population -> chart -> leaf -> count
  data?: Record<string, { t: number[]; x: (number | null)[]; v: number[] }> // per data element, its points
}

export type Kind = 'pool' | 'contents' | 'out' | 'var' | 'population' | 'states'
// One small chart: a pool (busy against capacity), a block's contents, an exit's count, a variable,
// or a population's agents by statechart state (stacked; `name` is population.chart).
export interface Chart { kind: Kind; name: string; labels: string[]; series: Series; colors?: string[] }

// Colours for states with no fill of their own.
const STATE_HUES = ['#5b8def', '#e8833a', '#3aa57a', '#c75c9b', '#8a6fd1', '#c9a227', '#4fb3c8', '#9aa3af']

// Running sums down the columns: the tops of a stacked chart's bands.
export function stack(y: number[][]): number[][] {
  return y.map((_, i) => y[0].map((_, j) => y.slice(0, i + 1).reduce((a, c) => a + c[j], 0)))
}

// One chart per thing worth watching. A block that never holds anything (a Source, a Sink, a
// router) gets no contents chart; an exit shows its running count instead.
export function charts(s: Sampled, graph?: any): Chart[] {
  const out: Chart[] = []
  const add = (kind: Kind, name: string, labels: string[], y: number[][]) => out.push({ kind, name, labels, series: { t: s.t, y } })
  for (const [name, y] of Object.entries(s.populations ?? {})) add('population', name, [name], [y])
  for (const [pop, cs] of Object.entries(s.states ?? {})) {
    const agent = (graph?.populations ?? []).find((p: any) => p.name === pop)?.agent
    const own = fillsOf(graph, agent)
    for (const [chart, leaves] of Object.entries(cs)) {
      const labels = Object.keys(leaves)
      add('states', `${pop}.${chart}`, labels, labels.map((l) => leaves[l]))
      const fills = own.find((c) => c.chart === chart)?.fills
      out[out.length - 1].colors = labels.map((l, i) => fills?.[l] ?? STATE_HUES[i % STATE_HUES.length])
    }
  }
  for (const [name, busy] of Object.entries(s.busy ?? {})) add('pool', name, ['busy', 'capacity'], [busy, s.capacity?.[name] ?? busy.map(() => 0)])
  for (const [name, y] of Object.entries(s.contents ?? {})) if (y.some((v) => v > 0)) add('contents', name, ['contents'], [y])
  for (const [name, y] of Object.entries(s.out ?? {})) add('out', name, ['out'], [y])
  for (const [name, y] of Object.entries(s.vars ?? {})) add('var', name, [name], [y])
  return out
}

// The chart's current values, read from the replay state, in the order of its labels.
export function liveValues(c: Pick<Chart, 'kind' | 'name'> & { labels?: string[] }, st: State): number[] {
  if (c.kind === 'pool') {
    const p = st.pools[c.name]
    return [Object.keys(p?.busy ?? {}).length, p?.capacity ?? 0]
  }
  if (c.kind === 'out') return [st.out[c.name] ?? 0]
  if (c.kind === 'var') return [Number(st.vars[c.name] ?? 0)]
  if (c.kind === 'population') return [Object.values(st.agents ?? {}).filter((p) => p === c.name).length]
  if (c.kind === 'states') {
    const [pop, chart] = c.name.split('.')
    const counts = st.charts?.[pop]?.[chart] ?? {}
    return (c.labels ?? Object.keys(counts)).map((l) => counts[l] ?? 0)
  }
  let n = 0
  for (const w of Object.values(st.where)) if (w === c.name) n++
  return [n]
}

// The line over a chart: its name and where it stands now.
export function caption(c: Pick<Chart, 'kind' | 'name'> & { labels?: string[] }, st: State | null): string {
  if (!st) return c.name.replace('.', ' ')
  const v = liveValues(c, st)
  if (c.kind === 'states') return `${c.name.replace('.', ' ')}: ${(c.labels ?? []).map((l, i) => `${l} ${v[i]}`).join(', ')}`
  if (c.kind === 'pool') {
    const failed = st.pools[c.name]?.failed.length ?? 0
    return `${c.name}: ${v[0]} of ${v[1]} busy${failed ? `, ${failed} failed` : ''}`
  }
  return `${c.name}: ${+v[0].toFixed(2)}${c.kind === 'contents' ? ' inside' : c.kind === 'out' ? ' out' : c.kind === 'population' ? ' agents' : ''}`
}
