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
}

export type Kind = 'pool' | 'contents' | 'out' | 'var' | 'population'
// One small chart: a pool (busy against capacity), a block's contents, an exit's count, a variable.
export interface Chart { kind: Kind; name: string; labels: string[]; series: Series }

// One chart per thing worth watching. A block that never holds anything (a Source, a Sink, a
// router) gets no contents chart; an exit shows its running count instead.
export function charts(s: Sampled): Chart[] {
  const out: Chart[] = []
  const add = (kind: Kind, name: string, labels: string[], y: number[][]) => out.push({ kind, name, labels, series: { t: s.t, y } })
  for (const [name, y] of Object.entries(s.populations ?? {})) add('population', name, [name], [y])
  for (const [name, busy] of Object.entries(s.busy ?? {})) add('pool', name, ['busy', 'capacity'], [busy, s.capacity?.[name] ?? busy.map(() => 0)])
  for (const [name, y] of Object.entries(s.contents ?? {})) if (y.some((v) => v > 0)) add('contents', name, ['contents'], [y])
  for (const [name, y] of Object.entries(s.out ?? {})) add('out', name, ['out'], [y])
  for (const [name, y] of Object.entries(s.vars ?? {})) add('var', name, [name], [y])
  return out
}

// The chart's current values, read from the replay state, in the order of its labels.
export function liveValues(c: Pick<Chart, 'kind' | 'name'>, st: State): number[] {
  if (c.kind === 'pool') {
    const p = st.pools[c.name]
    return [Object.keys(p?.busy ?? {}).length, p?.capacity ?? 0]
  }
  if (c.kind === 'out') return [st.out[c.name] ?? 0]
  if (c.kind === 'var') return [Number(st.vars[c.name] ?? 0)]
  if (c.kind === 'population') return [Object.values(st.agents ?? {}).filter((p) => p === c.name).length]
  let n = 0
  for (const w of Object.values(st.where)) if (w === c.name) n++
  return [n]
}

// The line over a chart: its name and where it stands now.
export function caption(c: Pick<Chart, 'kind' | 'name'>, st: State | null): string {
  if (!st) return c.name
  const v = liveValues(c, st)
  if (c.kind === 'pool') {
    const failed = st.pools[c.name]?.failed.length ?? 0
    return `${c.name}: ${v[0]} of ${v[1]} busy${failed ? `, ${failed} failed` : ''}`
  }
  return `${c.name}: ${+v[0].toFixed(2)}${c.kind === 'contents' ? ' inside' : c.kind === 'out' ? ' out' : c.kind === 'population' ? ' agents' : ''}`
}
