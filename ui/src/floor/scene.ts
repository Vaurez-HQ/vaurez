// State and a time in, what to draw out: a figure for each entity that is somewhere, a unit for
// each resource unit of a placed pool. No DOM, no clock of its own: scrubbing redraws from here.
import type { State, Walk } from '../replay'
import { length, maps, pointAt, routePoints, slotPoint, xy, type PlaceDoc, type Pt, type SpaceDoc } from './geometry'

export interface Figure { eid: number; x: number; y: number; heading: number; walking: boolean; blocked: boolean; type: string | null; attrs: Record<string, any> }
export interface Unit { pool: string; index: number; x: number; y: number; busy: boolean; failed: boolean }
export interface Scene { figures: Figure[]; units: Unit[]; counts: Record<string, number> }

// How far apart figures stand, in the space's unit.
// ponytail: guessed from the drawing (the tightest line, else the extent); stage 3 gives a shape its own size
export function stepOf(space: SpaceDoc): number {
  const gaps = space.places.filter((p) => p.kind === 'line').map((p) => p.spacing ?? 1)
  if (gaps.length) return Math.min(...gaps)
  const [x0, y0, x1, y1] = extent(space)
  return Math.max(x1 - x0, y1 - y0, 1) / 60
}

export function extent(space: SpaceDoc): [number, number, number, number] {
  const pts: Pt[] = [[0, 0]]
  if (space.width && space.height) pts.push([space.width, space.height])
  for (const p of space.places) {
    if (p.kind === 'area') pts.push([p.x!, p.y!], [p.x! + p.w!, p.y! + p.h!])
    else if (p.kind === 'point') pts.push([p.x!, p.y!])
    else pts.push(...p.points!)
    pts.push(...(p.spots ?? []))
  }
  for (const p of maps(space).paths.values()) pts.push(...p.pts)
  for (const w of space.walls ?? []) pts.push(...w.points)
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1])
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]
}

const walkingAt = (w: Walk | undefined, t: number) => !!w && w[6] === null && t < w[0] + w[1]

// The fill of a figure's statechart state, when its type has state fills (the header's
// statechart_fills, each chart with one in declaration order: the first gives the figure's);
// null otherwise, and the figure keeps its colour.
// A type's charts with fills, as a list: a stage 2 trace wrote one object (its first chart's).
export function fillsOf(graph: any, type: string): { chart: string; fills: Record<string, string> }[] {
  const v = graph?.statechart_fills?.[type]
  return Array.isArray(v) ? v : v ? [v] : []
}

export function stateFill(graph: any, type: string | null, attrs: Record<string, any>): string | null {
  const own = type === null ? undefined : fillsOf(graph, type)[0]
  return own?.fills[attrs[own.chart]] ?? null
}

// The floor legend's state entries: each state of each type's first chart with fills, keyed by
// type and state; labelled with the type too when more than one type has fills.
export function stateLegend(graph: any): { key: string; label: string; color: string }[] {
  const types = Object.keys(graph.statechart_fills ?? {}).map((t) => [t, fillsOf(graph, t)] as const)
  return types.flatMap(([type, cs]) => Object.entries(cs[0]?.fills ?? {}).map(([st, color]) => (
    { key: `state:${type}:${st}`, label: types.length > 1 ? `${type} ${st}` : st, color })))
}

