// An experiment recipe (`<name>.vzexp.json`, the format `vz experiment` runs) and every edit the
// experiment page makes to it, as pure functions. Key order is kept: a metric's order is its column's,
// and an edit that changes nothing must give the recipe back as it was.
export type Mode = 'variation' | 'monte_carlo' | 'sensitivity'
export type Scalar = number | boolean
export interface Binding { kind: string; id?: string; path?: (string | number)[] }
export type Metric = [string, string, string] // scope, id ("" for system), metric
export type Sampler = { dist: 'uniform' | 'tri'; args: number[] } | { choices: Scalar[] }
export interface Recipe {
  vz_experiment: number; model: string; mode: Mode; until: number; warmup?: number; seed: number; replications: number
  inputs?: Record<string, Binding>; metrics: Record<string, Metric>; baseline?: Record<string, Scalar>
  grid?: Record<string, Scalar[]>; axes?: Record<string, Scalar[]>; sampling?: { draws: number; inputs: Record<string, Sampler> }
  [key: string]: unknown
}
export interface Choice { name: string; binding: Binding; value: Scalar; field: string }
export interface Choices {
  inputs: Choice[]
  metrics: { system: string[]; block: Record<string, string[]>; pool: Record<string, string[]>; var: Record<string, string[]>; population: Record<string, string[]>; data?: Record<string, string[]> }
}

export const MODES: Record<Mode, string> = { variation: 'Parameter Variation', monte_carlo: 'Monte Carlo', sensitivity: 'Sensitivity Analysis' }
const OWN = { variation: 'grid', sensitivity: 'axes' } as const // the value lists of these modes

// `obj` with `key` set to `value`: in its place when it is there, else after `after` (or at the end).
function put<T extends object>(obj: T, key: string, value: unknown, after?: string): T {
  const out: Record<string, unknown> = {}
  const entries = Object.entries(obj)
  if (key in obj) return Object.fromEntries(entries.map(([k, v]) => [k, k === key ? value : v])) as T
  for (const [k, v] of entries) {
    out[k] = v
    if (k === after) out[key] = value
  }
  if (!(key in out)) out[key] = value
  return out as T
}
function drop<T extends object>(obj: T, ...keys: string[]): T {
  return Object.fromEntries(Object.entries(obj).filter(([k]) => !keys.includes(k))) as T
}
function renameKey<V>(obj: Record<string, V>, from: string, to: string): Record<string, V> {
  return Object.fromEntries(Object.entries(obj).map(([k, v]) => [k === from ? to : k, v]))
}
const unique = (name: string, taken: string[]) => {
  let n = name, i = 1
  while (taken.includes(n)) n = `${name}_${++i}`
  return n
}

// A new recipe with the keys the shipped files have, in their order; `warmup` only once set.
export function newRecipe(mode: Mode, model: string, run: { until?: number; seed?: number; replications?: number } = {}): Recipe {
  const reps = run.replications ?? 10
  const r: Recipe = {
    vz_experiment: 1, model, mode, until: run.until ?? 1000, seed: run.seed ?? 1,
    replications: mode === 'monte_carlo' ? Math.max(2, reps) : reps, inputs: {}, metrics: {},
  }
  return mode === 'monte_carlo' ? r : { ...r, [OWN[mode]]: {} }
}

// until, warmup, seed, or replications. A warmup of 0 (or none) is left out, as `vz experiment` reads it.
export function setSetting(r: Recipe, key: 'until' | 'warmup' | 'seed' | 'replications', value: number): Recipe {
  if (key === 'warmup' && !value) return drop(r, 'warmup')
  return put(r, key, value, key === 'warmup' ? 'until' : undefined)
}

const lists = (r: Recipe) => (r.mode === 'monte_carlo' ? undefined : (r[OWN[r.mode]] as Record<string, Scalar[]> | undefined))

export function addInput(r: Recipe, choice: Choice, name = choice.name): { recipe: Recipe; name: string } {
  const n = unique(name.replace(/[^A-Za-z0-9_]/g, '_'), Object.keys(r.inputs ?? {}))
  let next = put(r, 'inputs', { ...(r.inputs ?? {}), [n]: choice.binding }, 'replications')
  if (next.mode !== 'monte_carlo') next = put(next, OWN[next.mode], { ...(lists(next) ?? {}), [n]: [choice.value] })
  return { recipe: next, name: n }
}

// Everywhere an input's name is a key: its declaration, its lists, its sampler, its baseline value.
const HOLDERS = ['grid', 'axes', 'baseline'] as const
export function renameInput(r: Recipe, from: string, to: string): Recipe {
  let next = put(r, 'inputs', renameKey(r.inputs ?? {}, from, to))
  for (const k of HOLDERS) if (next[k]) next = put(next, k, renameKey(next[k] as Record<string, unknown>, from, to))
  if (next.sampling) next = put(next, 'sampling', { ...next.sampling, inputs: renameKey(next.sampling.inputs, from, to) })
  return next
}
export function removeInput(r: Recipe, name: string): Recipe {
  let next = put(r, 'inputs', drop(r.inputs ?? {}, name))
  for (const k of HOLDERS) if (next[k]) next = put(next, k, drop(next[k] as Record<string, unknown>, name))
  if (next.baseline && !Object.keys(next.baseline).length) next = drop(next, 'baseline')
  if (next.sampling) next = setSampler(next, name, null)
  return next
}

