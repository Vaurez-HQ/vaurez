import ELK from 'elkjs/lib/elk.bundled.js'
import type { State } from './replay'

export const NODE_W = 160
export const NODE_H = 76

export interface Block { id: string; type: string; options?: Record<string, number>[]; [k: string]: any }
export interface Conn { from: string; out: string; to: string; in: string }
export interface Graph { blocks: Block[]; connections: Conn[]; pools?: any[]; space?: any; populations?: { name: string; agent: string }[] }
export interface Pt { x: number; y: number }
export interface LayoutNode { id: string; x: number; y: number; w: number; h: number }
export interface LayoutEdge extends Conn { points: Pt[] }
export interface Layout { nodes: LayoutNode[]; edges: LayoutEdge[] }
export interface Counts { contents: number; blocked: number; busy?: number; total?: number; failed?: number; open?: boolean }

// `at`: where the editor put blocks (`vz edit` replays the document that was run). Those blocks sit
// there; the rest keep the automatic place. With any given, every line is redrawn as a right-angle
// path from the right middle of one block to the left middle of the next.
// ponytail: elbow lines may cross blocks; route them (ELK with fixed positions) if that gets ugly
export async function layout(graph: Graph, at?: Record<string, Pt>): Promise<Layout> {
  const auto = await elkLayout(graph)
  if (!at || !Object.keys(at).length) return auto
  const nodes = auto.nodes.map((n) => (at[n.id] ? { ...n, x: at[n.id].x, y: at[n.id].y } : n))
  const byId = new Map(nodes.map((n) => [n.id, n]))
  const edges = auto.edges.map((e) => {
    const f = byId.get(e.from)
    const t = byId.get(e.to)
    if (!f || !t) return e
    const a = { x: f.x + f.w, y: f.y + f.h / 2 }
    const b = { x: t.x, y: t.y + t.h / 2 }
    const mid = (a.x + b.x) / 2
    return { ...e, points: [a, { x: mid, y: a.y }, { x: mid, y: b.y }, b] }
  })
  return { nodes, edges }
}

async function elkLayout(graph: Graph): Promise<Layout> {
  const elk = new ELK()
  const res = await elk.layout({
    id: 'root',
    layoutOptions: { 'elk.algorithm': 'layered', 'elk.direction': 'RIGHT', 'elk.spacing.nodeNode': '40', 'elk.layered.spacing.nodeNodeBetweenLayers': '60' },
    children: graph.blocks.map((b) => ({ id: b.id, width: NODE_W, height: NODE_H })),
    edges: graph.connections.map((c, i) => ({ id: String(i), sources: [c.from], targets: [c.to] })),
  })
  const nodes = (res.children ?? []).map((n) => ({ id: n.id, x: n.x ?? 0, y: n.y ?? 0, w: n.width ?? NODE_W, h: n.height ?? NODE_H }))
  const edges = graph.connections.map((c, i) => {
    const sec = (res.edges as any[] | undefined)?.find((e) => e.id === String(i))?.sections?.[0]
    const points: Pt[] = sec ? [sec.startPoint, ...(sec.bendPoints ?? []), sec.endPoint] : []
    return { ...c, points: points.map((p) => ({ x: p.x, y: p.y })) }
  })
  return { nodes, edges }
}

export function counters(state: State, graph: Graph): Record<string, Counts> {
  const out: Record<string, Counts> = {}
  const contents: Record<string, string[]> = {}
  for (const [e, w] of Object.entries(state.where)) if (typeof w === 'string') (contents[w] ??= []).push(e)
  const blocked: Record<string, number> = {}
  for (const w of Object.values(state.blocked)) if (w) blocked[w] = (blocked[w] ?? 0) + 1
  for (const b of graph.blocks) {
    const here = contents[b.id] ?? []
    const c: Counts = { contents: here.length, blocked: blocked[b.id] ?? 0 }
    if (b.options) {
      const pools = new Set(b.options.flatMap((o) => Object.keys(o)))
      const mine = new Set(here)
      c.busy = 0
      c.total = 0
      c.failed = 0
      for (const p of pools) {
        const pool = state.pools[p]
        if (!pool) continue
        c.total += pool.capacity
        c.failed += pool.failed.length
        // A Seize sends the entity on after the grant, so its holder sits downstream: count units held, not holders here.
        if (b.type === 'Seize') c.busy += Object.keys(pool.busy).length
        else for (const e of Object.values(pool.busy)) if (mine.has(String(e))) c.busy++
      }
    }
    if (b.id in state.gates) c.open = state.gates[b.id]
    out[b.id] = c
  }
  return out
}
