import { expect, test } from 'vitest'
import fx from '../__fixtures__/floor.json'
import { applyRow, newState, type Row, type State } from '../replay'
import { scene, stateFill, stateLegend, stepOf } from './scene'

const space = {
  places: [
    { id: 'door', kind: 'point', x: 0, y: 0 },
    { id: 'line', kind: 'line', points: [[10, 0], [4, 0]], spacing: 1 },
    { id: 'ward', kind: 'area', x: 20, y: 0, w: 6, h: 6, spots: [[21, 1], [23, 1]] },
    { id: 'staff', kind: 'area', x: 0, y: 10, w: 6, h: 4, spots: [[1, 11], [3, 11], [5, 11]] },
  ],
  paths: [{ id: 'p1', from: 'door', to: 'ward' }, { id: 'p2', from: 'door', to: 'line' }],
}
const meta = {
  graph: {
    blocks: [{ id: 'src', place: 'door' }, { id: 'walk' }, { id: 'q', place: 'line' }, { id: 'room', place: 'ward' }, { id: 'plain' }],
    connections: [], space,
    pools: [{ id: 'nurses', size: 3, place: 'staff' }, { id: 'beds', size: 2, place: 'ward' }, { id: 'ghosts', size: 2 }],
  },
}
type Short = [number, string, number | null, string | null, any?, string?, number?]
function play(rows: Short[]): State {
  const s = newState(meta)
  rows.forEach(([t, kind, e, b, data, res, unit], i) => applyRow(s, [i, t, kind, e, b, null, res ?? null, unit ?? null, data ?? null] as Row))
  return s
}
const made = (e: number): Short => [0, 'create', e, 'src', { type: 'Job', attrs: { n: e } }]
const toLine = (e: number, t: number): Short[] => [[t, 'exit', e, 'src'], [t, 'enter', e, 'q']]
const fig = (s: State, t: number, e: number) => scene(meta, s, t).figures.find((f) => f.eid === e)!

test('a line stands in the order they came, a spacing apart, bunched at the tail past its end', () => {
  const rows: Short[] = []
  for (let e = 0; e < 9; e++) rows.push(made(e))
  for (let e = 8; e >= 0; e--) rows.push(...toLine(e, 9 - e)) // 8 came first
  const sc = scene(meta, play(rows), 20)
  const x = (e: number) => sc.figures.find((f) => f.eid === e)!.x
  expect([x(8), x(7), x(6)]).toEqual([10, 9, 8])
  expect([x(1), x(0)]).toEqual([4, 4]) // the line is 6 long: the 8th and 9th bunch at its tail
  expect(sc.figures.length).toBe(9)
  expect(sc.counts.line).toBe(9)
  expect(sc.figures[0].heading).toBeCloseTo(0) // facing the head
})

test('spots first, then the grid; none is lost', () => {
  const rows: Short[] = []
  for (let e = 0; e < 5; e++) rows.push(made(e), [1, 'exit', e, 'src'], [1, 'enter', e, 'room'])
  const sc = scene(meta, play(rows), 2)
  const at = sc.figures.map((f) => [f.x, f.y])
  expect(at.slice(0, 2)).toEqual([[21, 1], [23, 1]])
  expect(new Set(at.map(String)).size).toBe(5)
  expect(sc.counts.ward).toBe(5)
})

const walk = { from: 'door', to: 'ward', paths: ['p1'], length: 23, time: 10 }
const walking: Short[] = [made(0), [1, 'exit', 0, 'src'], [1, 'enter', 0, 'walk'], [1, 'move', 0, 'walk', walk]]

test('a walker is on its route, facing the way it goes, and on its spot when it arrives', () => {
  const s = play(walking)
  const a = fig(s, 1, 0), mid = fig(s, 6, 0), end = fig(s, 11, 0)
  expect([a.x, a.y, a.walking]).toEqual([0, 0, true])
  expect(mid.walking).toBe(true)
  expect(mid.x).toBeGreaterThan(5)
  expect(mid.x).toBeLessThan(18)
  expect(Math.abs(mid.heading)).toBeLessThan(0.2)
  expect([end.x, end.y, end.walking]).toEqual([21, 1, false])
  // scrubbing backward into the walk gives the same point as playing forward to it
  expect(fig(play(walking), 6, 0)).toEqual(mid)
})

test('a walk cut short stays at the point it had reached', () => {
  const s = play([...walking, [6, 'exit', 0, 'walk'], [6, 'enter', 0, 'plain']])
  const f = fig(s, 50, 0)
  expect(f.x).toBeCloseTo(11.5) // half of the 23 to the ward's anchor at (23, 3), by time
  expect(f.walking).toBe(false)
  expect(s.floor!.used.ward).toEqual({})
})

test('units: idle on the spots, busy beside the holder, failed greyed at home, off shift not drawn, no place not drawn', () => {
  const s = play([made(0), [1, 'seize', 0, 'src', null, 'nurses', 1], [1, 'fail', null, null, null, 'nurses', 2], [1, 'seize', 0, 'src', null, 'beds', 0],
    [1, 'capacity', null, null, { capacity: 1 }, 'beds']])
  const u = scene(meta, s, 2).units
  const nurse = (i: number) => u.find((x) => x.pool === 'nurses' && x.index === i)!
  expect([nurse(0).x, nurse(0).y, nurse(0).busy]).toEqual([1, 11, false])
  expect([nurse(1).y, nurse(1).busy]).toEqual([0, true])
  expect(nurse(1).x).toBeGreaterThan(0)
  expect([nurse(2).x, nurse(2).y, nurse(2).failed]).toEqual([5, 11, true])
  const beds = u.filter((x) => x.pool === 'beds')
  expect(beds.map((b) => b.index)).toEqual([0]) // bed 1 is past the capacity of 1
  expect(beds[0].x).toBeGreaterThan(nurse(1).x) // side by side beside the holder, not on top of each other
  expect(u.some((x) => x.pool === 'ghosts')).toBe(false)
})

