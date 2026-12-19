// Main's elements and agent types (agent layer, stage 3): every edit a pure function from a
// document to a new one, as doc.ts does for blocks. Keys are the model file's (stage 1):
// params, vars, functions, events, populations, and agents.
import { blocks, pools, type Doc } from './doc'
import { follow } from './follow'

export type List = 'params' | 'vars' | 'functions' | 'events' | 'populations' | 'data'
export type Owner = string | null // null: Main; else an agent type's name
export interface El { name: string; x?: number; y?: number; [key: string]: any }

export const MAIN_LISTS: List[] = ['populations', 'params', 'vars', 'functions', 'events', 'data']
export const AGENT_LISTS: List[] = ['params', 'vars', 'functions', 'events', 'data']
// The catalog's element kind and the name a new one starts with.
export const KIND: Record<List, string> = { params: 'param', vars: 'var', functions: 'function', events: 'event', populations: 'population', data: 'data' }
const BASE: Record<List, string> = { params: 'parameter', vars: 'variable', functions: 'function', events: 'event', populations: 'population', data: 'data' }
// Data elements (charts and data, stage 3): the palette's name of each kind, and a new one's first name.
export const DATA_KINDS: Record<string, string> = { 'Data Set': 'dataset', Statistics: 'statistics', 'Histogram Data': 'histogram', Output: 'output' }
export const DATA_LABEL: Record<string, string> = Object.fromEntries(Object.entries(DATA_KINDS).map(([k, v]) => [v, k]))
const DATA_BASE: Record<string, string> = { dataset: 'dataset', statistics: 'statistics', histogram: 'histogram_data', output: 'output' }
export const TRIGGER_KEYS: Record<string, string[]> = { once: ['at'], cyclic: ['every', 'first'], rate: ['rate'], manual: [] }
const TIMES = ['at', 'first', 'every', 'rate']
const NEEDS: Record<string, [string, number] | null> = { once: ['at', 0], cyclic: ['every', 1], rate: ['rate', 1], manual: null }

const arr = (v: unknown): El[] => (Array.isArray(v) ? v : [])
const at = (x: number, y: number) => ({ x: Math.round(x), y: Math.round(y) })

export const agentTypes = (doc: Doc): El[] => arr(doc.agents)
const agentAt = (doc: Doc, owner: string) => agentTypes(doc).findIndex((a) => a.name === owner)

export function list(doc: Doc, owner: Owner, l: List): El[] {
  if (owner === null) return arr(doc[l])
  return arr(agentTypes(doc)[agentAt(doc, owner)]?.[l])
}

function withList(doc: Doc, owner: Owner, l: List, items: El[]): Doc {
  if (owner === null) return { ...doc, [l]: items }
  return { ...doc, agents: agentTypes(doc).map((a) => (a.name === owner ? { ...a, [l]: items } : a)) }
}

// Names in one scope: Main's elements share theirs with blocks and pools; an agent type's are its own.
function taken(doc: Doc, owner: Owner): string[] {
  const lists = owner === null ? MAIN_LISTS : AGENT_LISTS
  const own = lists.flatMap((l) => list(doc, owner, l).map((e) => e.name))
  return owner === null ? [...own, ...blocks(doc).map((b) => b.id), ...pools(doc).map((p) => p.id)] : own
}

// Whether `name` is already used in the scope of `owner`: edits find an element by name, so two
// of one name could not be told apart.
export const nameTaken = (doc: Doc, owner: Owner, name: string): boolean => taken(doc, owner).includes(name)
// Agent types and entity types share their names.
export const typeTaken = (doc: Doc, name: string): boolean => [...agentTypes(doc), ...arr(doc.entities)].some((t) => t.name === name)

export function fresh(base: string, names: string[]): string {
  for (let n = 1; ; n++) {
    const name = n === 1 ? base : `${base}_${n}`
    if (!names.includes(name)) return name
  }
}

function starts(doc: Doc, l: List, kind?: string): Record<string, unknown> {
  if (l === 'data') return { kind, ...(kind === 'histogram' ? { bins: 10 } : kind === 'output' ? { value: { code: '0' } } : {}) }
  if (l === 'params') return { default: 0 }
  if (l === 'vars') return { initial: 0 }
  if (l === 'functions') return { args: '', body: 'pass' }
  if (l === 'events') return { trigger: 'cyclic', every: 1, action: 'pass' }
  const first = agentTypes(doc)[0]?.name
  return { ...(first ? { agent: first } : {}), size: 0 }
}

// `kind`: a data element's (dataset, statistics, histogram, output).
export function addElement(doc: Doc, owner: Owner, l: List, x: number, y: number, kind?: string): { doc: Doc; name: string } {
  const name = fresh(l === 'data' ? DATA_BASE[kind ?? ''] ?? 'data' : BASE[l], taken(doc, owner))
  return { doc: withList(doc, owner, l, [...list(doc, owner, l), { name, ...starts(doc, l, kind), ...at(x, y) }]), name }
}

const edit = (doc: Doc, owner: Owner, l: List, name: string, fix: (e: El) => El) =>
  withList(doc, owner, l, list(doc, owner, l).map((e) => (e.name === name ? fix(e) : e)))

