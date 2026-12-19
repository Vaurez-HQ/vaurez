// The editor's Floor view: draw the space and what stands where. One canvas with tools; every
// edit goes through the pure functions of space.ts, so undo, drafts, and the check are the editor's.
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { drawFloor, type View } from '../floor/draw'
import { anchor, maps, type PlaceDoc, type Pt, type SpaceDoc } from '../floor/geometry'
import { extent, stepOf } from '../floor/scene'
import { usePictures } from '../floor/pictures'
import { byZ, drawShape, type Env } from '../floor/shapes'
import { pictureUrl, uploadPicture } from './api'
import type { Doc } from './doc'
import { hasJsProp } from './ShapeFields'
import { blocks, conns, pools } from './doc'
import { addPath, addPlace, addShape, addSpot, addWall, movePlace, moveShape, moveSpot, newPlaceId, removeFromSpace, setPath, setPlace, setShape, setSpace, setWall, spaceOf, standing, startSpace, type Sel } from './space'

export const TOOLS = ['select', 'point', 'area', 'line', 'spot', 'path', 'wall', 'rect', 'oval', 'text', 'chart', 'stroke', 'scale'] as const
const BOXED = ['area', 'rect', 'oval', 'chart'] // tools that drag out a box
export type Tool = (typeof TOOLS)[number]
const HINT: Record<Tool, string> = {
  select: 'Click to pick, drag to move, drag a handle to reshape, Delete to remove. Drag empty floor to pan.',
  point: 'Click to put a point.',
  area: 'Drag to draw an area.',
  line: 'Click each point of the line, head first. Double click or Enter to finish.',
  spot: 'Click inside an area to add a spot.',
  path: 'Click a place, then another. Clicks on empty floor on the way add bends.',
  wall: 'Click each corner of the wall. Double click or Enter to finish.',
  rect: 'Drag to draw a rectangle. It is drawn only: nothing in the model depends on a shape.',
  oval: 'Drag to draw an oval.',
  text: 'Click to put a text, then write it in the panel.',
  chart: 'Drag to draw a small live chart of a pool, a block, an exit, or a variable.',
  stroke: 'Click each point of a drawn line. Double click or Enter to finish.',
  scale: 'Click two points on the picture whose real distance you know, then type that distance.',
}
const ACCENT = '#0e7a62'
const snap = (v: number) => Math.round(v * 10) / 10 // ponytail: a tenth of the unit; a grid setting when floors come in other scales
const same = (a: Sel, b: Sel) => JSON.stringify(a) === JSON.stringify(b)

// A handle of the picked item: which point it is, and where.
interface Handle { at: Pt; move: (doc: Doc, to: Pt) => Doc }
function handles(doc: Doc, sel: Sel | undefined): Handle[] {
  const sp = spaceOf(doc)
  if (!sp || !sel) return []
  if ('place' in sel) {
    const p = sp.places.find((q) => q.id === sel.place)
    if (!p) return []
    if (p.kind === 'line') return p.points!.map((at, i) => ({ at, move: (d: Doc, to: Pt) => setPlace(d, p.id, { points: p.points!.map((q, n) => (n === i ? to : q)) }) }))
    if (p.kind !== 'area') return []
    const corner = (cx: 0 | 1, cy: 0 | 1): Handle => ({
      at: [p.x! + cx * p.w!, p.y! + cy * p.h!],
      move: (d, [x, y]) => {
        const x0 = cx ? p.x! : Math.min(x, p.x! + p.w! - 0.1), x1 = cx ? Math.max(x, p.x! + 0.1) : p.x! + p.w!
        const y0 = cy ? p.y! : Math.min(y, p.y! + p.h! - 0.1), y1 = cy ? Math.max(y, p.y! + 0.1) : p.y! + p.h!
        // spots that the new box leaves outside are dropped: the check refuses a spot outside its area
        const spots = (p.spots ?? []).filter(([sx, sy]) => sx >= x0 && sx <= x1 && sy >= y0 && sy <= y1)
        return setPlace(d, p.id, { x: snap(x0), y: snap(y0), w: snap(x1 - x0), h: snap(y1 - y0), spots: spots.length ? spots : undefined })
      },
    })
    return [corner(0, 0), corner(1, 0), corner(1, 1), corner(0, 1)]
  }
  if ('path' in sel) {
    const p = (sp.paths ?? []).find((q) => q.id === sel.path)
    return (p?.points ?? []).map((at, i) => ({ at, move: (d: Doc, to: Pt) => setPath(d, p!.id, { points: p!.points!.map((q, n) => (n === i ? to : q)) }) }))
  }
  if ('wall' in sel) {
    const w = sp.walls?.[sel.wall]
    return (w?.points ?? []).map((at, i) => ({ at, move: (d: Doc, to: Pt) => setWall(d, sel.wall, w!.points.map((q, n) => (n === i ? to : q))) }))
  }
  if ('shape' in sel) { // a rect, oval, or chart sized by numbers: drag its far corner
    const sh = sp.shapes?.[sel.shape], b = sh && boxOf(sh)
    if (!sh || !b || !['rect', 'oval', 'chart', 'image'].includes(sh.kind) || typeof (sh.w ?? 1) !== 'number' || typeof (sh.h ?? 1) !== 'number') return []
    return [{ at: [b[0] + b[2], b[1] + b[3]], move: (d, [x, y]) => {
      const w = Math.max(0.1, snap(x - b[0])), h = Math.max(0.1, snap(y - b[1]))
      return setShape(d, sel.shape, sh.kind === 'oval' ? { w, h, x: snap(b[0] + w / 2), y: snap(b[1] + h / 2) } : { w, h })
    } }]
  }
  if ('spot' in sel) {
    const at = sp.places.find((q) => q.id === sel.spot[0])?.spots?.[sel.spot[1]]
    return at ? [{ at, move: (d, to) => moveSpot(d, sel.spot[0], sel.spot[1], to) }] : []
  }
  return []
}

