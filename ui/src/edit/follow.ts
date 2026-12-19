// A rename follows into what reads a name from a string: chart series' sources and the floor's
// Chart shapes (charts and data, stage 3), as a block rename follows into connections. A removal
// changes neither: the series stays, and its problem shows. Unchanged parts stay the same objects.
import type { Doc } from './doc'

export type Renamed = 'var' | 'pool' | 'block' | 'population' | 'data' | { state: string; chart: string; agent: string } | { statechart: string; agent: string }
const isObj = (v: unknown): v is Record<string, any> => typeof v === 'object' && v !== null && !Array.isArray(v)

export function follow(doc: Doc, what: Renamed, old: string, name: string): Doc {
  if (old === name) return doc
  // the populations whose agents carry a renamed state or statechart
  const held = typeof what === 'object' && Array.isArray(doc.populations)
    ? new Set(doc.populations.filter((p: any) => p?.agent === what.agent).map((p: any) => p.name)) : new Set()
  const fix = (src: unknown): unknown => {
    if (!Array.isArray(src) || typeof src[1] !== 'string') return src
    if (typeof what === 'string') return src[0] === what && src[1] === old ? [src[0], name, ...src.slice(2)] : src
    if (src[0] !== 'population' || !held.has(src[1]) || typeof src[2] !== 'string') return src
    const [c, ...rest] = src[2].split('.')
    const leaf = rest.join('.')
    if ('state' in what && c === what.chart && leaf === old) return [src[0], src[1], `${c}.${name}`]
    if ('statechart' in what && c === old) return [src[0], src[1], `${name}.${leaf}`]
    return src
  }
  let out = doc
  if (Array.isArray(doc.charts)) {
    let changed = false
    const charts = doc.charts.map((c: any) => {
      if (!isObj(c) || !Array.isArray(c.series)) return c
      let mine = false
      const series = c.series.map((s: any) => {
        const to = isObj(s) ? fix(s.source) : undefined
        if (!isObj(s) || to === s.source) return s
        mine = changed = true
        return { ...s, source: to }
      })
      return mine ? { ...c, series } : c
    })
    if (changed) out = { ...out, charts }
  }
  // the floor's Chart shape: {"of": {key: name}}; out names a Sink, so a block rename covers it
  const keys = typeof what === 'string' ? (what === 'block' ? ['block', 'out'] : [what]) : []
  const walk = (v: any): any => {
    if (Array.isArray(v)) {
      const next = v.map(walk)
      return next.some((x, i) => x !== v[i]) ? next : v
    }
    if (!isObj(v)) return v
    if (v.kind === 'chart' && isObj(v.of)) {
      const [k, n] = Object.entries(v.of)[0] ?? []
      return keys.includes(k as string) && n === old ? { ...v, of: { [k as string]: name } } : v
    }
    let changed = false
    const next: Record<string, any> = {}
    for (const [k, x] of Object.entries(v)) {
      next[k] = walk(x)
      if (next[k] !== x) changed = true
    }
    return changed ? next : v
  }
  if (keys.length && isObj(doc.space)) {
    const space = walk(doc.space)
    if (space !== doc.space) out = { ...out, space }
  }
  return out
}
