import { expect, test } from 'vitest'
import assembly from './__fixtures__/assembly.json'
import clinic from './__fixtures__/clinic.json'
import { counters, layout } from './layout'
import type { State } from './replay'

const graph = assembly.meta.graph

test('layout gives every block a node and every connection an edge, flowing right', async () => {
  const l = await layout(graph)
  expect(l.nodes.map((n) => n.id).sort()).toEqual(graph.blocks.map((b: any) => b.id).sort())
  expect(l.edges.length).toBe(graph.connections.length)
  for (const e of l.edges) expect(e.points.length).toBeGreaterThanOrEqual(2)
  const near = (id: string, p: { x: number; y: number }) => {
    const n = l.nodes.find((m) => m.id === id)!
    const tol = 2
    return p.x >= n.x - tol && p.x <= n.x + n.w + tol && p.y >= n.y - tol && p.y <= n.y + n.h + tol
  }
  l.edges.forEach((e, i) => {
    const c = graph.connections[i]
    expect([e.from, e.out, e.to, e.in]).toEqual([c.from, c.out, c.to, c.in])
    expect(near(e.from, e.points[0])).toBe(true)
    expect(near(e.to, e.points[e.points.length - 1])).toBe(true)
  })
  const x = (id: string) => l.nodes.find((n) => n.id === id)!.x
  const source = graph.blocks.find((b: any) => b.type === 'Source')!.id
  const sink = graph.blocks.find((b: any) => b.type === 'Sink')!.id
  expect(x(source)).toBeLessThan(x(sink))
})

test('counters at row 4999 match counts computed from where', () => {
  const s = assembly.states[4] as unknown as State
  expect(s.seq).toBe(4999)
  const c = counters(s, graph)
  expect(Object.keys(c).sort()).toEqual(graph.blocks.map((b: any) => b.id).sort())
  let seen = 0
  for (const b of graph.blocks as any[]) {
    const here = Object.entries(s.where).filter(([, w]) => w === b.id).map(([k]) => k)
    seen += here.length
    expect(c[b.id].contents).toBe(here.length)
    expect(c[b.id].blocked).toBe(Object.values(s.blocked).filter((w) => w === b.id).length)
    if (b.options) {
      const pools = [...new Set(b.options.flatMap((o: any) => Object.keys(o)))] as string[]
      let busy = 0
      for (const p of pools) busy += Object.values(s.pools[p].busy).filter((e) => here.includes(String(e))).length
      expect(c[b.id].busy).toBe(busy)
      expect(c[b.id].total).toBe(pools.reduce((a, p) => a + s.pools[p].capacity, 0))
    } else {
      expect(c[b.id].busy).toBeUndefined()
      expect(c[b.id].total).toBeUndefined()
    }
    expect(c[b.id].open).toBe(b.id in s.gates ? s.gates[b.id] : undefined)
  }
  expect(seen).toBeGreaterThan(0)
  expect(Object.values(c).some((x) => x.busy)).toBe(true)
})

test('counters on the clinic at row 1199: Seize counts held units, Service counts its own holders', () => {
  const s = clinic.states[2] as unknown as State
  expect(s.seq).toBe(1199)
  const c = counters(s, clinic.meta.graph)
  // Fixed numbers read from the trace: entities 85 and 87 wait in take_xray; 86 holds the xray and a doctor
  // and sits in scan_read; 89 holds the other doctor in consult.
  expect(c.take_xray).toMatchObject({ contents: 2, busy: 1, total: 1 })
  expect(c.consult).toMatchObject({ contents: 2, busy: 1, total: 2 })
  expect(c.scan_read).toMatchObject({ contents: 1, busy: 1, total: 2 })
})

test('the whole-run speed plays any run in a minute', async () => {
  const { wholeRunSpeed, SPEEDS } = await import('./Controls')
  expect(wholeRunSpeed(10000)).toBeCloseTo(166.667, 2)
  expect(wholeRunSpeed(60)).toBe(1)
  expect(SPEEDS.at(-1)).toBe(1024)
})