// The box of a shape placed by numbers: [x0, y0, w, h], or null for one placed by an expression.
function boxOf(s: Record<string, any>): [number, number, number, number] | null {
  if (typeof (s.x ?? 0) !== 'number' || typeof (s.y ?? 0) !== 'number') return null
  const x = s.x ?? 0, y = s.y ?? 0, n = (v: unknown, d: number) => (typeof v === 'number' ? v : d)
  if (s.kind === 'text') { const size = n(s.size, 1), w = Math.max(1, String(typeof s.text === 'string' ? s.text : 'js').length) * 0.55 * size; return [s.align === 'center' ? x - w / 2 : s.align === 'right' ? x - w : x, y - size, w, size * 1.25] }
  if (s.kind === 'line' || s.kind === 'polyline') {
    const xs = (s.points ?? []).map((p: Pt) => p[0]), ys = (s.points ?? []).map((p: Pt) => p[1])
    return [x + Math.min(0, ...xs), y + Math.min(0, ...ys), Math.max(0.2, Math.max(0, ...xs) - Math.min(0, ...xs)), Math.max(0.2, Math.max(0, ...ys) - Math.min(0, ...ys))]
  }
  const w = n(s.w, 1), h = n(s.h, 1)
  return s.kind === 'oval' ? [x - w / 2, y - h / 2, w, h] : [x, y, w, h]
}

// How far `p` is from a polyline.
function off(pts: Pt[], p: Pt): number {
  let best = Infinity
  for (let i = 0; i + 1 < pts.length; i++) {
    const [ax, ay] = pts[i], [bx, by] = pts[i + 1]
    const len2 = (bx - ax) ** 2 + (by - ay) ** 2
    const f = len2 ? Math.min(1, Math.max(0, ((p[0] - ax) * (bx - ax) + (p[1] - ay) * (by - ay)) / len2)) : 0
    best = Math.min(best, Math.hypot(p[0] - ax - f * (bx - ax), p[1] - ay - f * (by - ay)))
  }
  return best
}
const inside = (p: PlaceDoc, [x, y]: Pt) => x >= p.x! && x <= p.x! + p.w! && y >= p.y! && y <= p.y! + p.h!

