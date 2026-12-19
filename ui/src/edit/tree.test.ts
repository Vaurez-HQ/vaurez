import { expect, test } from 'vitest'
import { tree } from './Tree'

test('Main first with its non-empty groups, then each agent type with its own', () => {
  const doc = {
    blocks: [{ id: 'src', type: 'Source' }], pools: [],
    params: [{ name: 'rate', default: 1 }], events: [{ name: 'tick', trigger: 'manual', action: 'pass' }],
    populations: [{ name: 'people', agent: 'Person' }],
    space: { places: [{ id: 'a', kind: 'point', x: 0, y: 0 }] },
    agents: [{ name: 'Person', vars: [{ name: 'legs', initial: 0 }] }, { name: 'Empty' }],
  }
  const t = tree(doc)
  expect(t.map((b) => [b.title, b.groups.map((g) => g.title)])).toEqual([
    ['Main', ['Blocks', 'Populations', 'Parameters', 'Events', 'Space']],
    ['Person', ['Variables']],
    ['Empty', []],
  ])
  expect(t[0].groups[2].rows).toEqual([{ key: 'params.rate', label: 'rate', type: 'Parameter' }])
  expect(t[1].groups[0].rows[0].key).toBe('agents.Person.vars.legs')
  expect(t[1].key).toBe('agents.Person')
})
