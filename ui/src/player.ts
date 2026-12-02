import type { Layout, Pt } from './layout'
import { applyRow, type Row, type State } from './replay'

export const BATCH = 10000 // the first fetch, before the trace's density is known
export const MIN_FETCH = 2000
export const MAX_FETCH = 100000 // the server's cap per pull
const LOOKAHEAD_S = 5

// Rows to ask for: what the next 5 seconds of playback will use at this speed, given how many
// rows the trace holds per sim unit. Slow speeds stay light, fast ones never starve.
export function fetchSize(rowsPerUnit: number | null, speed: number): number {
  if (rowsPerUnit === null) return BATCH
  return Math.round(Math.min(MAX_FETCH, Math.max(MIN_FETCH, rowsPerUnit * speed * LOOKAHEAD_S)))
}
export const GLIDE_MS = 300

export interface Source {
  state(t: number): Promise<{ state: State; rows: Row[] }>
  pull(afterSeq: number, count: number): Promise<{ rows: Row[]; done: boolean }>
}
export interface Glide { eid: number; from: string; to: string; startedWall: number }
export interface Dot { eid: number; x: number; y: number }

// Plays one rep. DOM-free: tick() is driven by drive() in the browser and directly in tests.
export class Player {
  t = 0
  speed = 1
  playing = false
  state: State = { t: 0, seq: -1, where: {}, blocked: {}, out: {}, pools: {}, vars: {}, gates: {} }
  error: Error | null = null // set when a pull or seek fails; clear it to resume
  end: number
  private source: Source
  private buf: Row[] = []
  private head = 0
  private pulling = false
  private done = false
  private ready = false
  private gen = 0
  private exit: { eid: number; from: string } | null = null
  private density: number | null = null // rows per sim unit, measured from the last fetch

  constructor(source: Source, end: number) {
    this.source = source
    this.end = end
  }

  get isReady() { return this.ready }

  tick(wallDt: number, now = performance.now()): Glide[] {
    const glides: Glide[] = []
    if (!this.ready) return glides
    const target = this.playing ? Math.min(this.end, this.t + wallDt * this.speed) : this.t
    while (this.head < this.buf.length && this.buf[this.head][1] <= target) {
      const r = this.buf[this.head++]
      const [, , kind, e, b] = r
      if ((kind === 'enter' || kind === 'drop') && this.exit?.eid === e) glides.push({ eid: e, from: this.exit.from, to: b!, startedWall: now })
      this.exit = kind === 'exit' ? { eid: e!, from: b! } : null
      applyRow(this.state, r)
    }
    const starved = this.head === this.buf.length && !this.done
    // Starved: hold at the last applied row, never show a time whose rows are not here yet.
    this.t = starved ? Math.min(target, Math.max(this.t, this.state.t)) : target
    if (!starved && this.head === this.buf.length && this.t >= this.end) this.playing = false
    this.fill()
    return glides
  }

  // Never rejects. On failure it sets error, pauses, and keeps the previous state and t.
  async seek(t: number): Promise<void> {
    t = Math.max(0, Math.min(this.end, t))
    const g = ++this.gen
    const wasReady = this.ready
    this.ready = false
    let got: Awaited<ReturnType<Source['state']>>
    try {
      got = await this.source.state(t)
    } catch (e) {
      if (g === this.gen) this.fail(e as Error, wasReady)
      return
    }
    if (g !== this.gen) return
    this.state = structuredClone(got.state)
    for (const r of got.rows) applyRow(this.state, r)
    this.t = t
    this.buf = []
    this.head = 0
    this.done = false
    this.error = null
    this.exit = null
    this.ready = true
    this.fill()
  }

