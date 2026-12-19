// Drawing a space's shapes and looks. A property is a constant or {"js": "<expression>"}; an
// expression that throws, or gives the wrong kind of value, marks its shape and the property
// falls back to its default, so the animation never stops for it.
import { compile } from './expr'
import type { E, S, U } from './run'

export type Shape = Record<string, any>
export interface Scope { s: S; e?: E; u?: U; i?: number }
// A region a click can land on: `trace` replays its outline under the transform `m`.
export interface Hit { m: DOMMatrix; trace: (ctx: CanvasRenderingContext2D) => void; code: string; scope: Scope; shape: Shape }
export interface Mark { x: number; y: number; message: string }
export interface Env {
  k: number // screen pixels per unit of the space
  trusted: boolean // false: no expression is evaluated, every property takes its constant or default
  font: string
  errors: Map<object, string>
  hits: Hit[]
  marks: Mark[]
  count: number // shapes drawn this frame
  chart?: (ctx: CanvasRenderingContext2D, of: Record<string, string>, w: number, h: number, s: S) => void
  picture?: (name: unknown) => HTMLImageElement | undefined // an image shape's picture, once it has loaded
  fill?: string // a look drawn for an agent in a state with a fill: every shape that fills takes it
}

const NAMES = ['s', 'e', 'u', 'i']
type Kind = 'number' | 'bool' | 'colour' | 'text'
const ok: Record<Kind, (v: unknown) => boolean> = {
  number: (v) => typeof v === 'number' && Number.isFinite(v),
  bool: (v) => typeof v === 'boolean',
  colour: (v) => v === null || typeof v === 'string',
  text: (v) => typeof v === 'string' || typeof v === 'number',
}

// The value of `item[key]` now: its constant, or its expression's value, or `def`.
export function value<T>(item: Shape, key: string, kind: Kind, def: T, scope: Scope, env: Env): T {
  const v = item[key]
  if (v === undefined) return def
  if (v === null || typeof v !== 'object') return ok[kind](v) ? v : def
  if (!env.trusted || typeof v.js !== 'string') return def
  try {
    const got = compile(v.js, NAMES)(scope.s, scope.e, scope.u, scope.i)
    if (!ok[kind](got)) throw new Error(`gave ${typeof got === 'string' ? JSON.stringify(got) : String(got)}, not a ${kind}`)
    return got as T
  } catch (err) {
    env.errors.set(item, `${key}: ${(err as Error).message}`)
    return def
  }
}

const DEFAULT_FILL: Record<string, string | null> = { rect: '#cbd0d9', oval: '#cbd0d9', text: '#161a21', image: null, chart: '#ffffff' }
const DEFAULT_STROKE: Record<string, string | null> = { line: '#434b58', polyline: '#434b58', image: '#9ca4b0', chart: '#cbd0d9' }

const zOf = (sh: Shape, scope: Scope, env: Env) => value(sh, 'z', 'number', 0, scope, env)
// Shapes in drawing order: by z, ties in the order written.
export function byZ(shapes: Shape[], scope: Scope, env: Env): [Shape, number][] {
  return shapes.map((sh, n) => [sh, zOf(sh, scope, env), n] as const).sort((a, b) => a[1] - b[1] || a[2] - b[2]).map(([sh, z]) => [sh, z])
}

// Draw one shape, `repeat` times, at the context's current origin. `click`: the code a click
// runs when the shape has none of its own (its group's, or its look's).
export function drawShape(ctx: CanvasRenderingContext2D, sh: Shape, scope: Scope, env: Env, click?: string): void {
  if (sh.repeat === undefined) return one(ctx, sh, scope, env, click)
  const n = Math.min(value(sh, 'repeat', 'number', 1, scope, env), 10_000) // ponytail: a cap, so a wrong expression cannot hang the page
  for (let i = 0; i < n; i++) one(ctx, sh, { ...scope, i }, env, click)
}

