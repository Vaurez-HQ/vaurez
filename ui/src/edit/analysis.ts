// Charts in the editor (charts and data, stage 3): every edit a pure function from a document to a
// new one, as doc.ts and elements.ts do. Charts are the model file's top-level `charts`, on Main's
// canvas only; a chart's selection key is `charts.<name>`, as its problems' `where` starts.
import { blocks, pools, type Doc } from './doc'
import { DATA_LABEL, fresh } from './elements'

export interface Series { source: string[]; title?: string; color?: string }
export interface Plot { name: string; kind: string; series: Series[]; [key: string]: any }

// The palette's name of each kind, and back.
export const CHART_KINDS: Record<string, string> = { 'Time Plot': 'time_plot', 'Time Stack Chart': 'time_stack', Plot: 'plot',
  'Bar Chart': 'bar', 'Stack Chart': 'stack', 'Pie Chart': 'pie', Histogram: 'histogram' }
export const CHART_LABEL: Record<string, string> = Object.fromEntries(Object.entries(CHART_KINDS).map(([k, v]) => [v, k]))
export const TIME_KINDS = ['time_plot', 'time_stack']
const BASE: Record<string, string> = { time_plot: 'time_plot', time_stack: 'time_stack_chart', plot: 'plot', bar: 'bar_chart',
  stack: 'stack_chart', pie: 'pie_chart', histogram: 'histogram' }

const arr = (v: unknown): any[] => (Array.isArray(v) ? v.filter((x) => x && typeof x === 'object') : [])
const named = (v: any): boolean => typeof v?.name === 'string'
export const plots = (doc: Doc): Plot[] => arr(doc.charts)
export const plotKey = (name: string) => `charts.${name}`

