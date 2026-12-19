// Edits to a document's `space`: the floor, what stands where, and the drawing. Like doc.ts,
// every edit is a pure function from a document to a new one, so undo, drafts, and the check
// need nothing new.
import type { PathDoc, PlaceDoc, Pt, SpaceDoc } from '../floor/geometry'
import type { Doc, Item } from './doc'

export type Shape = Record<string, any>
// One thing picked on the floor.
export type Sel = { place: string } | { path: string } | { wall: number } | { shape: number } | { spot: [string, number] }
type Space = SpaceDoc & { shapes?: Shape[]; looks?: Record<string, Record<string, Shape>>; origin?: number[]; scale?: number }

const r2 = (n: number) => Math.round(n * 100) / 100
const pt = ([x, y]: Pt): Pt => [r2(x), r2(y)]
// `patch` over `item`; a key set to undefined is removed, so it takes its default.
function patched<T extends object>(item: T, patch: Record<string, any>): T {
  const out: Record<string, any> = { ...item, ...patch }
  for (const k in patch) if (patch[k] === undefined) delete out[k]
  return out as T
}

export const spaceOf = (doc: Doc): Space | undefined => (doc.space && typeof doc.space === 'object' && Array.isArray(doc.space.places) ? doc.space : undefined)
const places = (doc: Doc): PlaceDoc[] => spaceOf(doc)?.places ?? []
const paths = (doc: Doc): PathDoc[] => spaceOf(doc)?.paths ?? []
const withSpace = (doc: Doc, patch: Record<string, any>): Doc => ({ ...doc, space: patched(spaceOf(doc) ?? { unit: 'm', speed: 1, places: [] }, patch) })
const mapPlace = (doc: Doc, id: string, f: (p: PlaceDoc) => PlaceDoc): Doc => withSpace(doc, { places: places(doc).map((p) => (p.id === id ? f(p) : p)) })

export const startSpace = (doc: Doc): Doc => (spaceOf(doc) ? doc : withSpace(doc, {}))
export const setSpace = (doc: Doc, patch: Record<string, any>): Doc => withSpace(doc, patch)

function fresh(taken: Set<string>, base: string): string {
  for (let n = 1; ; n++) if (!taken.has(`${base}${n}`)) return `${base}${n}`
}
const ids = (doc: Doc) => new Set([...places(doc).map((p) => p.id), ...paths(doc).map((p) => p.id)])
export const newPlaceId = (doc: Doc, kind: string): string => fresh(ids(doc), kind)
export const newPathId = (doc: Doc): string => fresh(ids(doc), 'p')

export const addPlace = (doc: Doc, place: PlaceDoc): Doc => withSpace(doc, { places: [...places(doc), place] })
export const setPlace = (doc: Doc, id: string, patch: Record<string, any>): Doc => mapPlace(doc, id, (p) => patched(p, patch))

// Every block, pool, and Move that names a place: `f` gives the new name, or undefined to clear it.
function mentions(doc: Doc, f: (place: string) => string | undefined): Doc {
  const fix = (item: Item): Item => {
    let out = item
    for (const key of ['place', 'to']) {
      if (typeof out[key] !== 'string' || (key === 'to' && out.type !== 'Move')) continue
      const next = f(out[key])
      if (next !== out[key]) out = patched(out, { [key]: next })
    }
    return out
  }
  const out: Doc = { ...doc }
  if (doc.blocks) out.blocks = doc.blocks.map(fix)
  if (doc.pools) out.pools = doc.pools.map(fix)
  return out
}

// Renames a place everywhere the document names it as data: paths, blocks, pools, Moves.
export function renamePlace(doc: Doc, old: string, id: string): Doc {
  if (old === id) return doc
  const swap = (v: string) => (v === old ? id : v)
  return mentions(withSpace(doc, {
    places: places(doc).map((p) => (p.id === old ? { ...p, id } : p)),
    ...(spaceOf(doc)?.paths ? { paths: paths(doc).map((p) => ({ ...p, from: swap(p.from), to: swap(p.to) })) } : {}),
  }), swap)
}

// Moves a place with everything that is part of it: its spots, its points, its own anchor.
export function movePlace(doc: Doc, id: string, dx: number, dy: number): Doc {
  const mv = ([x, y]: Pt): Pt => pt([x + dx, y + dy])
  return mapPlace(doc, id, (p) => ({
    ...p,
    ...(p.kind === 'line' ? { points: p.points!.map(mv) } : { x: r2(p.x! + dx), y: r2(p.y! + dy) }),
    ...(p.spots ? { spots: p.spots.map(mv) } : {}),
    ...(p.anchor ? { anchor: mv(p.anchor) } : {}),
  }))
}