  private fill() {
    const want = fetchSize(this.density, this.speed)
    // refill when a fifth of a fetch is left; a speed change resizes the next fetch, nothing buffered is dropped
    if (this.pulling || this.done || this.error || this.buf.length - this.head >= want / 5) return
    const g = this.gen
    const after = this.head < this.buf.length ? this.buf[this.buf.length - 1][0] : this.state.seq
    this.pulling = true
    this.source.pull(after, want).then(
      ({ rows, done }) => {
        this.pulling = false
        if (g !== this.gen) return
        const span = rows.length > 1 ? rows[rows.length - 1][1] - rows[0][1] : 0
        if (span > 0) this.density = rows.length / span
        this.buf = this.buf.slice(this.head).concat(rows)
        this.head = 0
        this.done = done
      },
      (e: Error) => {
        this.pulling = false
        if (g === this.gen) this.fail(e, this.ready)
      },
    )
  }

  // Pauses with error set. No pulls until the caller clears error (then the next tick retries) or seeks.
  private fail(e: Error, ready: boolean) {
    this.error = e
    this.playing = false
    this.ready = ready
  }
}

// Calls player.tick once per animation frame. Returns a stop function.
export function drive(p: Player, onFrame: (glides: Glide[]) => void): () => void {
  let last = performance.now()
  let id = 0
  const step = (now: number) => {
    onFrame(p.tick(Math.max(0, now - last) / 1000, now))
    last = now
    id = requestAnimationFrame(step)
  }
  id = requestAnimationFrame(step)
  return () => cancelAnimationFrame(id)
}

const STEP = 12
const PAD = 8

// Where each visible entity is drawn, in flow coordinates.
export function placeDots(lay: Layout, state: State, glides: Glide[], now: number): Dot[] {
  const out: Dot[] = []
  const moving = new Map<number, Glide>()
  for (const g of glides) if (now - g.startedWall < GLIDE_MS) moving.set(g.eid, g)
  for (const [eid, g] of moving) {
    const edge = lay.edges.find((e) => e.from === g.from && e.to === g.to)
    if (edge && edge.points.length > 1) out.push({ eid, ...along(edge.points, (now - g.startedWall) / GLIDE_MS) })
    else moving.delete(eid) // no edge: jump straight to the block
  }
  const inside: Record<string, number[]> = {}
  for (const [k, w] of Object.entries(state.where)) if (typeof w === 'string' && !moving.has(+k)) (inside[w] ??= []).push(+k)
  for (const n of lay.nodes) {
    const cols = Math.max(1, Math.floor((n.w - 2 * PAD) / STEP) + 1)
    const rows = Math.max(1, Math.floor((n.h - 2 * PAD) / STEP) + 1)
    // Fill rows from the bottom up, left to right.
    // ponytail: a block holding more than cols*rows stacks the overflow on the top row; the counter shows the true count.
    ;(inside[n.id] ?? []).forEach((eid, i) => {
      const row = Math.min(rows - 1, Math.floor(i / cols))
      out.push({ eid, x: n.x + PAD + (i % cols) * STEP, y: n.y + n.h - PAD - row * STEP })
    })
  }
  return out
}

export function along(pts: Pt[], f: number): Pt {
  const lens = pts.slice(1).map((p, i) => Math.hypot(p.x - pts[i].x, p.y - pts[i].y))
  let d = Math.max(0, Math.min(1, f)) * lens.reduce((a, b) => a + b, 0)
  for (let i = 0; i < lens.length; i++) {
    if (d <= lens[i] && lens[i] > 0) {
      const k = d / lens[i]
      return { x: pts[i].x + (pts[i + 1].x - pts[i].x) * k, y: pts[i].y + (pts[i + 1].y - pts[i].y) * k }
    }
    d -= lens[i]
  }
  return pts[pts.length - 1]
}

// Nearest dot within r of (x, y), in flow coordinates.
export function hitTest(dots: Dot[], x: number, y: number, r: number): number | null {
  let best: number | null = null
  let bd = r * r
  for (const d of dots) {
    const dd = (d.x - x) ** 2 + (d.y - y) ** 2
    if (dd <= bd) {
      bd = dd
      best = d.eid
    }
  }
  return best
}