export function scene(meta: { graph: any }, state: State, t: number): Scene {
  const space: SpaceDoc = meta.graph.space
  const f = state.floor
  if (!space || !f) return { figures: [], units: [], counts: {} }
  const { places } = maps(space)
  const step = stepOf(space)

  // The order in each line: by when each came, or will come.
  const rank: Record<string, number> = {}
  const counts: Record<string, number> = {}
  const inLine: Record<string, string[]> = {}
  for (const k in f.at) {
    counts[f.at[k]] = (counts[f.at[k]] ?? 0) + 1
    if (f.lines.includes(f.at[k])) (inLine[f.at[k]] ??= []).push(k)
  }
  for (const ks of Object.values(inLine)) {
    ks.sort((a, b) => f.key[a] - f.key[b] || Number(a) - Number(b))
    ks.forEach((k, i) => { rank[k] = i })
  }
  // Where `k` stands at its place: its place in the line (bunched at the tail past the end), or its slot.
  const stand = (k: string, p: PlaceDoc): Pt =>
    p.kind === 'line' ? pointAt(p.points!, (rank[k] ?? 0) * (p.spacing ?? 1)) : slotPoint(p, f.slot[k] ?? 0, step)

  const figures: Figure[] = []
  const where: Record<string, Pt> = {}
  const add = (k: string, [x, y]: Pt, heading: number, walking: boolean) => {
    where[k] = [x, y]
    const [type, attrs] = f.ent[k] ?? [null, {}, 0, 0]
    figures.push({ eid: Number(k), x, y, heading, walking, blocked: k in state.blocked, type, attrs })
  }
  for (const k of new Set([...Object.keys(f.at), ...Object.keys(f.walk), ...Object.keys(f.pos ?? {})])) {
    const w = f.walk[k]
    const p = k in f.at ? places.get(f.at[k]) : undefined
    const q = f.pos && k in f.pos ? xy(space, f.pos[k]) : undefined // an agent standing where no place is
    if (w && w[6] !== null) { // cut short: it stays at the point it had reached
      const pts = routePoints(space, w[2], w[4], w[3])
      add(k, pointAt(pts, w[1] > 0 ? (length(pts) * (w[6] - w[0])) / w[1] : 0), 0, false)
    } else if (w && walkingAt(w, t) && (p || q)) {
      const pts = walkPoints(space, w, p ? stand(k, p) : q!, step)
      const d = (length(pts) * Math.max(0, t - w[0])) / w[1]
      const a = pointAt(pts, d - 1e-6 * step), b = pointAt(pts, d + 1e-3 * step)
      add(k, pointAt(pts, d), Math.atan2(b[1] - a[1], b[0] - a[0]), true)
    } else if (p) {
      const head = p.kind === 'line' ? Math.atan2(p.points![0][1] - p.points![1][1], p.points![0][0] - p.points![1][0]) : 0
      add(k, stand(k, p), head, false)
    } else if (q) {
      add(k, q, 0, false)
    }
  }

  const units: Unit[] = []
  const placed = new Set(Object.values(f.of))
  const beside: Record<string, number> = {} // how many units already stand beside each holder
  for (const pool of meta.graph.pools ?? []) {
    const p = pool.place ? places.get(pool.place) : undefined
    const ps = state.pools[pool.id]
    if (!p || !ps) continue
    let idle = Math.max(0, ps.capacity - Object.keys(ps.busy).length - ps.failed.length) // ponytail: which idle units are off shift is not in the trace; the lowest-numbered ones are drawn
    // Idle units stand on the place's slots when no block shares it, else in a row along its edge.
    const home = (i: number): Pt => {
      if (!placed.has(p.id)) return slotPoint(p, i, step)
      return p.kind === 'area' ? [p.x! + step * (i + 1), p.y! + step * 0.9] : slotPoint(p, i + 1, step)
    }
    for (let i = 0; i < pool.size; i++) {
      const holder = ps.busy[String(i)]
      const at = holder === undefined ? undefined : where[String(holder)]
      const failed = ps.failed.includes(i)
      if (at) {
        const n = (beside[holder] = (beside[holder] ?? 0) + 1)
        units.push({ pool: pool.id, index: i, x: at[0] + step * 0.8 * n, y: at[1], busy: true, failed })
      } else if (holder !== undefined || failed || idle-- > 0) {
        const [x, y] = home(i)
        units.push({ pool: pool.id, index: i, x, y, busy: holder !== undefined, failed })
      }
    }
  }
  return { figures, units, counts }
}

// The polyline drawn for a walk in progress: from where the figure stood, over the route, to where
// it will stand. ponytail: the two end legs are not in the walk's length, so on screen the figure
// goes a little faster than its speed; it is on its spot exactly when the engine says it arrived.
function walkPoints(space: SpaceDoc, w: Walk, to: Pt, step: number): Pt[] {
  const pts = routePoints(space, w[2], w[4], w[3])
  const src = typeof w[2] === 'string' ? maps(space).places.get(w[2]) : undefined
  if (src?.kind === 'line') pts.unshift(src.points![0]) // it was served at the head
  else if (src && w[7] !== null) pts.unshift(slotPoint(src, w[7], step))
  pts.push(to)
  return pts
}
