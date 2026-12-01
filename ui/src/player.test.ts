import { expect, test } from 'vitest'
import clinic from './__fixtures__/clinic.json'
import { hitTest, placeDots, Player } from './player'
import { applyRow, newState, type Row, type State } from './replay'
import type { Layout } from './layout'

const rows = clinic.rows as Row[]
const end = rows[rows.length - 1][1]
const flush = () => new Promise((r) => setTimeout(r, 0))

function replayTo(t: number): State {
  const s = newState(clinic.meta)
  for (const r of rows) if (r[1] <= t) applyRow(s, r)
  return s
}

// Fake server over the fixture. manual: pulls wait for release(). chunk: rows per pull.
function fake({ manual = false, chunk = Infinity } = {}) {
  const waiting: (() => void)[] = []
  const src = {
    pulls: 0,
    release: () => waiting.splice(0).forEach((go) => go()),
    async state(t: number) {
      return { state: newState(clinic.meta), rows: rows.filter((r) => r[1] <= t) }
    },
    pull(after: number, count: number) {
      src.pulls++
      const out = rows.filter((r) => r[0] > after).slice(0, Math.min(count, chunk))
      const res = { rows: out, done: out.length === 0 || out[out.length - 1][0] === rows[rows.length - 1][0] }
      return new Promise<typeof res>((ok) => (manual ? waiting.push(() => ok(res)) : ok(res)))
    },
  }
  return src
}

test('burst: one tick past a shared t applies every row at that t', async () => {
  const counts = new Map<number, number>()
  for (const r of rows) counts.set(r[1], (counts.get(r[1]) ?? 0) + 1)
  const tb = [...counts].find(([t, n]) => n >= 10 && t > 0)![0]
  const times = [...counts.keys()]
  const prev = times[times.indexOf(tb) - 1]
  const next = times[times.indexOf(tb) + 1]
  const burst = rows.filter((r) => r[1] === tb)
  const pairs = burst.filter((r, i) => r[2] === 'exit' && ['enter', 'drop'].includes(burst[i + 1]?.[2]) && burst[i + 1][3] === r[3]).length

  const p = new Player(fake(), end)
  await p.seek(prev)
  await flush()
  p.playing = true
  const glides = p.tick((tb + next) / 2 - prev)
  expect(p.t).toBeGreaterThanOrEqual(tb)
  expect(p.t).toBeLessThan(next)
  expect(p.state.seq).toBe(burst[burst.length - 1][0])
  expect(p.state).toEqual(replayTo(tb))
  expect(pairs).toBeGreaterThan(0)
  expect(glides.length).toBe(pairs)
})

test('holds when starved: t never passes the first unapplied row', async () => {
  const src = fake({ manual: true, chunk: 50 })
  const p = new Player(src, end)
  await p.seek(0)
  p.playing = true
  p.speed = 100
  for (let i = 0; i < 40; i++) {
    for (let j = 0; j < 3; j++) {
      p.tick(1)
      const next = rows[p.state.seq + 1]
      if (next) expect(p.t).toBeLessThanOrEqual(next[1])
    }
    src.release()
    await flush()
  }
  expect(p.t).toBeGreaterThan(0)
})

test('seek backward equals replaying the fixture from 0 to t', async () => {
  const p = new Player(fake(), end)
  await p.seek(0)
  await flush()
  p.playing = true
  p.tick(500)
  expect(p.t).toBe(500)
  await p.seek(200)
  expect(p.t).toBe(200)
  expect(p.state).toEqual(replayTo(200))
})

test('one pull at a time', async () => {
  const src = fake({ manual: true })
  const p = new Player(src, end)
  await p.seek(0)
  p.playing = true
  for (let i = 0; i < 50; i++) p.tick(0.1)
  expect(src.pulls).toBe(1)
})

test('a pull pending across a seek is discarded', async () => {
  const src = fake({ manual: true, chunk: 50 })
  const p = new Player(src, end)
  await p.seek(0)
  await p.seek(300)
  src.release()
  await flush()
  p.tick(0)
  expect(p.state).toEqual(replayTo(300))
})

test('dotAt: hit at a drawn dot, miss 20px away', () => {
  const lay: Layout = {
    nodes: [{ id: 'consult', x: 100, y: 50, w: 160, h: 76 }, { id: 'home', x: 400, y: 50, w: 160, h: 76 }],
    edges: [{ from: 'consult', out: 'out', to: 'home', in: 'inp', points: [{ x: 260, y: 88 }, { x: 400, y: 88 }] }],
  }
  const s = newState(clinic.meta)
  s.where = { '7': 'consult', '8': 'consult', '9': ['batch', 1] }
  const dots = placeDots(lay, s, [{ eid: 8, from: 'consult', to: 'home', startedWall: 0 }], 150)
  expect(dots.map((d) => d.eid).sort()).toEqual([7, 8])
  const g = dots.find((d) => d.eid === 8)!
  expect(g.x).toBeCloseTo(330)
  expect(g.y).toBeCloseTo(88)
  const d = dots.find((d) => d.eid === 7)!
  expect(hitTest(dots, d.x, d.y, 6)).toBe(7)
  expect(hitTest(dots, d.x + 20, d.y, 6)).toBe(null)
})
