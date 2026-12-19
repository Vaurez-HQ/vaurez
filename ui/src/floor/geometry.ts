// The geometry the page shares with src/vz/space.py: anchors, the polyline of a walk, a point
// along it. The page never routes: it draws the paths a `move` row names.
import type { Loc } from '../replay'

export type Pt = [number, number]
export interface PlaceDoc {
  id: string; kind: 'point' | 'area' | 'line'
  x?: number; y?: number; w?: number; h?: number
  points?: Pt[]; spacing?: number; spots?: Pt[]; anchor?: Pt
}
export interface PathDoc { id: string; from: string; to: string; points?: Pt[]; oneway?: boolean }
export interface SpaceDoc {
  unit?: string; speed?: number; width?: number; height?: number; image?: string
  places: PlaceDoc[]; paths?: PathDoc[]; walls?: { points: Pt[] }[]
}

// Where paths attach and walkers arrive: the point itself, an area's centre, a line's tail.
export function anchor(p: PlaceDoc): Pt {
  if (p.anchor) return p.anchor
  if (p.kind === 'point') return [p.x!, p.y!]
  if (p.kind === 'area') return [p.x! + p.w! / 2, p.y! + p.h! / 2]
  return p.points![p.points!.length - 1]
}

const dist = (a: Pt, b: Pt) => Math.hypot(b[0] - a[0], b[1] - a[1])
export const length = (pts: Pt[]) => pts.slice(1).reduce((s, p, i) => s + dist(pts[i], p), 0)

// The point `d` along a polyline, clamped to its ends (space.py's _along).
export function pointAt(pts: Pt[], d: number): Pt {
  for (let i = 0; i + 1 < pts.length; i++) {
    const a = pts[i], b = pts[i + 1], seg = dist(a, b)
    if (d <= seg && seg > 0) {
      const f = Math.max(d, 0) / seg
      return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]
    }
    d -= seg
  }
  return pts[pts.length - 1]
}

// What is left of a polyline from `d` along it.
function from(pts: Pt[], d: number): Pt[] {
  const out: Pt[] = [pointAt(pts, d)]
  let run = 0
  for (let i = 1; i < pts.length; i++) {
    run += dist(pts[i - 1], pts[i])
    if (run > d) out.push(pts[i])
  }
  return out
}

interface Maps { places: Map<string, PlaceDoc>; paths: Map<string, { a: string; b: string; pts: Pt[] }> }
const cache = new WeakMap<SpaceDoc, Maps>()
export function maps(space: SpaceDoc): Maps {
  let m = cache.get(space)
  if (!m) {
    const places = new Map(space.places.map((p) => [p.id, p]))
    const paths = new Map((space.paths ?? []).map((p) => [p.id, { a: p.from, b: p.to, pts: [anchor(places.get(p.from)!), ...(p.points ?? []), anchor(places.get(p.to)!)] }]))
    cache.set(space, (m = { places, paths }))
  }
  return m
}

export function xy(space: SpaceDoc, at: Loc): Pt {
  const m = maps(space)
  if (typeof at === 'string') return anchor(m.places.get(at)!)
  if ('path' in at) return pointAt(m.paths.get(at.path)!.pts, at.at)
  return [at.x, at.y]
}

// The polyline a move row's walk follows ([] paths: straight). Mirrors space.py's `reached`:
// each path's direction is read backward from where the walk ends.
export function routePoints(space: SpaceDoc, start: Loc, paths: string[], to: Loc): Pt[] {
  const m = maps(space)
  if (!paths.length) return [xy(space, start), xy(space, to)] // `to` a place, or (an agent's) a point
  const legs: Pt[][] = []
  let node = to as string // a walk over paths ends at a place
  for (let i = paths.length - 1; i >= 0; i--) {
    const p = m.paths.get(paths[i])!
    const forward = p.b === node
    legs.unshift(forward ? p.pts : [...p.pts].reverse())
    node = forward ? p.a : p.b
    if (i === 0 && typeof start !== 'string' && 'path' in start) legs[0] = from(legs[0], forward ? start.at : length(p.pts) - start.at)
  }
  const out: Pt[] = []
  for (const leg of legs) for (const q of leg) {
    const last = out[out.length - 1]
    if (!last || last[0] !== q[0] || last[1] !== q[1]) out.push(q)
  }
  return out
}

// Where slot `i` of a place is: a spot while there are spots, then a grid inside an area, or a
// spiral round a point. `step`: how far apart figures stand.
export function slotPoint(p: PlaceDoc, i: number, step: number): Pt {
  const spots = p.spots ?? []
  if (i < spots.length) return spots[i]
  const j = i - spots.length
  if (p.kind === 'area') {
    const cols = Math.max(1, Math.floor(p.w! / step) - 1)
    const rows = Math.max(1, Math.floor(p.h! / step) - 1)
    const cells: Pt[] = []
    for (let n = 0; n < cols * rows; n++) {
      const c: Pt = [p.x! + step * (1 + (n % cols)), p.y! + step * (1 + Math.floor(n / cols))]
      if (!spots.some((s) => dist(s, c) < step * 0.75)) cells.push(c) // a spot already stands there
    }
    // ponytail: past the last free cell the grid wraps onto itself; the place's count says how many
    return cells.length ? cells[j % cells.length] : anchor(p)
  }
  const [ax, ay] = anchor(p)
  const r = step * 0.75 * Math.sqrt(j) // a sunflower: slot 0 on the anchor, the rest spiral out
  return [ax + r * Math.cos(j * 2.4), ay + r * Math.sin(j * 2.4)]
}