// The value list of an input (Variation and Sensitivity).
export function setValues(r: Recipe, name: string, values: Scalar[]): Recipe {
  if (r.mode === 'monte_carlo') return r
  return put(r, OWN[r.mode], { ...(lists(r) ?? {}), [name]: values })
}

// A Monte Carlo input's sampler; null takes it back to fixed (over seeds). No sampled input, no sampling.
export function setSampler(r: Recipe, name: string, sampler: Sampler | null): Recipe {
  const inputs = { ...(r.sampling?.inputs ?? {}) }
  if (sampler) inputs[name] = sampler
  else delete inputs[name]
  if (!Object.keys(inputs).length) return drop(r, 'sampling')
  return put(r, 'sampling', { draws: r.sampling?.draws ?? 10, inputs })
}
export const setDraws = (r: Recipe, draws: number): Recipe => (r.sampling ? put(r, 'sampling', { ...r.sampling, draws }) : r)

// A mode switch keeps the inputs and metrics and the run settings. A value list moves between
// Variation and Sensitivity; going to either from Monte Carlo, each input starts at the model's value.
export function setMode(r: Recipe, mode: Mode, values: Record<string, Scalar>): Recipe {
  if (mode === r.mode) return r
  const had = lists(r)
  let next = drop(put(r, 'mode', mode), 'grid', 'axes', 'sampling')
  if (mode === 'monte_carlo') return put(next, 'replications', Math.max(2, next.replications))
  const own: Record<string, Scalar[]> = {}
  for (const name of Object.keys(r.inputs ?? {})) {
    if (had?.[name]) own[name] = had[name]
    else if (name in values) own[name] = [values[name]]
  }
  next = put(next, OWN[mode], own)
  return next
}

const same = (a: Scalar, b: Scalar) => typeof a === typeof b && a === b

// How many cases the recipe makes: the grid's product; the sensitivity baseline and each point off
// it (`values`: each input's value in the model, when the recipe has no baseline for it); the draws.
export function caseCount(r: Recipe, values: Record<string, Scalar>): number {
  if (r.mode === 'monte_carlo') return r.sampling?.draws ?? 1
  const l = Object.values(lists(r) ?? {})
  if (r.mode === 'variation') return l.length ? l.reduce((n, v) => n * v.length, 1) : 0
  return 1 + Object.entries(r.axes ?? {}).reduce((n, [name, vs]) => {
    const base = r.baseline?.[name] ?? values[name]
    return n + vs.filter((v) => base === undefined || !same(v, base)).length
  }, 0)
}

// from, to, step as a list (to is in when the steps land on it). Rounded to 12 digits so 1 + 2 * 0.1 is 1.2.
export function rangeList(from: number, to: number, step: number): number[] {
  if (!(step > 0) || ![from, to, step].every(Number.isFinite)) throw new Error('a range needs finite numbers and a step > 0')
  const n = Math.floor((to - from) / step + 1e-9) + 1
  if (n > 1000) throw new Error(`${n} values: a range gives at most 1000`)
  return Array.from({ length: Math.max(0, n) }, (_, i) => +(from + i * step).toPrecision(12))
}

// A typed list: numbers or true and false, by commas or spaces.
export function parseList(text: string): Scalar[] {
  return text.split(/[\s,]+/).filter(Boolean).map((t) => {
    if (t === 'true' || t === 'false') return t === 'true'
    const v = Number(t)
    if (!Number.isFinite(v)) throw new Error(`${t} is not a number or a flag`)
    return v
  })
}

export const metricName = (_scope: string, id: string, metric: string) => `${id ? `${id}_` : ''}${metric}`.replace(/[^A-Za-z0-9_]/g, '_')
export function addMetric(r: Recipe, scope: string, id: string, metric: string, name = metricName(scope, id, metric)): { recipe: Recipe; name: string } {
  const n = unique(name, Object.keys(r.metrics))
  return { recipe: put(r, 'metrics', { ...r.metrics, [n]: [scope, scope === 'system' ? '' : id, metric] }), name: n }
}
export const renameMetric = (r: Recipe, from: string, to: string): Recipe => put(r, 'metrics', renameKey(r.metrics, from, to))
export const removeMetric = (r: Recipe, name: string): Recipe => put(r, 'metrics', drop(r.metrics, name))

