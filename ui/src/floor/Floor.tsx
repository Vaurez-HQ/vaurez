// The Floor view of a replay: the drawn space, a figure for each entity, a square for each
// resource unit. Its own canvas with its own pan and zoom; what to draw comes from scene().
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { State } from '../replay'
import { anchor, maps, type PlaceDoc, type Pt, type SpaceDoc } from './geometry'
import { getSeries } from '../api'
import { compile } from './expr'
import { runView } from './run'
import { extent, scene, stepOf, type Figure, type Scene } from './scene'
import { byZ, drawLook, drawShape, value, type Env, type Hit, type Mark, type Shape } from './shapes'

// What a drawing's on_click can do: move the replay, open things. It cannot change the run.
export interface ViewApi { open(e: unknown): void; chart(id: string): void; select(id: string): void; seek(t: number): void; speed(x: number): void; play(): void; pause(): void }

// Categorical colours for figures (entity type, or the value of the attribute picked), and a
// quieter set for the units of each pool.
const HUES = ['#2f6fde', '#e0752d', '#0e7a62', '#b0489b', '#8a6d1f', '#5b5fc7', '#c2413b', '#3b8ea5']
const POOLS = ['#4a5568', '#7a5c2e', '#2e6a7a', '#6b4a7a', '#5a6b2e', '#7a2e4a']
const INK = '#161a21', SOFT = '#6b7482', FAINT = '#cbd0d9', ROOM = '#f1f3f7', BLOCKED = '#d14343'

interface View { k: number; ox: number; oy: number } // screen = world * k + (ox, oy)
interface Tip { x: number; y: number; title: string; lines: string[] }

const order = (a: string, b: string) => (isNaN(+a) || isNaN(+b) ? a.localeCompare(b) : +a - +b)