// What is under a point, topmost first: spots, points and lines, paths, walls, shapes, then areas.
function under(sp: SpaceDoc & { shapes?: any[] }, at: Pt, px: number): Sel | null {
  for (const p of sp.places) for (const [i, s] of (p.spots ?? []).entries()) if (Math.hypot(s[0] - at[0], s[1] - at[1]) < 7 * px) return { spot: [p.id, i] }
  for (const p of [...sp.places].reverse()) {
    if (p.kind === 'point' && Math.hypot(p.x! - at[0], p.y! - at[1]) < 9 * px) return { place: p.id }
    if (p.kind === 'line' && off(p.points!, at) < 8 * px) return { place: p.id }
  }
  for (const [id, p] of maps(sp).paths) if (off(p.pts, at) < 6 * px) return { path: id }
  for (const [i, w] of (sp.walls ?? []).entries()) if (off(w.points, at) < 6 * px) return { wall: i }
  for (const [i, s] of [...(sp.shapes ?? []).entries()].reverse()) {
    const b = boxOf(s)
    if (b && at[0] >= b[0] && at[0] <= b[0] + b[2] && at[1] >= b[1] && at[1] <= b[1] + b[3]) return { shape: i }
  }
  for (const p of [...sp.places].reverse()) if (p.kind === 'area' && inside(p, at)) return { place: p.id }
  return null
}
const placeUnder = (sp: SpaceDoc, at: Pt, px: number): PlaceDoc | undefined =>
  [...sp.places].reverse().find((p) => (p.kind === 'point' ? Math.hypot(p.x! - at[0], p.y! - at[1]) < 9 * px : p.kind === 'line' ? off(p.points!, at) < 8 * px : inside(p, at)))

type Drag =
  | { kind: 'pan'; x: number; y: number }
  | { kind: 'move'; from: Pt; base: Doc; moved: boolean }
  | { kind: 'handle'; h: Handle; base: Doc }
  | { kind: 'area'; from: Pt; to: Pt }

// Where a Move walks: from the place of the nearest placed block before it, to its `to` (or the
// place of the block after it). ponytail: the two ends only; which paths the walk takes is the
// engine's to say, so the route itself is not drawn here
function walkOf(doc: Doc, id: string): { from?: string; to?: string } | null {
  const all = blocks(doc), b = all.find((q) => q.id === id)
  if (b?.type !== 'Move') return null
  const place = (q?: { [k: string]: any }) => (typeof q?.place === 'string' ? q.place : q?.type === 'Move' && typeof q.to === 'string' ? q.to : undefined)
  const next = all.find((q) => q.id === conns(doc).find((c) => c.from === id)?.to)
  let from: string | undefined, cur = id
  for (let n = 0; n < 100 && !from; n++) { // upstream, to the first block that has a place
    const up = all.find((q) => q.id === conns(doc).find((c) => c.to === cur)?.from)
    if (!up) break
    from = place(up)
    cur = up.id
  }
  return { from, to: typeof b.to === 'string' ? b.to : typeof next?.place === 'string' ? next.place : undefined }
}