// What a binding reaches, in a line: `pool doctors schedule[0][1]`, `param multiplier`.
export function bindingLabel(b: Binding): string {
  if (b.kind === 'param') return `param ${b.id}`
  const path = (b.path ?? []).map((p, i) => (typeof p === 'number' ? `[${p}]` : `${i ? '.' : ''}${p}`)).join('')
  return [b.kind, b.id, path].filter(Boolean).join(' ')
}
const canon = (v: unknown): string => (v && typeof v === 'object' && !Array.isArray(v)
  ? `{${Object.keys(v).sort().map((k) => `${JSON.stringify(k)}:${canon((v as Record<string, unknown>)[k])}`).join(',')}}`
  : Array.isArray(v) ? `[${v.map(canon).join(',')}]` : JSON.stringify(v))
export const choiceFor = (choices: Choice[], b: Binding) => choices.find((c) => canon(c.binding) === canon(b))

// How a run is going, in words: "case 3 of 5, replication 12 of 30".
export function progress(s: { cases?: number; case?: number; rep?: number; reps?: number }): string {
  if (s.cases === undefined) return 'starting'
  return `case ${(s.case ?? 0) + 1} of ${s.cases}, replication ${(s.rep ?? 0) + 1} of ${s.reps}`
}

// What the page draws per metric of a kept result (`/api/experiment/result`).
type Stat = { mean: number | null; lo: number | null; hi: number | null }
interface ResultData {
  settings: { mode: string }
  cases: { case: number; inputs: Record<string, unknown>; summary: Record<string, Stat> }[]
  distributions: Record<string, { p05: number | null; p95: number | null; histogram: { lo: number; hi: number; counts: number[] } | null }> | null
  swings: Record<string, { base: number | null; axes: { axis: string; low: number | null; high: number | null }[] }> | null
}
export type View =
  | { kind: 'line'; input: string; x: number[]; mean: (number | null)[]; lo: (number | null)[]; hi: (number | null)[] }
  | { kind: 'bars'; labels: string[]; mean: (number | null)[]; lo: (number | null)[]; hi: (number | null)[] }
  | { kind: 'histogram'; lo: number; hi: number; counts: number[]; mean: number | null; p05: number | null; p95: number | null }
  | { kind: 'tornado'; base: number | null; bars: { axis: string; low: number; high: number }[] }
  | { kind: 'none' }

// Variation: the mean and its interval against the one input that varies (a line, when it is a
// number), or per case (bars). Monte Carlo: the histogram, the mean, the 5 and 95 percent marks.
// Sensitivity: the tornado, widest swing first (as the server sorts it).
export function resultViews(r: ResultData): Record<string, View> {
  const metrics = Object.keys(r.cases[0]?.summary ?? r.swings ?? r.distributions ?? {})
  const out: Record<string, View> = {}
  for (const m of metrics) {
    if (r.settings.mode === 'sensitivity') {
      const sw = r.swings?.[m]
      out[m] = { kind: 'tornado', base: sw?.base ?? null,
        bars: (sw?.axes ?? []).filter((a) => a.low !== null && a.high !== null).map((a) => ({ axis: a.axis, low: a.low!, high: a.high! })) }
    } else if (r.settings.mode === 'monte_carlo') {
      const d = r.distributions?.[m]
      const means = r.cases.map((c) => c.summary[m]?.mean).filter((v): v is number => v !== null && v !== undefined)
      out[m] = d?.histogram
        ? { kind: 'histogram', ...d.histogram, mean: means.length ? means.reduce((a, b) => a + b, 0) / means.length : null, p05: d.p05, p95: d.p95 }
        : { kind: 'none' }
    } else {
      const names = Object.keys(r.cases[0]?.inputs ?? {})
      const varied = names.filter((n) => new Set(r.cases.map((c) => JSON.stringify(c.inputs[n]))).size > 1)
      const stat = (cs: typeof r.cases, k: keyof Stat) => cs.map((c) => c.summary[m]?.[k] ?? null)
      if (varied.length === 1 && r.cases.every((c) => typeof c.inputs[varied[0]] === 'number')) {
        const cs = [...r.cases].sort((a, b) => (a.inputs[varied[0]] as number) - (b.inputs[varied[0]] as number))
        out[m] = { kind: 'line', input: varied[0], x: cs.map((c) => c.inputs[varied[0]] as number), mean: stat(cs, 'mean'), lo: stat(cs, 'lo'), hi: stat(cs, 'hi') }
      } else {
        const shown = varied.length ? varied : names
        out[m] = { kind: 'bars', labels: r.cases.map((c) => shown.map((n) => `${n}=${JSON.stringify(c.inputs[n])}`).join(' ') || `case ${c.case}`),
          mean: stat(r.cases, 'mean'), lo: stat(r.cases, 'lo'), hi: stat(r.cases, 'hi') }
      }
    }
  }
  return out
}

// A Variation line's x ticks: the tested values themselves when there are 12 or fewer (no 1.02,
// 1.04 between a grid of 1, 1.1, 1.2); more than that, the chart picks its own.
export const lineTicks = (x: number[]): number[] | null => (x.length <= 12 ? x : null)