export function Floor({ graph, state, t, rep = 0, end = 0, trusted = false, api, onClickEntity }: {
  graph: any; state: State; t: number; rep?: number; end?: number
  trusted?: boolean // the user said yes to this file's JavaScript; until then every property draws its default
  api?: ViewApi; onClickEntity?: (eid: number) => void
}) {
  const space: SpaceDoc = graph.space
  const wrap = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const view = useRef<View | null>(null)
  const touched = useRef(false) // the user has panned or zoomed: a resize no longer refits
  const last = useRef<Scene>({ figures: [], units: [], counts: {} })
  const drawn = useRef<{ hits: Hit[]; marks: Mark[] }>({ hits: [], marks: [] })
  // A chart shape reads the run's series: one fetch per replication, only when a chart is drawn.
  const [series, setSeries] = useState<any>(null)
  const charts = JSON.stringify([graph.space.shapes ?? [], graph.space.looks ?? {}]).includes('"chart"')
  useEffect(() => {
    if (!charts || !end) return
    let live = true
    getSeries(rep, 0, end, 400).then((got) => live && setSeries(got), () => {})
    return () => { live = false }
  }, [charts, rep, end])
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
    const family = getComputedStyle(c).fontFamily
    ctx.font = `11px ${family}`
    ctx.lineJoin = ctx.lineCap = 'round'

    // The drawing: shapes by z (under the floor, over it, over the figures), looks, place styles.
    const run = runView({ graph }, state, t, sc)
    const env: Env = {
      k: v.k, trusted, font: family, errors: new Map(), hits: [], marks: [], count: 0,
      chart: (cx, of, w, h) => {
        const ys: number[] | undefined = series && (of.block ? series.contents?.[of.block] : of.pool ? series.busy?.[of.pool] : of.out ? series.out?.[of.out] : series.vars?.[of.var])
        if (!ys || !end) return
        const top = Math.max(1, ...ys)
        let now = 0
        cx.beginPath()
        for (let n = 0; n < ys.length && series.t[n] <= t; n++) {
          const x = (series.t[n] / end) * w, y = h - 2 - (ys[n] / top) * (h - 4)
          if (n) cx.lineTo(x, y)
          else cx.moveTo(x, y)
          now = ys[n]
        }
        cx.strokeStyle = '#0e7a62'
        cx.lineWidth = 1.5
        cx.stroke()
        cx.fillStyle = INK
        cx.font = `11px ${family}`
        cx.textAlign = 'left'
        cx.fillText(`${Object.values(of)[0]}: ${now}`, 4, 13)
      },
    }
    const shapes = byZ((space as any).shapes ?? [], { s: run.s }, env)
    const layer = (from: number, to: number) => {
      ctx.save()
      ctx.translate(v.ox, v.oy)
      for (const [sh, z] of shapes) if (z >= from && z < to) drawShape(ctx, sh, { s: run.s }, env)
      ctx.restore()
      ctx.font = `11px ${family}`
      ctx.textAlign = 'left'
    }
    // A place's style: fill, stroke, label, visible; each a constant or JavaScript.
    const styled = (p: PlaceDoc, fill: string | null, stroke: string | null) => {
      const st: Shape = (p as any).style ?? {}
      const out = {
        visible: value(st, 'visible', 'bool', true, { s: run.s }, env),
        fill: value<string | null>(st, 'fill', 'colour', fill, { s: run.s }, env),
        stroke: value<string | null>(st, 'stroke', 'colour', stroke, { s: run.s }, env),
        label: String(value<string | number>(st, 'label', 'text', p.id.replace(/_/g, ' '), { s: run.s }, env)),
      }
      const message = env.errors.get(st)
      if (message) env.marks.push({ x: S(anchor(p))[0], y: S(anchor(p))[1], message: `${p.id} style: ${message}` })
      return out
    }
    const styles = new Map(space.places.map((p) => [p.id, styled(p, p.kind === 'area' ? ROOM : p.kind === 'line' ? 'rgb(14 122 98 / 0.13)' : null, p.kind === 'line' ? null : p.kind === 'area' ? FAINT : SOFT)]))

    // The sheet, when the space says how big it is.
    if (space.width && space.height) {
      const [x, y] = S([0, 0])
      ctx.fillStyle = '#fff'
      ctx.fillRect(x, y, space.width * v.k, space.height * v.k)
    }
    layer(-Infinity, 0)
    const label = (p: PlaceDoc, x: number, y: number) => {
      const n = sc.counts[p.id]
      const text = styles.get(p.id)!.label
      ctx.fillStyle = SOFT
      ctx.fillText(text, x, y)
      if (n) {
        const w = ctx.measureText(text + ' ').width
        ctx.fillStyle = INK
        ctx.fillText(String(n), x + w + 2, y)
      }
    }
    for (const p of space.places) {
      const st = styles.get(p.id)!
      if (p.kind === 'area' && st.visible) {
        const [x, y] = S([p.x!, p.y!])
        ctx.lineWidth = 1
        ctx.beginPath()
        ctx.roundRect(x, y, p.w! * v.k, p.h! * v.k, Math.min(8, step * v.k))
        if (st.fill) { ctx.fillStyle = st.fill; ctx.fill() }
        if (st.stroke) { ctx.strokeStyle = st.stroke; ctx.stroke() }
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
      const st = styles.get(p.id)!
      if (!st.visible) continue
      if (p.kind === 'line') {
        if (st.fill) {
          ctx.strokeStyle = st.fill
          ctx.lineWidth = Math.max(6, step * v.k * 1.15)
          line(p.points!)
          ctx.stroke()
        }
        const [x, y] = S(p.points![0])
        label(p, x - 8, y - Math.max(10, step * v.k))
      } else if (p.kind === 'point') {
        const [x, y] = S(anchor(p))
        ctx.lineWidth = 1.25
        ctx.beginPath()
        ctx.arc(x, y, 3, 0, 2 * Math.PI)
        if (st.fill) { ctx.fillStyle = st.fill; ctx.fill() }
        if (st.stroke) { ctx.strokeStyle = st.stroke; ctx.stroke() }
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
    layer(0, 100.000001)
    const looks = (space as any).looks ?? {}

    // Units: a square in the pool's colour. Idle: outlined. Busy: filled. Failed: grey, crossed.
    const u = Math.max(2.5, step * v.k * 0.34)
    for (const unit of sc.units) {
      const [x, y] = S([unit.x, unit.y])
      const look = looks.pools?.[unit.pool]
      if (look) {
        drawLook(ctx, look, x, y, 0, { s: run.s, u: run.unit(unit.pool, unit.index) }, env)
        continue
      }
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
      const look = f.type === null ? undefined : looks.entities?.[f.type]
      ctx.fillStyle = hue(valueOf(f))
      if (look) {
        drawLook(ctx, look, x, y, f.heading, { s: run.s, e: run.entity(f.eid) }, env)
      } else if (r < 2.5) {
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
    layer(100.000001, Infinity)
    // An expression that failed: a red mark where its shape is; hover it for the message.
    for (const m of env.marks) {
      ctx.fillStyle = BLOCKED
      ctx.beginPath()
      ctx.arc(m.x, m.y, 5, 0, 2 * Math.PI)
      ctx.fill()
      ctx.fillStyle = '#fff'
      ctx.font = `bold 9px ${family}`
      ctx.textAlign = 'center'
      ctx.fillText('!', m.x, m.y + 3)
      ctx.textAlign = 'left'
    }
    drawn.current = env
    c.dataset.figures = String(sc.figures.length)
    c.dataset.shapes = String(env.count)
    c.dataset.first = sc.figures.length ? JSON.stringify(S([sc.figures[0].x, sc.figures[0].y])) : '' // where the first figure is on screen, for the browser test
    c.dataset.errors = String(env.marks.length)
  })

  // The topmost click region of the drawing under a screen point, if any.
  const hitAt = ([x, y]: Pt): Hit | null => {
    const ctx = canvas.current?.getContext('2d')
    if (!ctx) return null
    const dpr = window.devicePixelRatio || 1
    for (const h of [...drawn.current.hits].reverse()) {
      ctx.save()
      ctx.setTransform(h.m)
      ctx.beginPath()
      h.trace(ctx)
      const inside = ctx.isPointInPath(x * dpr, y * dpr)
      ctx.restore()
      if (inside) return h
    }
    return null
  }
  const click = (p: Pt) => {
    const h = hitAt(p)
    if (h && trusted && api) {
      try {
        compile(h.code, ['view', 'e', 'u', 's', 'i'], true)(api, h.scope.e, h.scope.u, h.scope.s, h.scope.i)
      } catch (err) {
        setTip({ x: p[0], y: p[1], title: 'on_click failed', lines: [(err as Error).message] })
      }
      return
    }
    const f = figureAt(p)
    if (f) onClickEntity?.(f.eid)
  }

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
    const mark = drawn.current.marks.find((m) => Math.hypot(m.x - p[0], m.y - p[1]) < 9)
    if (mark) return setTip({ x: p[0], y: p[1], title: 'drawing error', lines: [mark.message] })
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
          if (d && !d.moved && view.current) click(local(e))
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
        {/* the built-in colours only: a type or pool with a look of its own is not in the legend */}
        {legend.filter((v) => by !== 'type' || !graph.space.looks?.entities?.[v]).map((v) => <span key={v}><i style={{ background: hue(v) }} />{v}</span>)}
        {poolIds.map((id, i) => !graph.space.looks?.pools?.[id] && <span key={id}><i className="sq" style={{ background: POOLS[i % POOLS.length] }} />{id.replace(/_/g, ' ')}</span>)}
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
