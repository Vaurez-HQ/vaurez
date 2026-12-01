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

// Current value of each named series, read from the replay state.
export function liveValues(title: string, names: string[], st: State): number[] {
  if (title === 'Busy') return names.map((n) => Object.keys(st.pools[n]?.busy ?? {}).length)
  if (title === 'Cumulative out') return names.map((n) => st.out[n] ?? 0)
  const here: Record<string, number> = {}
  for (const w of Object.values(st.where)) if (typeof w === 'string') here[w] = (here[w] ?? 0) + 1
  return names.map((n) => here[n] ?? 0)
}
