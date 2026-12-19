// The editor's state is the model document itself (docs/superpowers/specs/2026-12-02-editor-design.md).
// Every edit here is a pure function from a document to a new one; undo is a list of documents.

import { follow } from './follow'

export interface Item { id: string; type?: string; x?: number; y?: number; [key: string]: any }
export interface Conn { from: string; out: string; to: string; in: string }
export interface Doc { blocks?: Item[]; pools?: Item[]; connections?: Conn[]; [key: string]: any }
export interface Problem { where: string; message: string; warning?: boolean } // a warning (an unreachable state) does not stop a run

const isObject = (v: unknown): v is Record<string, any> => typeof v === 'object' && v !== null && !Array.isArray(v)
export const isCode = (v: unknown): v is { code: string } => isObject(v) && Object.keys(v).length === 1 && typeof v.code === 'string'

export const blocks = (doc: Doc): Item[] => doc.blocks ?? []
export const pools = (doc: Doc): Item[] => doc.pools ?? []
export const conns = (doc: Doc): Conn[] => doc.connections ?? []
export const find = (doc: Doc, id: string): Item | undefined => [...blocks(doc), ...pools(doc)].find((i) => i.id === id)
export const isPool = (doc: Doc, id: string): boolean => pools(doc).some((p) => p.id === id)

// Why the canvas cannot show this document, or null. The editor edits only a document whose lists
// are lists of objects with distinct string ids; anything else it would have to guess at.
export function broken(doc: unknown): string | null {
  if (!isObject(doc)) return 'the file does not hold a JSON object'
  const seen = new Set<string>()
  for (const key of ['pools', 'blocks']) {
    const list = doc[key] ?? []
    if (!Array.isArray(list)) return `${key} is not a list`
    for (const [i, item] of list.entries()) {
      if (!isObject(item) || typeof item.id !== 'string' || !item.id) return `${key}[${i}] has no id`
      if (seen.has(item.id)) return `the id ${item.id} is used twice`
      seen.add(item.id)
    }
  }
  const list = doc.connections ?? []
  if (!Array.isArray(list) || !list.every(isObject)) return 'connections is not a list of objects'
  return null
}

// "SelectOutput" gives select_output, then select_output_2 when that is taken.
export function newId(doc: Doc, type: string): string {
  const base = type.replace(/([a-z])([A-Z])/g, '$1_$2').toLowerCase()
  const taken = new Set([...blocks(doc), ...pools(doc)].map((i) => i.id))
  for (let n = 1; ; n++) {
    const id = n === 1 ? base : `${base}_${n}`
    if (!taken.has(id)) return id
  }
}

const at = (x: number, y: number) => ({ x: Math.round(x), y: Math.round(y) })

export function addBlock(doc: Doc, type: string, x: number, y: number, fields: Record<string, any> = {}): Doc {
  return { ...doc, blocks: [...blocks(doc), { id: newId(doc, type), type, ...at(x, y), ...fields }] }
}

export function addPool(doc: Doc, x: number, y: number): Doc {
  return { ...doc, pools: [...pools(doc), { id: newId(doc, 'pool'), capacity: 1, ...at(x, y) }] }
}

// A removed block takes its connections with it. A removed pool leaves its references: they show
// as problems, and the editor does not delete what the user did not delete.
export function remove(doc: Doc, ids: string[]): Doc {
  const gone = new Set(ids)
  const out: Doc = { ...doc, blocks: blocks(doc).filter((b) => !gone.has(b.id)) }
  if (doc.pools) out.pools = pools(doc).filter((p) => !gone.has(p.id))
  if (doc.connections) out.connections = conns(doc).filter((c) => !gone.has(c.from) && !gone.has(c.to))
  return out
}

// The fields that hold pool ids as data (the catalog's pools, quantities, alternatives, and release).
// ponytail: named here, not read from the catalog; a new pool-holding field must be added by hand.
const POOL_FIELDS = ['resources', 'alternatives', 'release', 'signal_on']

function renamePool(value: any, old: string, id: string): any {
  if (value === old) return id
  if (Array.isArray(value)) return value.map((v) => renamePool(v, old, id))
  if (isObject(value) && !isCode(value)) return Object.fromEntries(Object.entries(value).map(([k, v]) => [k === old ? id : k, v]))
  return value
}

// Renames a block or pool everywhere the document refers to it as data. Code is text and is not touched.
export function rename(doc: Doc, old: string, id: string): Doc {
  if (old === id) return doc
  const wasPool = isPool(doc, old)
  const fix = (item: Item): Item => {
    let out = item.id === old ? { ...item, id } : item
    if (wasPool) {
      for (const key of POOL_FIELDS) {
        if (key in out) out = { ...out, [key]: renamePool(out[key], old, id) }
      }
    } else if (isObject(out.on_full) && typeof out.on_full.port === 'string' && out.on_full.port.startsWith(`${old}.`)) {
      out = { ...out, on_full: { ...out.on_full, port: id + out.on_full.port.slice(old.length) } }
    }
    return out
  }
  const out: Doc = { ...doc, blocks: blocks(doc).map(fix) }
  if (doc.pools) out.pools = pools(doc).map((p) => (p.id === old ? { ...p, id } : p))
  if (doc.connections && !wasPool) {
    out.connections = conns(doc).map((c) => (c.from === old || c.to === old ? { ...c, from: c.from === old ? id : c.from, to: c.to === old ? id : c.to } : c))
  }
  return follow(out, wasPool ? 'pool' : 'block', old, id) // and chart sources, and the floor's Chart shapes
}

