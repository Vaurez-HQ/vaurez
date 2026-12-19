import { expect, test } from 'vitest'
import { EXPERIMENTS_ROW, expKey, expName, tree } from './Tree'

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

test('a block named space or main keeps its own row key, apart from the floor row and Main', () => {
  const t = tree({ blocks: [{ id: 'space', type: 'Delay' }, { id: 'main', type: 'Sink' }], space: { places: [] } })
  const keys = t[0].groups.flatMap((g) => g.rows.map((r) => r.key))
  expect(keys).toEqual(['space', 'main', '#space'])
  expect(t[0].key).toBe('#main')
})

test('each owner lists its statecharts, each with its states and transitions under it', () => {
  const doc = {
    statecharts: [{ name: 'phase', initial: 'Day', states: [{ name: 'Day' }], transitions: [] }],
    agents: [{ name: 'Person', statecharts: [{ name: 'adoption', initial: 'P', states: [{ name: 'P' }, { name: 'Y', kind: 'branch' }, { name: 'F', kind: 'final' }],
      transitions: [{ name: 'ad', from: 'P', to: 'Y', trigger: 'rate', rate: 1 }, { from: 'Y', to: 'F', default: true }] }] }],
  }
  const t = tree(doc)
  expect(t[0].groups.map((g) => g.title)).toEqual(['Statecharts'])
  const rows = t[1].groups.find((g) => g.title === 'Statecharts')!.rows
  expect(rows.map((r) => [r.key, r.label, r.type, r.depth ?? 2])).toEqual([
    ['agents.Person.statecharts.adoption', 'adoption', 'Statechart', 2],
    ['agents.Person.statecharts.adoption.states.P', 'P', 'State', 3],
    ['agents.Person.statecharts.adoption.states.Y', 'Y', 'Branch', 3],
    ['agents.Person.statecharts.adoption.states.F', 'F', 'Final state', 3],
    ['agents.Person.statecharts.adoption.transitions.ad', 'ad', 'Transition', 3],
    ['agents.Person.statecharts.adoption.transitions[1]', 'Y to F', 'Transition', 3],
  ])
})

test('Main ends with its experiments: always there when they are known, one row per experiment with its mode', () => {
  const t = tree({ blocks: [] }, [{ name: 'scenarios', mode: 'variation', result: true }, { name: 'odd', mode: null, result: false }])
  const g = t[0].groups.at(-1)!
  expect(g.title).toBe('Experiments')
  expect(g.menu).toBe(EXPERIMENTS_ROW)
  expect(g.rows).toEqual([
    { key: expKey('scenarios'), label: 'scenarios', type: 'Parameter Variation' },
    { key: expKey('odd'), label: 'odd', type: 'Experiment' },
  ])
  expect(tree({ blocks: [] }, [])[0].groups.map((x) => x.title)).toEqual(['Experiments']) // empty, so New has a place
  expect(tree({ blocks: [] })[0].groups).toEqual([]) // not known yet: no group
  expect(expName(expKey('a b'))).toBe('a b')
  expect(expName('blocks')).toBeNull()
})

test('data elements are listed under their owner, each by its kind', () => {
  const d = { vz_model: 1, data: [{ name: 'h', kind: 'histogram' }, { name: 'o', kind: 'output', value: 1 }],
    agents: [{ name: 'P', data: [{ name: 's', kind: 'statistics' }] }] }
  const [main, p] = tree(d)
  expect(main.groups.find((g) => g.title === 'Data')!.rows).toEqual([
    { key: 'data.h', label: 'h', type: 'Histogram Data' }, { key: 'data.o', label: 'o', type: 'Output' }])
  expect(p.groups.find((g) => g.title === 'Data')!.rows).toEqual([{ key: 'agents.P.data.s', label: 's', type: 'Statistics' }])
})
