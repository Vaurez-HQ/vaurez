import { expect, test } from 'vitest'
import { elementNodes, floorBox, originAt, summary } from './onecanvas'

test('elements with a place keep it; the rest go in rows above the flowchart, or from the top left', () => {
  const doc = { blocks: [{ id: 'a', type: 'Source', x: 100, y: 300 }], params: [{ name: 'k', default: 2, x: 5, y: 6 }, { name: 'm', default: 1 }],
    events: [{ name: 'e', trigger: 'rate', rate: { code: 'self.k' }, action: 'pass' }], agents: [{ name: 'A', vars: [{ name: 'v', initial: 0, traced: false }] }] }
  const main = elementNodes(doc, null)
  expect(main.map((n) => [n.key, n.x, n.y])).toEqual([['params.k', 5, 6], ['params.m', 100, 210], ['events.e', 270, 210]])
  expect(main[2].summary).toBe('rate self.k')
  expect(elementNodes(doc, 'A')).toEqual([{ key: 'agents.A.vars.v', list: 'vars', name: 'v', kind: 'Variable', summary: '= 0, not traced', x: 0, y: 0 }])
})

test('summaries say what an element holds', () => {
  expect(summary('functions', { args: 'a, b' })).toBe('(a, b)')
  expect(summary('populations', { agent: 'P', size: 3 })).toBe('P x 3')
  expect(summary('events', { trigger: 'cyclic', every: 1 })).toBe('every 1')
  expect(summary('events', {})).toBe('manual')
})

test('the floor sits at its origin, scaled; with none, right of the flowchart; a drag sets the origin back', () => {
  const space = { places: [{ id: 'p', kind: 'point', x: 10, y: 20 }] }
  const b = floorBox({ blocks: [{ id: 'a', x: 100, y: 50 }], space: { ...space, origin: [1000, 500], scale: 4 } })!
  expect(b).toMatchObject({ k: 4, x0: 0, y0: 0 }) // the extent always holds (0, 0)
  expect(originAt(b, { x: b.x, y: b.y })).toEqual([1000, 500])
  const auto = floorBox({ blocks: [{ id: 'a', x: 100, y: 50 }], space })!
  expect(originAt(auto, { x: auto.x, y: auto.y })).toEqual([360, 50])
  expect(floorBox({ blocks: [] })).toBeNull()
})