// Does any code in the document name this id as a whole word? Rename cannot follow those.
export function codeMentions(doc: Doc, id: string): boolean {
  const word = new RegExp(`(^|[^A-Za-z0-9_])${id.replace(/[^A-Za-z0-9_]/g, '\\$&')}($|[^A-Za-z0-9_])`)
  const texts = [typeof doc.code === 'string' ? doc.code : '']
  for (const item of [...blocks(doc), ...pools(doc)]) {
    for (const v of Object.values(item)) if (isCode(v)) texts.push(v.code)
  }
  return texts.some((t) => word.test(t))
}

// Does the document hold Python (the code block, or any field written as code)? Running it runs that code.
export function hasCode(doc: Doc): boolean {
  return doc.code !== undefined || [...blocks(doc), ...pools(doc)].some((item) => Object.values(item).some(isCode))
}

// An output connects to one input: connecting it again replaces the old connection.
export function connect(doc: Doc, from: string, out: string, to: string, inp: string): Doc {
  return { ...doc, connections: [...conns(doc).filter((c) => !(c.from === from && c.out === out)), { from, out, to, in: inp }] }
}

export function disconnect(doc: Doc, indexes: number[]): Doc {
  const gone = new Set(indexes)
  return { ...doc, connections: conns(doc).filter((_, i) => !gone.has(i)) }
}

// Sets one field of a block or pool; undefined removes the key, so the field takes the Python default.
export function setField(doc: Doc, id: string, key: string, value: any): Doc {
  const fix = (item: Item): Item => {
    if (item.id !== id) return item
    if (value !== undefined) return { ...item, [key]: value }
    const { [key]: _, ...rest } = item
    return rest as Item
  }
  const out: Doc = { ...doc, blocks: blocks(doc).map(fix) }
  if (doc.pools) out.pools = pools(doc).map(fix)
  return out
}

export function setTop(doc: Doc, key: string, value: any): Doc {
  if (value !== undefined) return { ...doc, [key]: value }
  const { [key]: _, ...rest } = doc
  return rest
}

export function move(doc: Doc, to: Record<string, { x: number; y: number }>): Doc {
  const fix = (item: Item): Item => (to[item.id] ? { ...item, ...at(to[item.id].x, to[item.id].y) } : item)
  const out: Doc = { ...doc, blocks: blocks(doc).map(fix) }
  if (doc.pools) out.pools = pools(doc).map(fix)
  return out
}

// A copy of some blocks and pools, with the connections that run between the copied blocks.
export interface Clip { blocks: Item[]; pools: Item[]; connections: Conn[] }

export function copyOf(doc: Doc, ids: string[]): Clip {
  const picked = new Set(ids)
  const bs = blocks(doc).filter((b) => picked.has(b.id))
  const inside = new Set(bs.map((b) => b.id))
  return { blocks: bs, pools: pools(doc).filter((p) => picked.has(p.id)), connections: conns(doc).filter((c) => inside.has(c.from) && inside.has(c.to)) }
}

// Adds a clip under fresh ids, moved by (dx, dy). A pasted block keeps using the pools it named:
// a copy of a desk draws on the same staff. Returns the new ids, in order, to select them.
export function paste(doc: Doc, clip: Clip, dx: number, dy: number): { doc: Doc; ids: string[] } {
  const names: Record<string, string> = {}
  let out = doc
  const add = (item: Item, key: 'blocks' | 'pools', base: string) => {
    const id = newId(out, base)
    names[item.id] = id
    out = { ...out, [key]: [...(out[key] ?? []), { ...item, id, ...at((item.x ?? 0) + dx, (item.y ?? 0) + dy) }] }
  }
  for (const p of clip.pools) add(p, 'pools', 'pool')
  for (const b of clip.blocks) add(b, 'blocks', b.type ?? 'block')
  if (clip.connections.length) {
    out = { ...out, connections: [...conns(out), ...clip.connections.map((c) => ({ ...c, from: names[c.from], to: names[c.to] }))] }
  }
  return { doc: out, ids: Object.values(names) }
}

// What a problem points at: a node (and the field), a connection, or the model itself.
// ponytail: reads `where` text; a block whose id is a top-level key (run, vars) would take the
// model's problems. A structured path from the server is the upgrade.
export function target(doc: Doc, where: string): { node?: string; field?: string; edge?: number } {
  const edge = /^connections\[(\d+)\]/.exec(where)
  if (edge) return { edge: Number(edge[1]) }
  const listed = /^(blocks|pools)\[(\d+)\]/.exec(where)
  if (listed) return { node: (listed[1] === 'blocks' ? blocks(doc) : pools(doc))[Number(listed[2])]?.id }
  const [first, field] = where.split('.')
  return find(doc, first) ? { node: first, field } : {}
}

export interface History { past: Doc[]; doc: Doc; future: Doc[] }
const DEPTH = 200

export const start = (doc: Doc): History => ({ past: [], doc, future: [] })
export const commit = (h: History, doc: Doc): History => (doc === h.doc ? h : { past: [...h.past, h.doc].slice(-DEPTH), doc, future: [] })
export const undo = (h: History): History => (h.past.length ? { past: h.past.slice(0, -1), doc: h.past[h.past.length - 1], future: [h.doc, ...h.future] } : h)
export const redo = (h: History): History => (h.future.length ? { past: [...h.past, h.doc], doc: h.future[0], future: h.future.slice(1) } : h)