const spots = (doc: Doc, area: string, f: (s: Pt[]) => Pt[]): Doc => mapPlace(doc, area, (p) => {
  const next = f(p.spots ?? [])
  return patched(p, { spots: next.length ? next : undefined })
})
export const addSpot = (doc: Doc, area: string, at: Pt): Doc => spots(doc, area, (s) => [...s, pt(at)])
export const moveSpot = (doc: Doc, area: string, i: number, at: Pt): Doc => spots(doc, area, (s) => s.map((q, n) => (n === i ? pt(at) : q)))
export const removeSpot = (doc: Doc, area: string, i: number): Doc => spots(doc, area, (s) => s.filter((_, n) => n !== i))
// "6 spots, 2 rows": replaces the area's spots with `n` of them in `rows` even rows.
export function fillSpots(doc: Doc, area: string, n: number, rows: number): Doc {
  const p = places(doc).find((q) => q.id === area)
  if (!p || p.kind !== 'area' || !(n > 0) || !(rows > 0)) return doc
  const cols = Math.ceil(n / rows)
  const out: Pt[] = []
  for (let i = 0; i < n; i++) out.push(pt([p.x! + (p.w! * ((i % cols) + 0.5)) / cols, p.y! + (p.h! * (Math.floor(i / cols) + 0.5)) / rows]))
  return spots(doc, area, () => out)
}

export function addPath(doc: Doc, from: string, to: string, points: Pt[] = []): Doc {
  if (from === to) return doc
  return withSpace(doc, { paths: [...paths(doc), { id: newPathId(doc), from, to, ...(points.length ? { points: points.map(pt) } : {}) }] })
}
export const setPath = (doc: Doc, id: string, patch: Record<string, any>): Doc => withSpace(doc, { paths: paths(doc).map((p) => (p.id === id ? patched(p, patch) : p)) })

const walls = (doc: Doc) => spaceOf(doc)?.walls ?? []
export const addWall = (doc: Doc, points: Pt[]): Doc => (points.length < 2 ? doc : withSpace(doc, { walls: [...walls(doc), { points: points.map(pt) }] }))
export const setWall = (doc: Doc, i: number, points: Pt[]): Doc => withSpace(doc, { walls: walls(doc).map((w, n) => (n === i ? { points: points.map(pt) } : w)) })

const shapes = (doc: Doc): Shape[] => spaceOf(doc)?.shapes ?? []
export const addShape = (doc: Doc, shape: Shape): Doc => withSpace(doc, { shapes: [...shapes(doc), shape] })
export const setShape = (doc: Doc, i: number, patch: Record<string, any>): Doc => withSpace(doc, { shapes: shapes(doc).map((s, n) => (n === i ? patched(s, patch) : s)) })
// Moves a shape whose x and y are numbers; one placed by an expression stays where its expression puts it.
export function moveShape(doc: Doc, i: number, dx: number, dy: number): Doc {
  const s = shapes(doc)[i]
  if (!s) return doc
  const patch: Record<string, number> = {}
  if (typeof (s.x ?? 0) === 'number') patch.x = r2((s.x ?? 0) + dx)
  if (typeof (s.y ?? 0) === 'number') patch.y = r2((s.y ?? 0) + dy)
  return setShape(doc, i, patch)
}

// A look for an entity type or a pool; undefined takes it away (the built-in figure comes back).
export function setLook(doc: Doc, group: 'entities' | 'pools', name: string, look: Shape | undefined): Doc {
  const all = spaceOf(doc)?.looks ?? {}
  const next: Record<string, Record<string, Shape>> = { ...all, [group]: patched(all[group] ?? {}, { [name]: look }) }
  for (const g in next) if (!Object.keys(next[g]).length) delete next[g]
  return withSpace(doc, { looks: Object.keys(next).length ? next : undefined })
}

// Removes what is picked. A place takes its paths with it and is cleared from every block, pool,
// and Move that named it, so the document never holds a name of something that is gone.
export function removeFromSpace(doc: Doc, sel: Sel[]): Doc {
  if (!spaceOf(doc) || !sel.length) return doc
  const gone = new Set(sel.flatMap((s) => ('place' in s ? [s.place] : [])))
  const pathsGone = new Set(sel.flatMap((s) => ('path' in s ? [s.path] : [])))
  const wallsGone = new Set(sel.flatMap((s) => ('wall' in s ? [s.wall] : [])))
  const shapesGone = new Set(sel.flatMap((s) => ('shape' in s ? [s.shape] : [])))
  const spotsGone = sel.flatMap((s) => ('spot' in s ? [s.spot] : []))
  const keep = <T,>(list: T[], f: (v: T, i: number) => boolean) => { const out = list.filter(f); return out.length ? out : undefined }
  const sp = spaceOf(doc)!
  let out = withSpace(doc, {
    places: places(doc).filter((p) => !gone.has(p.id)).map((p) => {
      const mine = new Set(spotsGone.filter(([a]) => a === p.id).map(([, i]) => i))
      return mine.size ? patched(p, { spots: keep(p.spots ?? [], (_, i) => !mine.has(i)) }) : p
    }),
    ...(sp.paths ? { paths: keep(paths(doc), (p) => !pathsGone.has(p.id) && !gone.has(p.from) && !gone.has(p.to)) } : {}),
    ...(sp.walls ? { walls: keep(walls(doc), (_, i) => !wallsGone.has(i)) } : {}),
    ...(sp.shapes ? { shapes: keep(shapes(doc), (_, i) => !shapesGone.has(i)) } : {}),
  })
  if (gone.size) out = mentions(out, (v) => (gone.has(v) ? undefined : v))
  return out
}

// The blocks and pools that stand at a place.
export const standing = (doc: Doc, place: string): Item[] => [...(doc.blocks ?? []), ...(doc.pools ?? [])].filter((i) => i.place === place)
