// Where things stand on an agent type's canvas (agent layer, stage 3): elements that have no x and
// y yet, and the floor on Main's canvas. Worked out for the screen only: nothing is written to the
// document until the user moves something.
import { extent } from '../floor/scene'
import { blocks, isCode, pools, type Doc } from './doc'
import { AGENT_LISTS, DATA_LABEL, elementKey, list, MAIN_LISTS, type List, type Owner } from './elements'
import { FLOOR_HEAD, FLOOR_PAD } from './Nodes'
import { spaceOf } from './space'

export const SCALE = 10 // canvas units per floor unit, when the space does not say
const KIND: Record<List, string> = { params: 'Parameter', vars: 'Variable', functions: 'Function', events: 'Event', populations: 'Population', data: 'Data' }

const short = (v: unknown): string => {
  const t = isCode(v) ? v.code : JSON.stringify(v)
  return t === undefined ? '' : t.length > 22 ? `${t.slice(0, 21)}…` : t
}

// A few words of what an element holds, for its node.
export function summary(l: List, e: Record<string, any>): string {
  if (l === 'data') {
    if (e.kind === 'dataset') return e.every !== undefined ? `every ${short(e.every)}` : 'filled by hand'
    if (e.kind === 'statistics') return e.continuous ? 'continuous' : 'samples'
    if (e.kind === 'histogram') return `${typeof e.bins === 'number' ? e.bins : 10} bins${e.low !== undefined && e.high !== undefined ? `, ${short(e.low)} to ${short(e.high)}` : ''}`
    return e.value !== undefined ? `= ${short(e.value)}` : ''
  }
  if (l === 'params') return `= ${short(e.default ?? null)}`
  if (l === 'vars') return `= ${short(e.initial ?? 0)}${e.traced === false ? ', not traced' : ''}`
  if (l === 'functions') return `(${e.args ?? ''})`
  if (l === 'populations') return `${e.agent ?? '?'}${typeof e.size === 'number' && e.size ? ` x ${e.size}` : ''}`
  const t = e.trigger ?? 'manual'
  return t === 'once' ? `at ${short(e.at)}` : t === 'cyclic' ? `every ${short(e.every)}` : t === 'rate' ? `rate ${short(e.rate)}` : 'manual'
}

export interface ElNode { key: string; list: List; name: string; kind: string; summary: string; x: number; y: number }

// Every element of `owner` as a node. Those with no place go in rows of five above Main's
// flowchart, or from the top left of an agent type's canvas.
export function elementNodes(doc: Doc, owner: Owner): ElNode[] {
  const lists = owner === null ? MAIN_LISTS : AGENT_LISTS
  const all = lists.flatMap((l) => list(doc, owner, l).map((e) => ({ l, e })))
  const placed = owner === null ? [...blocks(doc), ...pools(doc)].filter((i) => typeof i.x === 'number' && typeof i.y === 'number') : []
  const x0 = placed.length ? Math.min(...placed.map((i) => i.x!)) : 0
  const top = placed.length ? Math.min(...placed.map((i) => i.y!)) - 90 : 0
  let n = 0
  return all.map(({ l, e }) => {
    const has = typeof e.x === 'number' && typeof e.y === 'number'
    const i = has ? 0 : n++
    const at = has ? { x: e.x!, y: e.y! } : { x: x0 + (i % 5) * 170, y: owner === null ? top - 64 * Math.floor(i / 5) : 64 * Math.floor(i / 5) }
    return { key: elementKey(owner, l, e.name), list: l, name: e.name, kind: l === 'data' ? DATA_LABEL[e.kind] ?? 'Data' : KIND[l], summary: summary(l, e), ...at }
  })
}

export interface FloorBox { x: number; y: number; k: number; x0: number; y0: number; w: number; h: number }

// The floor's node on Main's canvas: its corner, scale, and size. Its origin (the canvas point of
// the floor's 0, 0) is the space's `origin`, or right of everything else on the canvas.
export function floorBox(doc: Doc): FloorBox | null {
  const sp = spaceOf(doc)
  if (!sp) return null
  const k = typeof sp.scale === 'number' && sp.scale > 0 ? sp.scale : SCALE
  const [x0, y0, x1, y1] = extent(sp)
  let origin = Array.isArray(sp.origin) && sp.origin.length === 2 ? (sp.origin as [number, number]) : null
  if (!origin) {
    const pts = [...[...blocks(doc), ...pools(doc)].map((i) => ({ x: i.x ?? 0, y: i.y ?? 0 })), ...elementNodes(doc, null)]
    origin = pts.length ? [Math.max(...pts.map((p) => p.x)) + 260 - x0 * k, Math.min(...pts.map((p) => p.y)) - y0 * k] : [0, 0]
  }
  return { x: origin[0] + x0 * k - FLOOR_PAD, y: origin[1] + y0 * k - FLOOR_PAD - FLOOR_HEAD, k, x0, y0, w: (x1 - x0) * k + 2 * FLOOR_PAD, h: (y1 - y0) * k + 2 * FLOOR_PAD }
}

// The origin that puts the floor's node at `at` (where it was dragged to).
export function originAt(b: FloorBox, at: { x: number; y: number }): [number, number] {
  return [Math.round(at.x - b.x0 * b.k + FLOOR_PAD), Math.round(at.y - b.y0 * b.k + FLOOR_PAD + FLOOR_HEAD)]
}

// Where the charts stand on Main's canvas (charts and data, stage 3): their own x and y are their
// place on the Dashboard, so on the canvas they keep that arrangement below everything else (blocks,
// pools, elements), from the left of them. Worked out on the screen only, as the floor's origin is
// when the space has none. ponytail: it follows the lowest node, so moving that node moves the charts.
export function chartOrigin(doc: Doc): { x: number; y: number } {
  const pts = [...[...blocks(doc), ...pools(doc)].map((i) => ({ x: i.x ?? 0, y: i.y ?? 0 })), ...elementNodes(doc, null)]
  if (!pts.length) return { x: 0, y: 0 }
  return { x: Math.min(...pts.map((p) => p.x)), y: Math.max(...pts.map((p) => p.y)) + 140 }
}