// `moves`: the blocks picked in the flowchart; a Move among them shows where it walks.
// `start`: the tool it opens with (a Space or Presentation chip of the palette picks one).
export function FloorEdit({ doc, file, sel, moves = [], start = 'select', onSel, onChange, onNotice }: { doc: Doc; file: string; sel: Sel[]; moves?: string[]; start?: Tool; onSel: (sel: Sel[]) => void; onChange: (doc: Doc) => void; onNotice?: (text: string) => void }) {
  const wrap = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const view = useRef<View | null>(null)
  const [size, setSize] = useState({ w: 0, h: 0 })
  const [tool, setTool] = useState<Tool>(start)
  useEffect(() => setTool(start), [start])
  const [draft, setDraft] = useState<{ pts: Pt[]; from?: string } | null>(null) // a line, wall, or path being drawn
  const [live, setLive] = useState<Doc | null>(null) // the document as a drag in progress would leave it
  const [cursor, setCursor] = useState<Pt | null>(null)
  const drag = useRef<Drag | null>(null)
  const [, redraw] = useState(0)
  const shown = live ?? doc
  const space = spaceOf(shown)
  const pictures = usePictures((name) => pictureUrl(file, name))
  const background = pictures.get((space as any)?.image?.file)
  const chooser = useRef<HTMLInputElement>(null)

  const fit = (w = size.w, h = size.h) => {
    if (!w || !h) return
    let [x0, y0, x1, y1] = space ? extent(space) : [0, 0, 0, 0]
    if (x1 - x0 < 10) x1 = x0 + 40 // an empty floor still has a size on screen
    if (y1 - y0 < 10) y1 = y0 + 25
    const pad = 48
    const k = Math.min((w - 2 * pad) / (x1 - x0), (h - 2 * pad) / (y1 - y0))
    view.current = { k, ox: (w - (x0 + x1) * k) / 2, oy: (h - (y0 + y1) * k) / 2 }
    redraw((n) => n + 1)
  }
  useLayoutEffect(() => {
    const el = wrap.current
    if (!el) return
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }))
    ro.observe(el)
    return () => ro.disconnect()
  }, [!!space]) // eslint-disable-line react-hooks/exhaustive-deps
  useLayoutEffect(() => {
    if (!view.current) fit()
  }, [size.w, size.h]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const c = canvas.current
    const v = view.current
    const ctx = c?.getContext('2d')
    if (!c || !ctx || !v || !space || !size.w) return
    const dpr = window.devicePixelRatio || 1
    if (c.width !== Math.round(size.w * dpr)) c.width = Math.round(size.w * dpr)
    if (c.height !== Math.round(size.h * dpr)) c.height = Math.round(size.h * dpr)
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, size.w, size.h)
    const S = ([x, y]: Pt): Pt => [x * v.k + v.ox, y * v.k + v.oy]
    const family = getComputedStyle(c).fontFamily
    ctx.font = `11px ${family}`
    const step = stepOf(space)
    // The drawing shows its constants and defaults here: the editor runs no JavaScript from the file.
    const env: Env = { k: v.k, trusted: false, font: family, errors: new Map(), hits: [], marks: [], count: 0, picture: pictures.get }
    const shapes = byZ((space as any).shapes ?? [], { s: {} as any }, env)
    const layer = (under: boolean) => {
      ctx.save()
      ctx.translate(v.ox, v.oy)
      for (const [sh, z] of shapes) if (z < 0 === under) drawShape(ctx, sh, { s: {} as any }, env)
      ctx.restore()
      ctx.font = `11px ${family}`
    }
    drawFloor(ctx, space, v, step, { note: (p) => standing(shown, p.id).map((i) => i.id).join(', '), afterSheet: () => layer(true), picture: background })
    layer(false)

    // A shape with a property written as JavaScript: a small js tag, since the floor shows its default.
    for (const sh of (space as any).shapes ?? []) {
      if (!hasJsProp(sh)) continue
      const b = boxOf(sh)
      const [x, y] = S(b ? [b[0], b[1]] : [0, 0])
      ctx.fillStyle = '#8a6d1f'
      ctx.beginPath()
      ctx.roundRect(x - 2, y - 13, 17, 12, 3)
      ctx.fill()
      ctx.fillStyle = '#fff'
      ctx.font = `bold 9px ${family}`
      ctx.textAlign = 'left'
      ctx.fillText('js', x + 2, y - 4)
      ctx.font = `11px ${family}`
    }
    // A Move picked in the flowchart: where it walks from and to.
    for (const id of moves) {
      const w = walkOf(shown, id)
      const ends = [w?.from, w?.to].map((pid) => space.places.find((p) => p.id === pid)).filter((p) => p !== undefined).map((p) => S(anchor(p)))
      if (!ends.length) continue
      ctx.strokeStyle = ctx.fillStyle = '#b0489b'
      ctx.lineWidth = 2
      for (const [x, y] of ends) { ctx.beginPath(); ctx.arc(x, y, 11, 0, 2 * Math.PI); ctx.stroke() }
      if (ends.length === 2) {
        ctx.setLineDash([2, 5])
        ctx.beginPath(); ctx.moveTo(ends[0][0], ends[0][1]); ctx.lineTo(ends[1][0], ends[1][1]); ctx.stroke()
        ctx.setLineDash([])
      }
      const [lx, ly] = ends[ends.length - 1]
      ctx.fillText(`${id} walks here`, lx + 14, ly + 18)
    }
    // What is picked: an outline, and its handles.
    ctx.strokeStyle = ACCENT
    ctx.fillStyle = ACCENT
    ctx.lineWidth = 2
    for (const s of sel) {
      ctx.beginPath()
      if ('place' in s) {
        const p = space.places.find((q) => q.id === s.place)
        if (!p) continue
        if (p.kind === 'area') { const [x, y] = S([p.x!, p.y!]); ctx.rect(x, y, p.w! * v.k, p.h! * v.k) }
        else if (p.kind === 'point') { const [x, y] = S(anchor(p)); ctx.arc(x, y, 7, 0, 2 * Math.PI) }
        else p.points!.map(S).forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)))
      } else if ('path' in s) {
        maps(space).paths.get(s.path)?.pts.map(S).forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)))
      } else if ('wall' in s) {
        space.walls?.[s.wall]?.points.map(S).forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)))
      } else if ('shape' in s) {
        const b = boxOf((space as any).shapes?.[s.shape] ?? {})
        if (b) { const [x, y] = S([b[0], b[1]]); ctx.rect(x - 2, y - 2, b[2] * v.k + 4, b[3] * v.k + 4) }
      }
      ctx.stroke()
    }
    if (sel.length === 1) {
      for (const h of handles(shown, sel[0])) {
        const [x, y] = S(h.at)
        ctx.fillStyle = '#fff'
        ctx.fillRect(x - 4, y - 4, 8, 8)
        ctx.strokeRect(x - 4, y - 4, 8, 8)
      }
    }
    // What is being drawn.
    ctx.setLineDash([5, 4])
    const d = drag.current
    if (d?.kind === 'area') {
      const [x0, y0] = S(d.from), [x1, y1] = S(d.to)
      ctx.strokeRect(Math.min(x0, x1), Math.min(y0, y1), Math.abs(x1 - x0), Math.abs(y1 - y0))
    }
    if (draft) {
      const from = draft.from ? space.places.find((p) => p.id === draft.from) : undefined
      const pts = [...(from ? [anchor(from)] : []), ...draft.pts, ...(cursor ? [cursor] : [])].map(S)
      ctx.beginPath()
      pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)))
      ctx.stroke()
    }
    ctx.setLineDash([])
    c.dataset.places = String(space.places.length)
    c.dataset.paths = String(space.paths?.length ?? 0)
    c.dataset.walls = String(space.walls?.length ?? 0)
  })

  const local = (e: { clientX: number; clientY: number }): Pt => {
    const b = canvas.current!.getBoundingClientRect()
    return [e.clientX - b.left, e.clientY - b.top]
  }
  const world = ([x, y]: Pt): Pt => [(x - view.current!.ox) / view.current!.k, (y - view.current!.oy) / view.current!.k]
  const at = (e: { clientX: number; clientY: number }): Pt => { const [x, y] = world(local(e)); return [snap(x), snap(y)] }

  useEffect(() => {
    const c = canvas.current
    if (!c) return
    const wheel = (e: WheelEvent) => {
      const v = view.current
      if (!v) return
      e.preventDefault()
      const [x, y] = local(e)
      const k = Math.min(Math.max(v.k * Math.exp(-e.deltaY * 0.0015), 0.05), 4000)
      view.current = { k, ox: x - ((x - v.ox) * k) / v.k, oy: y - ((y - v.oy) * k) / v.k }
      redraw((n) => n + 1)
    }
    c.addEventListener('wheel', wheel, { passive: false })
    return () => c.removeEventListener('wheel', wheel)
  }, [!!space]) // eslint-disable-line react-hooks/exhaustive-deps

  // Ends the line or wall being drawn; too few points make nothing.
  const finish = () => {
    if (draft && !draft.from && draft.pts.length >= 2) {
      if (tool === 'line') {
        const id = newPlaceId(doc, 'line')
        onChange(addPlace(doc, { id, kind: 'line', points: draft.pts, spacing: 1 }))
        onSel([{ place: id }])
      } else if (tool === 'wall') onChange(addWall(doc, draft.pts))
      else if (tool === 'stroke') { // a drawn line: its points are kept relative to its first
        const [x, y] = draft.pts[0]
        added(addShape(doc, { kind: 'polyline', x, y, points: draft.pts.map(([px, py]) => [snap(px - x), snap(py - y)]) }))
      }
    }
    setDraft(null)
  }
  const pickTool = (t: Tool) => { setDraft(null); setTool(t) }
  // A shape was added: pick it, and go back to the select tool so its settings show.
  const added = (next: Doc) => { onChange(next); onSel([{ shape: (spaceOf(next)?.shapes?.length ?? 1) - 1 }]); setTool('select') }

  // Keys: registered again on every render, so they see the document and selection on the screen.
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest?.('input, textarea, select') || e.metaKey || e.ctrlKey) return
      if (e.key === 'Escape') { if (draft) setDraft(null); else if (tool !== 'select') setTool('select'); else onSel([]) }
      if (e.key === 'Enter') finish()
      if ((e.key === 'Delete' || e.key === 'Backspace') && sel.length) { e.preventDefault(); onChange(removeFromSpace(doc, sel)); onSel([]) }
      const arrow = ({ ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] } as Record<string, Pt>)[e.key]
      if (arrow && sel.length) {
        e.preventDefault()
        const by = e.shiftKey ? 1 : 0.1
        onChange(sel.reduce((d, s) => ('place' in s ? movePlace(d, s.place, arrow[0] * by, arrow[1] * by) : 'shape' in s ? moveShape(d, s.shape, arrow[0] * by, arrow[1] * by) : d), doc))
      }
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  })

  if (!space) {
    return (
      <div className="floor floor-empty">
        <p>This model has no floor yet. A floor gives blocks a place, and a Move block walks entities between places.</p>
        <button className="primary" onClick={() => onChange(startSpace(doc))}>Start a floor</button>
      </div>
    )
  }

  const down = (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (!view.current) return
    e.currentTarget.setPointerCapture(e.pointerId)
    const p = at(e), raw = world(local(e)), px = 1 / view.current.k
    if (e.button === 1) { drag.current = { kind: 'pan', x: e.clientX, y: e.clientY }; return } // the middle button pans with any tool
    if (tool === 'select') {
      const h = sel.length === 1 ? handles(doc, sel[0]).find((q) => Math.hypot(q.at[0] - raw[0], q.at[1] - raw[1]) < 7 * px) : undefined
      if (h) { drag.current = { kind: 'handle', h, base: doc }; return }
      const hit = under(space, raw, px)
      if (!hit) { onSel([]); drag.current = { kind: 'pan', x: e.clientX, y: e.clientY }; return }
      const next = e.shiftKey ? (sel.some((s) => same(s, hit)) ? sel.filter((s) => !same(s, hit)) : [...sel, hit]) : sel.some((s) => same(s, hit)) ? sel : [hit]
      onSel(next)
      drag.current = { kind: 'move', from: p, base: doc, moved: false }
    } else if (tool === 'point') {
      const id = newPlaceId(doc, 'point')
      onChange(addPlace(doc, { id, kind: 'point', x: p[0], y: p[1] }))
      onSel([{ place: id }])
    } else if (BOXED.includes(tool)) {
      drag.current = { kind: 'area', from: p, to: p }
    } else if (tool === 'text') {
      added(addShape(doc, { kind: 'text', x: p[0], y: p[1], text: 'Text', size: 1 }))
    } else if (tool === 'scale') {
      // two clicks on the picture and the real distance between them: the picture is resized, not the drawing
      const first = draft?.pts[0]
      const im = (space as any).image
      if (!im) onNotice?.('Scale sets the size of the background picture: add one first with Image.')
      else if (!first) setDraft({ pts: [raw] })
      else {
        const measured = Math.hypot(raw[0] - first[0], raw[1] - first[1])
        const real = Number(prompt(`These two points are ${+measured.toFixed(2)} ${space.unit ?? 'units'} apart on the floor now. How far apart are they really, in ${space.unit ?? 'units'}?`) ?? '')
        const width = typeof im.width === 'number' ? im.width : space.width ?? 0
        if (real > 0 && measured > 0 && width > 0) {
          const f = real / measured // grows about the picture's own corner
          onChange(setSpace(doc, { image: { ...im, width: Math.round(width * f * 100) / 100 } }))
        }
        setDraft(null)
        setTool('select')
      }
    } else if (tool === 'line' || tool === 'wall' || tool === 'stroke') {
      const last = draft?.pts.at(-1)
      if (!last || last[0] !== p[0] || last[1] !== p[1]) setDraft({ pts: [...(draft?.pts ?? []), p] })
    } else if (tool === 'spot') {
      const area = [...space.places].reverse().find((q) => q.kind === 'area' && inside(q, raw))
      if (area) onChange(addSpot(doc, area.id, p))
    } else if (tool === 'path') {
      const place = placeUnder(space, raw, px)
      if (!draft?.from) { if (place) setDraft({ pts: [], from: place.id }) }
      else if (place && place.id !== draft.from) { onChange(addPath(doc, draft.from, place.id, draft.pts)); setDraft(null) }
      else if (!place) setDraft({ ...draft, pts: [...draft.pts, p] })
    }
  }
  const move = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const d = drag.current, v = view.current
    if (!v) return
    const p = at(e)
    setCursor(p)
    if (!d) return
    if (d.kind === 'pan') {
      view.current = { ...v, ox: v.ox + e.clientX - d.x, oy: v.oy + e.clientY - d.y }
      drag.current = { kind: 'pan', x: e.clientX, y: e.clientY }
      redraw((n) => n + 1)
    } else if (d.kind === 'move') {
      const dx = p[0] - d.from[0], dy = p[1] - d.from[1]
      if (!dx && !dy && !d.moved) return
      d.moved = true
      setLive(sel.reduce((doc, s) => ('place' in s ? movePlace(doc, s.place, dx, dy) : 'shape' in s ? moveShape(doc, s.shape, dx, dy) : 'spot' in s ? moveSpot(doc, s.spot[0], s.spot[1], p) : doc), d.base))
    } else if (d.kind === 'handle') {
      setLive(d.h.move(d.base, p))
    } else {
      d.to = p
      redraw((n) => n + 1)
    }
  }
  const up = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const d = drag.current
    drag.current = null
    if (d?.kind === 'area') {
      const [x0, y0] = [Math.min(d.from[0], d.to[0]), Math.min(d.from[1], d.to[1])]
      const [w, h] = [Math.abs(d.to[0] - d.from[0]), Math.abs(d.to[1] - d.from[1])]
      if (w >= 0.5 && h >= 0.5) { // a click, or a sliver, makes nothing
        if (tool === 'area') {
          const id = newPlaceId(doc, 'area')
          onChange(addPlace(doc, { id, kind: 'area', x: x0, y: y0, w: snap(w), h: snap(h) }))
          onSel([{ place: id }])
        } else if (tool === 'rect') added(addShape(doc, { kind: 'rect', x: x0, y: y0, w: snap(w), h: snap(h) }))
        else if (tool === 'oval') added(addShape(doc, { kind: 'oval', x: snap(x0 + w / 2), y: snap(y0 + h / 2), w: snap(w), h: snap(h) }))
        else if (tool === 'chart') {
          const of = pools(doc)[0] ? { pool: pools(doc)[0].id } : blocks(doc)[0] ? { block: blocks(doc)[0].id } : null
          if (of) added(addShape(doc, { kind: 'chart', x: x0, y: y0, w: snap(w), h: snap(h), of }))
        }
      }
      redraw((n) => n + 1)
    }
    if (live) { onChange(live); setLive(null) } // one edit for the whole drag: one undo
    // a path drawn as a drag: released over another place
    if (tool === 'path' && draft?.from && view.current) {
      const place = placeUnder(space, world(local(e)), 1 / view.current.k)
      if (place && place.id !== draft.from) { onChange(addPath(doc, draft.from, place.id, draft.pts)); setDraft(null) }
    }
  }

  return (
    <div className="floor" ref={wrap}>
      <canvas
        ref={canvas} style={{ width: size.w, height: size.h, cursor: tool === 'select' ? undefined : 'crosshair' }} aria-label="Floor editor"
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onDoubleClick={finish} onPointerLeave={() => setCursor(null)}
      />
      <div className="floor-bar tools" role="toolbar" aria-label="Floor tools">
        {TOOLS.map((t) => <button key={t} className={`${tool === t ? 'on' : ''}${t === 'rect' ? ' first-shape' : ''}`} aria-pressed={tool === t} title={HINT[t]} onClick={() => pickTool(t)}>{t[0].toUpperCase() + t.slice(1)}</button>)}
        <button title="Set a picture (a plan, a map) as the floor's background. It is copied beside the model file." onClick={() => chooser.current?.click()}>Image</button>
        <button onClick={() => fit()}>Fit</button>
        <input ref={chooser} type="file" hidden aria-label="background picture" accept=".png,.jpg,.jpeg,.webp,.svg" onChange={(e) => {
          const f = e.target.files?.[0]
          e.target.value = ''
          if (!f) return
          const name = f.name.replace(/[^A-Za-z0-9._-]/g, '_').replace(/^\.+/, '') || 'picture.png'
          uploadPicture(file, name, f).then(
            () => { const [x0, , x1] = extent(space); onChange(setSpace(doc, { image: { file: name, x: 0, y: 0, width: space.width ?? Math.max(x1 - x0, 40) } })) },
            (err: Error) => onNotice?.(`The picture was not added: ${err.message}`),
          )
        }} />
      </div>
      <div className="floor-legend"><span>{HINT[tool]}</span>{cursor && <span className="mono">{cursor[0]}, {cursor[1]} {space.unit ?? ''}</span>}</div>
    </div>
  )
}
