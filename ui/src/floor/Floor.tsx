// The Floor view of a replay: the drawn space, a figure for each entity, a square for each
// resource unit. Its own canvas with its own pan and zoom; what to draw comes from scene().
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { State } from '../replay'
import { anchor, maps, type PlaceDoc, type Pt, type SpaceDoc } from './geometry'
import { extent, scene, stepOf, type Figure, type Scene } from './scene'

// Categorical colours for figures (entity type, or the value of the attribute picked), and a
// quieter set for the units of each pool.
const HUES = ['#2f6fde', '#e0752d', '#0e7a62', '#b0489b', '#8a6d1f', '#5b5fc7', '#c2413b', '#3b8ea5']
const POOLS = ['#4a5568', '#7a5c2e', '#2e6a7a', '#6b4a7a', '#5a6b2e', '#7a2e4a']
const INK = '#161a21', SOFT = '#6b7482', FAINT = '#cbd0d9', ROOM = '#f1f3f7', BLOCKED = '#d14343'

interface View { k: number; ox: number; oy: number } // screen = world * k + (ox, oy)
interface Tip { x: number; y: number; title: string; lines: string[] }

const order = (a: string, b: string) => (isNaN(+a) || isNaN(+b) ? a.localeCompare(b) : +a - +b)

export function Floor({ graph, state, t, onClickEntity }: { graph: any; state: State; t: number; onClickEntity?: (eid: number) => void }) {
  const space: SpaceDoc = graph.space
  const wrap = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const view = useRef<View | null>(null)
  const touched = useRef(false) // the user has panned or zoomed: a resize no longer refits
  const last = useRef<Scene>({ figures: [], units: [], counts: {} })
  const [size, setSize] = useState({ w: 0, h: 0 })
  const [by, setBy] = useState('type')
  const [attrs, setAttrs] = useState<string[]>([])
  const [legend, setLegend] = useState<string[]>([]) // every value seen, so a colour never changes hands
  const [tip, setTip] = useState<Tip | null>(null)
  const [, redraw] = useState(0)
  const step = stepOf(space)

  const fit = (w = size.w, h = size.h) => {
    if (!w || !h) return
    const [x0, y0, x1, y1] = extent(space)
    const pad = 28
    const k = Math.min((w - 2 * pad) / Math.max(x1 - x0, 1e-9), (h - 2 * pad) / Math.max(y1 - y0, 1e-9))
    view.current = { k, ox: (w - (x0 + x1) * k) / 2, oy: (h - (y0 + y1) * k) / 2 }
    touched.current = false
    redraw((n) => n + 1)
  }

  useLayoutEffect(() => {
    const el = wrap.current!
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  useLayoutEffect(() => {
    if (!touched.current || !view.current) fit()
  }, [size.w, size.h, space]) // eslint-disable-line react-hooks/exhaustive-deps

  // The value a figure is coloured by, and each value's colour (stable: sorted, not by first seen).
  const valueOf = (f: Figure) => String(by === 'type' ? (f.type ?? 'entity') : (f.attrs[by] ?? 'none'))
  const sc = scene({ graph }, state, t)
  const hue = (v: string) => HUES[Math.max(0, legend.indexOf(v)) % HUES.length]
  const poolIds: string[] = (graph.pools ?? []).filter((p: any) => p.place).map((p: any) => p.id)

  // The attributes seen so far fill the "colour by" list; the values seen so far, the legend.
  useEffect(() => {
    const names = new Set(attrs)
    const values = new Set(legend)
    for (const f of sc.figures) {
      for (const a in f.attrs) names.add(a)
      values.add(valueOf(f))
    }
    if (names.size !== attrs.length) setAttrs([...names].sort())
    if (values.size !== legend.length) setLegend([...values].sort(order))
  })

  // Draw. The replay re-renders this component every frame, so there is no loop here.
  useEffect(() => {
    const c = canvas.current
    const v = view.current
    const ctx = c?.getContext('2d')
    last.current = sc
    if (!c || !ctx || !v || !size.w) return
    const dpr = window.devicePixelRatio || 1
    if (c.width !== Math.round(size.w * dpr)) c.width = Math.round(size.w * dpr)
    if (c.height !== Math.round(size.h * dpr)) c.height = Math.round(size.h * dpr)
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, size.w, size.h)
    const S = ([x, y]: Pt): Pt => [x * v.k + v.ox, y * v.k + v.oy]
    const line = (pts: Pt[]) => {
      ctx.beginPath()
      pts.map(S).forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)))
    }
    ctx.font = `11px ${getComputedStyle(c).fontFamily}`
    ctx.lineJoin = ctx.lineCap = 'round'

    // The sheet, when the space says how big it is.
    if (space.width && space.height) {
      const [x, y] = S([0, 0])
      ctx.fillStyle = '#fff'
      ctx.fillRect(x, y, space.width * v.k, space.height * v.k)
    }
    const label = (p: PlaceDoc, x: number, y: number) => {
      const n = sc.counts[p.id]
      ctx.fillStyle = SOFT
      ctx.fillText(p.id.replace(/_/g, ' '), x, y)
      if (n) {
        const w = ctx.measureText(p.id + ' ').width
        ctx.fillStyle = INK
        ctx.fillText(String(n), x + w + 2, y)
      }
    }
    for (const p of space.places) {
      if (p.kind === 'area') {
        const [x, y] = S([p.x!, p.y!])
        ctx.fillStyle = ROOM
        ctx.strokeStyle = FAINT
        ctx.lineWidth = 1
        ctx.beginPath()
        ctx.roundRect(x, y, p.w! * v.k, p.h! * v.k, Math.min(8, step * v.k))
        ctx.fill()
        ctx.stroke()
        label(p, x + 2, y - 6)
      }
    }
    // Paths: light dashes.
    ctx.strokeStyle = FAINT
    ctx.lineWidth = 1.25
    ctx.setLineDash([4, 5])
    for (const p of maps(space).paths.values()) { line(p.pts); ctx.stroke() }
    ctx.setLineDash([])
    for (const p of space.places) {
      if (p.kind === 'line') {
        ctx.strokeStyle = 'rgb(14 122 98 / 0.13)'
        ctx.lineWidth = Math.max(6, step * v.k * 1.15)
        line(p.points!)
        ctx.stroke()
        const [x, y] = S(p.points![0])
        label(p, x - 8, y - Math.max(10, step * v.k))
      } else if (p.kind === 'point') {
        const [x, y] = S(anchor(p))
        ctx.strokeStyle = SOFT
        ctx.lineWidth = 1.25
        ctx.beginPath()
        ctx.arc(x, y, 3, 0, 2 * Math.PI)
        ctx.stroke()
        label(p, x + 7, y - 7)
      }
      ctx.strokeStyle = FAINT
      ctx.lineWidth = 1
      for (const s of p.spots ?? []) {
        const [x, y] = S(s)
        ctx.beginPath()
        ctx.arc(x, y, Math.max(2.5, step * v.k * 0.62), 0, 2 * Math.PI)
        ctx.stroke()
      }
    }
    ctx.strokeStyle = '#434b58'
    ctx.lineWidth = 2
    for (const w of space.walls ?? []) { line(w.points); ctx.stroke() }

    // Units: a square in the pool's colour. Idle: outlined. Busy: filled. Failed: grey, crossed.
    const u = Math.max(2.5, step * v.k * 0.34)
    for (const unit of sc.units) {
      const [x, y] = S([unit.x, unit.y])
      const col = unit.failed ? '#9ca4b0' : POOLS[Math.max(0, poolIds.indexOf(unit.pool)) % POOLS.length]
      ctx.beginPath()
      ctx.roundRect(x - u, y - u, 2 * u, 2 * u, u * 0.3)
      ctx.fillStyle = unit.busy && !unit.failed ? col : '#fff'
      ctx.fill()
      ctx.strokeStyle = col
      ctx.lineWidth = Math.max(1, u * 0.3)
      ctx.stroke()
      if (unit.failed) {
        ctx.beginPath()
        ctx.moveTo(x - u, y - u)
        ctx.lineTo(x + u, y + u)
        ctx.stroke()
      }
    }

    // Figures: head and shoulders seen from above, turned to the heading; a dot when too small.
    const r = step * v.k * 0.42
    for (const f of sc.figures) {
      const [x, y] = S([f.x, f.y])
      ctx.fillStyle = hue(valueOf(f))
      if (r < 2.5) {
        ctx.beginPath()
        ctx.arc(x, y, 2.5, 0, 2 * Math.PI)
        ctx.fill()
      } else {
        ctx.beginPath()
        ctx.ellipse(x, y, r * 0.55, r, f.heading, 0, 2 * Math.PI) // shoulders, across the heading
        ctx.fill()
        ctx.beginPath()
        ctx.arc(x + Math.cos(f.heading) * r * 0.12, y + Math.sin(f.heading) * r * 0.12, r * 0.5, 0, 2 * Math.PI)
        ctx.fillStyle = 'rgb(255 255 255 / 0.55)'
        ctx.fill()
      }
      if (f.blocked) {
        ctx.strokeStyle = BLOCKED
        ctx.lineWidth = 1.5
        ctx.beginPath()
        ctx.arc(x, y, Math.max(r, 2.5) + 3, 0, 2 * Math.PI)
        ctx.stroke()
      }
    }
    c.dataset.figures = String(sc.figures.length)
  })

  // Pan by drag, zoom by wheel about the pointer, click a figure, hover a place.
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null)
  const local = (e: { clientX: number; clientY: number }): Pt => {
    const b = canvas.current!.getBoundingClientRect()
    return [e.clientX - b.left, e.clientY - b.top]
  }
  const world = ([x, y]: Pt): Pt => [(x - view.current!.ox) / view.current!.k, (y - view.current!.oy) / view.current!.k]
  useEffect(() => {
    const c = canvas.current!
    const wheel = (e: WheelEvent) => {
      const v = view.current
      if (!v) return
      e.preventDefault()
      const [x, y] = local(e)
      const k = Math.min(Math.max(v.k * Math.exp(-e.deltaY * 0.0015), 0.05), 4000)
      view.current = { k, ox: x - ((x - v.ox) * k) / v.k, oy: y - ((y - v.oy) * k) / v.k }
      touched.current = true
      redraw((n) => n + 1)
    }
    c.addEventListener('wheel', wheel, { passive: false })
    return () => c.removeEventListener('wheel', wheel)
  }, [])

  const figureAt = (p: Pt): Figure | null => {
    const v = view.current!
    const [wx, wy] = world(p)
    const reach = Math.max(step * 0.5, 8 / v.k)
    let best: Figure | null = null
    let d = reach
    for (const f of last.current.figures) {
      const m = Math.hypot(f.x - wx, f.y - wy)
      if (m <= d) { best = f; d = m }
    }
    return best
  }
  const placeAt = (p: Pt): PlaceDoc | null => {
    const v = view.current!
    const [wx, wy] = world(p)
    const near = (q: Pt, px: number) => Math.hypot(q[0] - wx, q[1] - wy) * v.k < px
    for (const pl of [...space.places].reverse()) {
      if (pl.kind === 'area' ? wx >= pl.x! && wx <= pl.x! + pl.w! && wy >= pl.y! && wy <= pl.y! + pl.h! : pl.kind === 'point' ? near(anchor(pl), 10) : onLine(pl.points!, [wx, wy], Math.max(step, 8 / v.k))) return pl
    }
    return null
  }
  const hover = (p: Pt) => {
    const pl = placeAt(p)
    if (!pl) return setTip(null)
    const lines = graph.blocks.filter((b: any) => b.place === pl.id).map((b: any) => `${b.id}: ${Object.values(state.where).filter((w) => w === b.id).length}`)
    for (const pool of graph.pools ?? []) if (pool.place === pl.id) lines.push(`${pool.id}: ${Object.keys(state.pools[pool.id]?.busy ?? {}).length} of ${state.pools[pool.id]?.capacity ?? pool.size} busy`)
    setTip({ x: p[0], y: p[1], title: pl.id.replace(/_/g, ' '), lines: lines.length ? lines : ['no block here'] })
  }

  return (
    <div className="floor" ref={wrap}>
      <canvas
        ref={canvas} style={{ width: size.w, height: size.h }} aria-label="Floor"
        onPointerDown={(e) => { drag.current = { x: e.clientX, y: e.clientY, moved: false }; e.currentTarget.setPointerCapture(e.pointerId) }}
        onPointerMove={(e) => {
          const d = drag.current
          const v = view.current
          if (!d || !v) return hover(local(e))
          const dx = e.clientX - d.x, dy = e.clientY - d.y
          if (!d.moved && Math.hypot(dx, dy) < 4) return
          view.current = { ...v, ox: v.ox + dx, oy: v.oy + dy }
          drag.current = { x: e.clientX, y: e.clientY, moved: true }
          touched.current = true
          setTip(null)
          redraw((n) => n + 1)
        }}
        onPointerUp={(e) => {
          const d = drag.current
          drag.current = null
          if (d && !d.moved && view.current) {
            const f = figureAt(local(e))
            if (f) onClickEntity?.(f.eid)
          }
        }}
        onPointerLeave={() => setTip(null)}
      />
      <div className="floor-bar">
        <label>Colour by
          <select value={by} onChange={(e) => { setLegend([]); setBy(e.target.value) }}>
            <option value="type">type</option>
            {attrs.map((a) => <option key={a} value={a}>{a}</option>)}
          </select>
        </label>
        <button onClick={() => fit()}>Fit</button>
      </div>
      <div className="floor-legend">
        {legend.map((v) => <span key={v}><i style={{ background: hue(v) }} />{v}</span>)}
        {poolIds.map((id, i) => <span key={id}><i className="sq" style={{ background: POOLS[i % POOLS.length] }} />{id.replace(/_/g, ' ')}</span>)}
      </div>
      {tip && (
        <div className="floor-tip" style={{ left: tip.x + 14, top: tip.y + 14 }}>
          <b>{tip.title}</b>
          {tip.lines.map((l) => <div key={l}>{l}</div>)}
        </div>
      )}
    </div>
  )
}

// Is `p` within `reach` of the polyline?
function onLine(pts: Pt[], p: Pt, reach: number): boolean {
  for (let i = 0; i + 1 < pts.length; i++) {
    const [ax, ay] = pts[i], [bx, by] = pts[i + 1]
    const len2 = (bx - ax) ** 2 + (by - ay) ** 2
    const f = len2 ? Math.min(1, Math.max(0, ((p[0] - ax) * (bx - ax) + (p[1] - ay) * (by - ay)) / len2)) : 0
    if (Math.hypot(p[0] - ax - f * (bx - ax), p[1] - ay - f * (by - ay)) <= reach) return true
  }
  return false
}
