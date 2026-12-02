// How the settings widgets read the shapes a model file may hold. Each `as...` gives the rows a
// widget shows, or null for a shape it does not know (the field then falls back to JSON text and
// is never rewritten).
import type { Ports } from './api'

const isObject = (v: unknown): v is Record<string, any> => typeof v === 'object' && v !== null && !Array.isArray(v)
const isNumber = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)
const unset = (v: unknown) => v === undefined || v === null

// A pool id or a list of them.
export function asPoolList(v: unknown): string[] | null {
  if (unset(v)) return []
  if (typeof v === 'string') return [v]
  return Array.isArray(v) && v.every((p) => typeof p === 'string') ? v : null
}

// A pool id (one unit of it) or {pool id: quantity}, in file order.
export function asQuantities(v: unknown): [string, number][] | null {
  if (unset(v)) return []
  if (typeof v === 'string') return [[v, 1]]
  if (!isObject(v) || !Object.values(v).every(isNumber)) return null
  return Object.entries(v) as [string, number][]
}

export const fromQuantities = (rows: [string, number][]): Record<string, number> | undefined => (rows.length ? Object.fromEntries(rows) : undefined)

// A list of [number, number] steps: a pool schedule or an arrival rate schedule.
export function asPairs(v: unknown): [number, number][] | null {
  if (unset(v)) return []
  return Array.isArray(v) && v.every((p) => Array.isArray(p) && p.length === 2 && p.every(isNumber)) ? (v as [number, number][]) : null
}

export function asNumbers(v: unknown): number[] | null {
  if (unset(v)) return []
  return Array.isArray(v) && v.every(isNumber) ? v : null
}

// Where a full block may send what it cannot take: every other block's inputs, as "block.port".
export function inputPorts(ports: Record<string, Ports>, self: string): string[] {
  return Object.entries(ports).filter(([id]) => id !== self).flatMap(([id, p]) => p.inputs.map((name) => `${id}.${name}`))
}

// The model's code is one string or a list of lines. The editor shows one text and writes lines,
// so the file reads and diffs line by line.
export function codeText(code: unknown): string | null {
  if (unset(code)) return ''
  if (typeof code === 'string') return code
  return Array.isArray(code) && code.every((l) => typeof l === 'string') ? code.join('\n') : null
}
export const codeLines = (text: string): string[] | undefined => (text.trim() === '' ? undefined : text.split('\n'))

export interface Var { name: string; initial?: number }
export function asVars(v: unknown): Var[] | null {
  if (unset(v)) return []
  const ok = (x: unknown) => isObject(x) && typeof x.name === 'string' && Object.keys(x).every((k) => k === 'name' || k === 'initial') && (x.initial === undefined || isNumber(x.initial))
  return Array.isArray(v) && v.every(ok) ? v : null
}

export interface EntityType { name: string; attrs?: Record<string, unknown> }
export function asEntities(v: unknown): EntityType[] | null {
  if (unset(v)) return []
  const ok = (x: unknown) => isObject(x) && typeof x.name === 'string' && Object.keys(x).every((k) => k === 'name' || k === 'attrs') && (x.attrs === undefined || isObject(x.attrs))
  return Array.isArray(v) && v.every(ok) ? v : null
}

// An attribute default as the text in its box, and back. Text that reads as JSON is that value
// (3, true, null, [1, 2]); anything else is the string itself. A string that would read as JSON
// is shown quoted, so "3" and 3 stay apart.
export function defaultText(v: unknown): string {
  if (typeof v !== 'string') return JSON.stringify(v)
  try {
    JSON.parse(v)
    return JSON.stringify(v)
  } catch {
    return v === '' ? '""' : v
  }
}
export function defaultValue(text: string): unknown {
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

// A name not in `taken`: base, base_2, base_3, ...
export function fresh(base: string, taken: string[]): string {
  for (let n = 1; ; n++) {
    const name = n === 1 ? base : `${base}_${n}`
    if (!taken.includes(name)) return name
  }
}

// A plain field value as the Python expression that means the same, for when a field is switched
// to code: the text starts as what the field already said. `kind` is the field's catalog kind.
export function toPython(v: unknown, kind: string): string {
  const pool = (id: string) => `model.pools[${JSON.stringify(id)}]`
  const poolish = kind === 'pools' || kind === 'quantities' || kind === 'alternatives'
  if (v === undefined || v === null) return 'None'
  if (typeof v === 'boolean') return v ? 'True' : 'False'
  if (typeof v === 'number') return String(v)
  if (typeof v === 'string') return poolish ? pool(v) : kind === 'entity' ? v : JSON.stringify(v)
  if (Array.isArray(v)) {
    const items = v.map((x) => toPython(x, kind === 'failures' ? 'time' : kind))
    return kind === 'failures' ? `(${items.join(', ')})` : `[${items.join(', ')}]`
  }
  if (isObject(v)) {
    if (typeof v.dist === 'string' && Array.isArray(v.args)) return `dist.${v.dist}(${v.args.map((a) => JSON.stringify(a)).join(', ')})`
    if (Array.isArray(v.rate_schedule)) return `dist.rate_schedule(${JSON.stringify(v.rate_schedule)}${v.period === undefined || v.period === null ? '' : `, ${v.period}`})`
    if (poolish) return `{${Object.entries(v).map(([id, n]) => `${pool(id)}: ${n}`).join(', ')}}`
  }
  return JSON.stringify(v) // ponytail: a shape with no Python spelling here (a reroute port); the user rewrites it
}