function one(ctx: CanvasRenderingContext2D, sh: Shape, scope: Scope, env: Env, click?: string): void {
  const k = env.k
  const num = (key: string, def: number) => value(sh, key, 'number', def, scope, env)
  const shown = value(sh, 'visible', 'bool', true, scope, env)
  ctx.save()
  ctx.translate(num('x', 0) * k, num('y', 0) * k)
  if (shown) {
    ctx.rotate((num('rotation', 0) * Math.PI) / 180)
    const scale = num('scale', 1)
    ctx.scale(scale, scale)
    ctx.globalAlpha *= Math.min(1, Math.max(0, num('opacity', 1)))
    const code = typeof sh.on_click === 'string' ? sh.on_click : click
    const own = value<string | null>(sh, 'fill', 'colour', DEFAULT_FILL[sh.kind] ?? null, scope, env)
    const fill = own && env.fill ? env.fill : own
    const stroke = value<string | null>(sh, 'stroke', 'colour', DEFAULT_STROKE[sh.kind] ?? null, scope, env)
    ctx.lineWidth = num('stroke_width', 1.5) // ponytail: in screen pixels before the shape's own scale; divide by it if scaled outlines look heavy
    let trace: ((c: CanvasRenderingContext2D) => void) | null = null
    if (sh.kind === 'group') {
      for (const [child] of byZ(sh.shapes ?? [], scope, env)) drawShape(ctx, child, scope, env, code)
    } else if (sh.kind === 'text') {
      const text = String(value<string | number>(sh, 'text', 'text', '', scope, env))
      const size = num('size', 1) * k
      const align = (typeof sh.align === 'string' ? sh.align : 'left') as CanvasTextAlign
      ctx.font = `${size}px ${env.font}`
      ctx.textAlign = align
      if (fill) { ctx.fillStyle = fill; ctx.fillText(text, 0, 0) }
      if (stroke) { ctx.strokeStyle = stroke; ctx.strokeText(text, 0, 0) }
      const w = ctx.measureText(text).width
      const x0 = align === 'center' ? -w / 2 : align === 'right' ? -w : 0
      trace = (c) => c.rect(x0, -size, w, size * 1.25)
    } else {
      const w = num('w', 1) * k, h = num('h', 1) * k
      if (sh.kind === 'rect' || sh.kind === 'image' || sh.kind === 'chart') {
        const r = sh.kind === 'rect' ? Math.max(0, num('radius', 0)) * k : 0
        trace = (c) => (r ? c.roundRect(0, 0, w, h, r) : c.rect(0, 0, w, h))
      } else if (sh.kind === 'oval') {
        trace = (c) => c.ellipse(0, 0, Math.abs(w) / 2, Math.abs(h) / 2, 0, 0, 2 * Math.PI)
      } else {
        const pts: [number, number][] = sh.points ?? []
        const closed = value(sh, 'closed', 'bool', false, scope, env)
        trace = (c) => {
          pts.forEach(([x, y], n) => (n ? c.lineTo(x * k, y * k) : c.moveTo(x * k, y * k)))
          if (closed) c.closePath()
        }
      }
      ctx.beginPath()
      trace(ctx)
      if (fill) { ctx.fillStyle = fill; ctx.fill() }
      if (stroke) { ctx.strokeStyle = stroke; ctx.stroke() }
      if (sh.kind === 'chart' && sh.of) env.chart?.(ctx, sh.of, w, h, scope.s)
      const img = sh.kind === 'image' ? env.picture?.(sh.file) : undefined
      if (img) ctx.drawImage(img, 0, 0, w, h)
      else if (sh.kind === 'image') { // not to hand (still loading, or a trace opened without its folder): its box and name
        ctx.fillStyle = '#6b7482'
        ctx.font = `11px ${env.font}`
        ctx.textAlign = 'left'
        ctx.fillText(String(sh.file ?? ''), 4, 14)
      }
    }
    if (code && trace) env.hits.push({ m: ctx.getTransform(), trace, code, scope, shape: sh })
    env.count++
  }
  const message = env.errors.get(sh)
  if (message) { // marked where the shape is, shown or not
    const m = ctx.getTransform()
    const dpr = typeof devicePixelRatio === 'number' ? devicePixelRatio : 1
    env.marks.push({ x: m.e / dpr, y: m.f / dpr, message: `${sh.id ?? sh.kind}: ${message}` })
  }
  ctx.restore()
}

// A look: its shapes round the figure at screen point (x, y), turned to `heading` when it faces.
export function drawLook(ctx: CanvasRenderingContext2D, look: Shape, x: number, y: number, heading: number, scope: Scope, env: Env): void {
  ctx.save()
  ctx.translate(x, y)
  if (look.face) ctx.rotate(heading)
  for (const [sh] of byZ(look.shapes ?? [], scope, env)) drawShape(ctx, sh, scope, env, typeof look.on_click === 'string' ? look.on_click : undefined)
  ctx.restore()
}

// Does the drawing hold any JavaScript? Then the page asks before it evaluates anything.
export function hasJs(v: unknown): boolean {
  if (Array.isArray(v)) return v.some(hasJs)
  if (!v || typeof v !== 'object') return false
  const o = v as Record<string, unknown>
  return typeof o.js === 'string' || typeof o.on_click === 'string' || Object.values(o).some(hasJs)
}