test('the hospital floor: every entity that is somewhere is drawn once, at every checkpoint', () => {
  const s = newState(fx.meta)
  let seen = 0
  ;(fx.rows as Row[]).forEach((r, i) => {
    applyRow(s, r)
    if (i % 50) return
    const sc = scene(fx.meta, s, s.t)
    const want = new Set([...Object.keys(s.floor!.at), ...Object.keys(s.floor!.walk).filter((k) => s.floor!.walk[k][6] !== null)])
    expect(sc.figures.map((f) => String(f.eid)).sort()).toEqual([...want].sort())
    for (const f of sc.figures) expect(Number.isFinite(f.x) && Number.isFinite(f.y) && Number.isFinite(f.heading)).toBe(true)
    seen = Math.max(seen, sc.figures.filter((f) => f.walking).length)
  })
  expect(seen).toBeGreaterThan(0)
  expect(stepOf(fx.meta.graph.space as any)).toBe(0.8)
  expect(scene({ graph: { blocks: [], connections: [] } }, newState({ graph: { blocks: [] } }), 0).figures).toEqual([])
})

// Agents (agent layer, stage 2): no block; a place's slot, a point, or a walk with no block.
const agentMeta = { graph: { ...meta.graph, populations: [{ name: 'bots', agent: 'Bot' }] } }
function playAgents(rows: Short[]): State {
  const s = newState(agentMeta)
  rows.forEach(([t, kind, e, b, data], i) => applyRow(s, [i, t, kind, e, b, null, null, null, data ?? null] as Row))
  return s
}
const bot = (e: number, at: any): Short => [0, 'create', e, null, { type: 'Bot', attrs: {}, population: 'bots', at }]
const afig = (s: State, t: number, e: number) => scene(agentMeta, s, t).figures.find((f) => f.eid === e)

test('an agent stands at a point, or on a slot of its place, and carries its type', () => {
  const s = playAgents([bot(0, { x: 7, y: 8 }), bot(1, 'door')])
  expect(afig(s, 0, 0)).toMatchObject({ x: 7, y: 8, walking: false, type: 'Bot' })
  expect(afig(s, 0, 1)).toMatchObject({ x: 0, y: 0, walking: false })
})

test('an agent walks to a point and then stands there; to a place and stands on its slot', () => {
  const s = playAgents([bot(0, { x: 0, y: 0 }), [0, 'move', 0, null, { from: { x: 0, y: 0 }, to: { x: 10, y: 0 }, paths: [], length: 10, time: 5 }],
    bot(1, { x: 20, y: 3 }), [0, 'move', 1, null, { from: { x: 20, y: 3 }, to: 'door', paths: [], length: 20.2, time: 2 }]])
  expect(afig(s, 2.5, 0)).toMatchObject({ x: 5, y: 0, walking: true })
  expect(afig(s, 9, 0)).toMatchObject({ x: 10, y: 0, walking: false })
  expect(afig(s, 9, 1)).toMatchObject({ x: 0, y: 0, walking: false })
})

test('a removed agent is drawn no more', () => {
  const s = playAgents([bot(0, { x: 1, y: 1 }), [1, 'destroy', 0, null]])
  expect(afig(s, 2, 0)).toBeUndefined()
})

test('stateFill: a figure of a type with state fills takes its first chart\'s state fill, else none', () => {
  const graph = { statechart_fills: { Person: [{ chart: 'adoption', fills: { Potential: '#8ab4f8', Adopter: '#f28b82' } }, { chart: 'mood', fills: { Calm: '#000000' } }] } }
  expect(stateFill(graph, 'Person', { adoption: 'Adopter', mood: 'Calm' })).toBe('#f28b82')
  expect(stateFill(graph, 'Person', { adoption: 'Gone' })).toBeNull()
  expect(stateFill(graph, 'Other', { adoption: 'Adopter' })).toBeNull()
  expect(stateFill({}, 'Person', { adoption: 'Adopter' })).toBeNull()
})

test('stateLegend keys each state by its agent type, so a shared state name is two entries', () => {
  const graph = { statechart_fills: { A: [{ chart: 'c', fills: { On: '#111111' } }], B: [{ chart: 'c', fills: { On: '#222222' } }] } }
  const got = stateLegend(graph)
  expect(got.map((g) => g.key)).toEqual(['state:A:On', 'state:B:On'])
  expect(got.map((g) => g.label)).toEqual(['A On', 'B On'])
  expect(stateLegend({ statechart_fills: { A: [{ chart: 'c', fills: { On: '#111111' } }] } })[0].label).toBe('On')
})

test('a stage 2 trace\'s fills (one object per type) are read as a list of one', () => {
  const graph = { statechart_fills: { Person: { chart: 'adoption', fills: { Adopter: '#f28b82' } } } }
  expect(stateFill(graph, 'Person', { adoption: 'Adopter' })).toBe('#f28b82')
  expect(stateLegend(graph)).toEqual([{ key: 'state:Person:Adopter', label: 'Adopter', color: '#f28b82' }])
})