// A selection key or a problem's `where` as the chart (and series) it names.
export function parsePlotKey(key: string): { name: string; series?: number } | null {
  const m = /^charts\.([^.[]+)(?:\.series\[(\d+)\])?/.exec(key)
  if (!m) return null
  return m[2] === undefined ? { name: m[1] } : { name: m[1], series: +m[2] }
}

// What the model has that a chart of `kind` can draw, by the rules the model file checks
// (vz.core.data.source_problem): the time kinds take a var, a population (its size or a leaf
// state), a pool, a block, or a Data Set; plot, Data Sets; histogram, Histogram Data and
// Statistics; bar, stack, and pie, any of them.
export function sources(doc: Doc, kind: string): { source: string[]; label: string }[] {
  const agents = new Map(arr(doc.agents).filter(named).map((a) => [a.name, a]))
  const pops = arr(doc.populations).filter(named)
  const held = new Set(pops.map((p) => p.agent))
  const data = [doc, ...arr(doc.agents).filter((a) => held.has(a.name))].flatMap((o) => arr(o.data).filter(named))
  const over: { source: string[]; label: string }[] = [
    ...arr(doc.vars).filter((v) => named(v) && v.traced !== false).map((v) => ({ source: ['var', v.name], label: `var ${v.name}` })),
    ...pops.flatMap((p) => [
      { source: ['population', p.name, 'size'], label: `${p.name}: size` },
      ...arr(agents.get(p.agent)?.statecharts).filter(named).flatMap((c) => {
        const states = arr(c.states).filter(named)
        const parents = new Set(states.map((s) => s.parent))
        return states.filter((s) => !parents.has(s.name) && (s.kind ?? 'state') !== 'branch')
          .map((s) => ({ source: ['population', p.name, `${c.name}.${s.name}`], label: `${p.name}: in ${c.name}.${s.name}` }))
      }),
    ]),
    ...pools(doc).flatMap((p) => [{ source: ['pool', p.id, 'in_use'], label: `${p.id}: in use` }, { source: ['pool', p.id, 'utilization'], label: `${p.id}: utilization` }]),
    ...blocks(doc).map((b) => ({ source: ['block', b.id, 'contents'], label: `${b.id}: contents` })),
  ]
  const of = (kinds: string[]) => data.filter((d) => kinds.includes(d.kind)).map((d) => ({ source: ['data', d.name], label: `${d.name} (${DATA_LABEL[d.kind] ?? d.kind})` }))
  if (TIME_KINDS.includes(kind)) return [...over, ...of(['dataset'])]
  if (kind === 'plot') return of(['dataset'])
  if (kind === 'histogram') return of(['histogram', 'statistics'])
  return [...over, ...of(['dataset']), ...data.filter((d) => d.kind !== 'dataset' && d.kind in DATA_LABEL)
    .map((d) => ({ source: ['data', d.name], label: `${d.name} (${DATA_LABEL[d.kind]})` }))]
}

const withPlots = (doc: Doc, items: Plot[]): Doc => ({ ...doc, charts: items })
const edit = (doc: Doc, name: string, fix: (c: Plot) => Plot) => withPlots(doc, plots(doc).map((c) => (c.name === name ? fix(c) : c)))
const round = (v: number) => Math.round(v)

// A new chart: named by its kind, at (x, y), 480 by 260, with the first source it can draw (none
// when the model has nothing for it yet; a problem then says the chart needs a series).
export function addPlot(doc: Doc, kind: string, x: number, y: number): { doc: Doc; name: string } {
  const name = fresh(BASE[kind] ?? 'chart', plots(doc).map((c) => c.name))
  const first = sources(doc, kind)[0]
  return { doc: withPlots(doc, [...plots(doc), { name, kind, x: round(x), y: round(y), w: 480, h: 260, series: first ? [{ source: first.source }] : [] }]), name }
}

// The next free spot on the Dashboard for a chart added by a click: two to a row, 480 by 260, 20
// apart, the first spot no chart already stands at.
export function nextSpot(doc: Doc): { x: number; y: number } {
  const at = new Set(plots(doc).map((c) => `${c.x},${c.y}`))
  for (let i = 0; ; i++) {
    const p = { x: (i % 2) * 500, y: Math.floor(i / 2) * 280 }
    if (!at.has(`${p.x},${p.y}`)) return p
  }
}

// One key; undefined removes it, so it takes its default.
export const setPlot = (doc: Doc, name: string, key: string, value: unknown): Doc => edit(doc, name, (c) => {
  if (value !== undefined) return { ...c, [key]: value }
  const { [key]: _, ...rest } = c
  return rest as Plot
})
export const plotTaken = (doc: Doc, name: string) => plots(doc).some((c) => c.name === name)
export const renamePlot = (doc: Doc, old: string, name: string): Doc => edit(doc, old, (c) => ({ ...c, name }))
export const removePlots = (doc: Doc, names: string[]): Doc => withPlots(doc, plots(doc).filter((c) => !names.includes(c.name)))
export function duplicatePlot(doc: Doc, name: string): { doc: Doc; name: string } {
  const c = plots(doc).find((x) => x.name === name)!
  const copy = { ...c, name: fresh(name.replace(/_\d+$/, ''), plots(doc).map((x) => x.name)), x: (c.x ?? 0) + 30, y: (c.y ?? 0) + 30 }
  return { doc: withPlots(doc, [...plots(doc), copy]), name: copy.name }
}
// Moves charts by selection key, as moveElements does elements.
export function movePlots(doc: Doc, to: Record<string, { x: number; y: number }>): Doc {
  if (!plots(doc).some((c) => to[plotKey(c.name)])) return doc
  return withPlots(doc, plots(doc).map((c) => {
    const p = to[plotKey(c.name)]
    return p ? { ...c, x: round(p.x), y: round(p.y) } : c
  }))
}
export const resizePlot = (doc: Doc, name: string, b: { x: number; y: number; w: number; h: number }): Doc =>
  edit(doc, name, (c) => ({ ...c, x: round(b.x), y: round(b.y), w: round(b.w), h: round(b.h) }))

const series = (c: Plot): Series[] => (Array.isArray(c.series) ? c.series : [])
export const addSeries = (doc: Doc, name: string, source: string[]): Doc => edit(doc, name, (c) => ({ ...c, series: [...series(c), { source }] }))
export const removeSeries = (doc: Doc, name: string, i: number): Doc => edit(doc, name, (c) => ({ ...c, series: series(c).filter((_, j) => j !== i) }))
// One step up (-1) or down (+1); at an end, nothing changes.
export function moveSeries(doc: Doc, name: string, i: number, by: -1 | 1): Doc {
  return edit(doc, name, (c) => {
    const s = [...series(c)], j = i + by
    if (j < 0 || j >= s.length) return c
    ;[s[i], s[j]] = [s[j], s[i]]
    return { ...c, series: s }
  })
}
export const setSeries = (doc: Doc, name: string, i: number, key: string, value: unknown): Doc => edit(doc, name, (c) => ({
  ...c, series: series(c).map((s, j) => {
    if (j !== i) return s
    if (value !== undefined) return { ...s, [key]: value }
    const { [key]: _, ...rest } = s as any
    return rest
  }),
}))
