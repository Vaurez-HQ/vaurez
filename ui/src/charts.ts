export interface Series { t: number[]; y: number[][] }

// Points at or before t. Columns stay aligned with t.
export function upTo(s: Series, t: number): Series {
  let n = 0
  while (n < s.t.length && s.t[n] <= t) n++
  return { t: s.t.slice(0, n), y: s.y.map((c) => c.slice(0, n)) }
}
