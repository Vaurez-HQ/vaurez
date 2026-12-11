import { expect, test } from 'vitest'
import fx from '../__fixtures__/floor.json'
import { applyRow, newState, type Row, type State } from '../replay'
import { compile, fingerprint } from './expr'
import { runView } from './run'
import { scene } from './scene'

function at(n: number): State {
  const s = newState(fx.meta)
  for (const r of (fx.rows as Row[]).slice(0, n)) applyRow(s, r)
  return s
}

test('s, e, and u hold what the run holds at that moment', () => {
  const state = at(1200)
  const sc = scene(fx.meta, state, state.t)
  const { s, entity, unit } = runView(fx.meta, state, state.t, sc)
  expect(s.t).toBe(state.t)
  const inTreat = Object.keys(state.where).filter((k) => state.where[k] === 'treat')
  expect(inTreat.length).toBeGreaterThan(0)
  expect(s.block('treat').contents).toBe(inTreat.length)
  expect(s.block('treat').entities.map((e) => e.id).sort()).toEqual(inTreat.map(Number).sort())
  expect(s.block('get_bed').blocked).toBe(Object.values(state.blocked).filter((b) => b === 'get_bed').length)
  expect(s.block('treat').open).toBeUndefined()
  expect(s.pool('doctors')).toMatchObject({ busy: Object.keys(state.pools.doctors.busy).length, capacity: state.pools.doctors.capacity, failed: 0 })
  expect(s.pool('doctors').units.length).toBe(5)
  expect(s.out('discharged')).toBe(state.out.discharged)
  expect(s.out('nobody')).toBe(0)
  expect(() => s.block('nope')).toThrow('no block "nope"')
  expect(() => s.pool('nope')).toThrow('no pool "nope"')
  expect(() => s.var('nope')).toThrow('no variable "nope"')

  const k = inTreat[0]
  const e = entity(k)
  const f = sc.figures.find((x) => x.eid === Number(k))!
  expect(e).toMatchObject({ id: Number(k), type: 'Patient', block: 'treat', x: f.x, y: f.y, walking: false, blocked: false })
  expect(e.acuity).toBe(state.floor!.ent[k][1].acuity)
  expect(e.since).toBeGreaterThanOrEqual(e.created)
  expect(e.since).toBeLessThanOrEqual(state.t)
  expect(e.holding).toContain('beds')
  expect(Object.isFrozen(e) && Object.isFrozen(s)).toBe(true)

  const [bed, holder] = Object.entries(state.pools.beds.busy)[0]
  expect(unit('beds', Number(bed))).toMatchObject({ index: Number(bed), pool: 'beds', busy: true, holder, failed: false })
  const free = [0, 1, 2, 3, 4, 5, 6, 7].find((i) => !(String(i) in state.pools.beds.busy))!
  expect(unit('beds', free)).toMatchObject({ busy: false, holder: null })
})

test('an expression is compiled once, sees its names, and cannot name the page', () => {
  const f = compile('e.acuity < 3 ? "crimson" : "teal" // by severity', ['e', 's'])
  expect(f({ acuity: 2 })).toBe('crimson')
  expect(f({ acuity: 4 })).toBe('teal')
  expect(compile('e.acuity < 3 ? "crimson" : "teal" // by severity', ['e', 's'])).toBe(f)
  expect(compile('Math.round(s.t / 10) * i', ['s', 'i'])({ t: 42 }, 3)).toBe(12)
  for (const name of ['window', 'document', 'fetch', 'localStorage', 'globalThis']) expect(compile(`typeof ${name}`, ['s'])({})).toBe('undefined')
  expect(compile('s', ['s'])('kept')).toBe('kept')
})

test('a text that does not parse, or throws, throws when used and never at compile', () => {
  const bad = compile('1 +', ['s'])
  expect(() => bad({})).toThrow(SyntaxError)
  expect(() => compile('s.block("x").contents', ['s'])({ block() { throw new Error('no block "x"') } })).toThrow('no block "x"')
  expect(() => compile('x = 1', ['s'])({})).toThrow() // strict: no stray globals
})

test('a statement runs for what it does', () => {
  const calls: number[] = []
  compile('view.seek(e.since); view.pause()', ['view', 'e', 's'], true)({ seek: (t: number) => calls.push(t), pause: () => calls.push(-1) }, { since: 7 }, {})
  expect(calls).toEqual([7, -1])
})

test('a drawing has its own fingerprint: the same drawing the same, any change another', async () => {
  const a = [[{ kind: 'rect', fill: { js: 's.t > 5 ? "red" : "green"' } }], {}, []]
  const b = [[{ kind: 'rect', fill: { js: 'fetch("/api/files")' } }], {}, []]
  expect(await fingerprint(a)).toBe(await fingerprint(JSON.parse(JSON.stringify(a))))
  expect(await fingerprint(a)).not.toBe(await fingerprint(b))
  expect(await fingerprint(a)).toMatch(/^[0-9a-f]{64}$/)
  expect(await fingerprint(undefined)).toBe(await fingerprint(null))
})