// One field; undefined removes the key, so it takes its default.
export function setElement(doc: Doc, owner: Owner, l: List, name: string, key: string, value: unknown): Doc {
  return edit(doc, owner, l, name, (e) => {
    if (value !== undefined) return { ...e, [key]: value }
    const { [key]: _, ...rest } = e
    return rest as El
  })
}

// Code that names it is text and is not changed, as for blocks.
// Chart sources and the floor's Chart shapes that name it follow (a var or population of Main, any data element).
export function renameElement(doc: Doc, owner: Owner, l: List, old: string, name: string): Doc {
  const out = edit(doc, owner, l, old, (e) => ({ ...e, name }))
  const what = l === 'data' ? 'data' : owner === null && l === 'vars' ? 'var' : owner === null && l === 'populations' ? 'population' : null
  return what ? follow(out, what, old, name) : out
}

export const removeElement = (doc: Doc, owner: Owner, l: List, name: string): Doc =>
  withList(doc, owner, l, list(doc, owner, l).filter((e) => e.name !== name))

export function duplicateElement(doc: Doc, owner: Owner, l: List, name: string): { doc: Doc; name: string } {
  const e = list(doc, owner, l).find((x) => x.name === name)!
  const copy = { ...e, name: fresh(name.replace(/_\d+$/, ''), taken(doc, owner)), ...at((e.x ?? 0) + 30, (e.y ?? 0) + 30) }
  return { doc: withList(doc, owner, l, [...list(doc, owner, l), copy]), name: copy.name }
}

// Moves elements by selection key (`params.rate`, or `agents.A.vars.leg` for an agent type's).
export function moveElements(doc: Doc, owner: Owner, to: Record<string, { x: number; y: number }>): Doc {
  let out = doc
  for (const l of owner === null ? MAIN_LISTS : AGENT_LISTS) {
    if (list(doc, owner, l).some((e) => to[elementKey(owner, l, e.name)])) {
      out = withList(out, owner, l, list(out, owner, l).map((e) => {
        const p = to[elementKey(owner, l, e.name)]
        return p ? { ...e, ...at(p.x, p.y) } : e
      }))
    }
  }
  return out
}

// A new trigger keeps only the times it takes, and gets the one it cannot do without.
export function setTrigger(doc: Doc, owner: Owner, name: string, trigger: string): Doc {
  return edit(doc, owner, 'events', name, (e) => {
    const out: El = { name: e.name, trigger }
    for (const [k, v] of Object.entries(e)) {
      if (k === 'name' || k === 'trigger') continue
      if (!TIMES.includes(k)) out[k] = v
      else if (TRIGGER_KEYS[trigger]?.includes(k)) out[k] = v
    }
    const need = NEEDS[trigger]
    if (need && !(need[0] in out)) {
      const rest = { ...out }
      const ordered: El = { name: e.name, trigger, [need[0]]: need[1] } // the time first, as a file writes it
      for (const [k, v] of Object.entries(rest)) if (!(k in ordered)) ordered[k] = v
      return ordered
    }
    return out
  })
}

export function addAgentType(doc: Doc): { doc: Doc; name: string } {
  const names = [...agentTypes(doc).map((a) => a.name), ...arr(doc.entities).map((e) => e.name)]
  const name = fresh('MyAgent', names) // AnyLogic's own first name; `Agent` is taken by the code namespace (vz.Agent)
  return { doc: { ...doc, agents: [...agentTypes(doc), { name }] }, name }
}

export function setAgentType(doc: Doc, name: string, key: string, value: unknown): Doc {
  return {
    ...doc,
    agents: agentTypes(doc).map((a) => {
      if (a.name !== name) return a
      if (value !== undefined) return { ...a, [key]: value }
      const { [key]: _, ...rest } = a
      return rest as El
    }),
  }
}

// The populations that hold it follow the new name.
export function renameAgentType(doc: Doc, old: string, name: string): Doc {
  const out: Doc = { ...doc, agents: agentTypes(doc).map((a) => (a.name === old ? { ...a, name } : a)) }
  if (Array.isArray(doc.populations)) out.populations = arr(doc.populations).map((p) => (p.agent === old ? { ...p, agent: name } : p))
  return out
}

// Its populations are left: they show as problems, and the editor does not delete what the user did not.
export const removeAgentType = (doc: Doc, name: string): Doc => ({ ...doc, agents: agentTypes(doc).filter((a) => a.name !== name) })

// What the canvas, the tree, and the panel call an element.
export const elementKey = (owner: Owner, l: List, name: string) => (owner === null ? `${l}.${name}` : `agents.${owner}.${l}.${name}`)
const LISTS = new Set<string>(MAIN_LISTS)

// A selection key, or a problem's `where` (which may go on to a field), as what it names.
export function parseKey(key: string): { owner: Owner; list: List; name: string } | { agent: string } | null {
  const parts = key.split('.')
  if (parts[0] === 'agents' && parts.length >= 2) {
    if (parts.length >= 4 && LISTS.has(parts[2])) return { owner: parts[1], list: parts[2] as List, name: parts[3] }
    return { agent: parts[1] }
  }
  if (parts.length >= 2 && LISTS.has(parts[0])) return { owner: null, list: parts[0] as List, name: parts[1] }
  return null
}
