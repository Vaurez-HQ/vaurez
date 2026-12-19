import { expect, test } from 'vitest'
import { addAgentType, addElement, duplicateElement, elementKey, list, moveElements, parseKey, removeAgentType, removeElement, renameAgentType, renameElement, setAgentType, setElement, setTrigger } from './elements'

const doc = { vz_model: 1, blocks: [{ id: 'parameter', type: 'Sink' }] }

test('adding an element to Main gives it a fresh name, its start fields, and a place', () => {
  const a = addElement(doc, null, 'params', 10.4, 20.6)
  expect(a.name).toBe('parameter_2') // `parameter` is a block's id: names are shared with blocks and pools
  expect(a.doc.params).toEqual([{ name: 'parameter_2', default: 0, x: 10, y: 21 }])
  const e = addElement(a.doc, null, 'events', 0, 0)
  expect(e.doc.events[0]).toMatchObject({ name: 'event', trigger: 'cyclic', every: 1, action: 'pass' })
  expect(doc).toEqual({ vz_model: 1, blocks: [{ id: 'parameter', type: 'Sink' }] }) // pure
})

test('a population starts on the first agent type, and agent types hold their own elements', () => {
  const t = addAgentType(doc)
  expect(t.name).toBe('MyAgent')
  const p = addElement(t.doc, null, 'populations', 0, 0)
  expect(p.doc.populations[0]).toMatchObject({ name: 'population', agent: 'MyAgent', size: 0 })
  const f = addElement(p.doc, 'MyAgent', 'functions', 5, 5)
  expect(list(f.doc, 'MyAgent', 'functions')).toEqual([{ name: 'function', args: '', body: 'pass', x: 5, y: 5 }])
  expect(list(f.doc, null, 'functions')).toEqual([])
})

test('set, rename, duplicate, move, and remove', () => {
  let d = addElement(doc, null, 'vars', 0, 0).doc
  d = setElement(d, null, 'vars', 'variable', 'initial', 5)
  d = setElement(d, null, 'vars', 'variable', 'traced', false)
  d = setElement(d, null, 'vars', 'variable', 'traced', undefined)
  expect(d.vars).toEqual([{ name: 'variable', initial: 5, x: 0, y: 0 }])
  d = renameElement(d, null, 'vars', 'variable', 'count')
  d = duplicateElement(d, null, 'vars', 'count').doc
  expect(d.vars.map((v: any) => v.name)).toEqual(['count', 'count_2'])
  d = moveElements(d, null, { 'vars.count_2': { x: 40, y: 50 } })
  expect(d.vars[1]).toMatchObject({ x: 40, y: 50 })
  d = removeElement(d, null, 'vars', 'count')
  expect(d.vars.map((v: any) => v.name)).toEqual(['count_2'])
})

test('changing a trigger keeps only its times and gives the one it needs', () => {
  let d = addElement(doc, null, 'events', 0, 0).doc
  d = setElement(d, null, 'events', 'event', 'first', 2)
  d = setTrigger(d, null, 'event', 'rate')
  expect(d.events[0]).toEqual({ name: 'event', trigger: 'rate', rate: 1, action: 'pass', x: 0, y: 0 })
  d = setTrigger(d, null, 'event', 'manual')
  expect(d.events[0]).toEqual({ name: 'event', trigger: 'manual', action: 'pass', x: 0, y: 0 })
})

test('renaming an agent type follows its populations; removing one leaves them to the check', () => {
  let d = addAgentType(doc).doc
  d = addElement(d, null, 'populations', 0, 0).doc
  d = setAgentType(d, 'MyAgent', 'on_arrival', 'self.main.done += 1')
  d = renameAgentType(d, 'MyAgent', 'Passenger')
  expect(d.agents[0]).toEqual({ name: 'Passenger', on_arrival: 'self.main.done += 1' })
  expect(d.populations[0].agent).toBe('Passenger')
  d = removeAgentType(d, 'Passenger')
  expect(d.agents).toEqual([])
  expect(d.populations[0].agent).toBe('Passenger')
})

test('a selection key names an element, an agent type, or neither', () => {
  expect(elementKey(null, 'params', 'rate')).toBe('params.rate')
  expect(elementKey('Passenger', 'vars', 'leg')).toBe('agents.Passenger.vars.leg')
  expect(parseKey('params.rate')).toEqual({ owner: null, list: 'params', name: 'rate' })
  expect(parseKey('agents.Passenger.vars.leg.initial')).toEqual({ owner: 'Passenger', list: 'vars', name: 'leg' })
  expect(parseKey('agents.Passenger')).toEqual({ agent: 'Passenger' })
  expect(parseKey('agents.Passenger.on_arrival')).toEqual({ agent: 'Passenger' })
  expect(parseKey('server')).toBeNull()
})

test('a name is taken in its scope: Main shares names with blocks and pools; an agent type keeps its own; types share theirs with entity types', async () => {
  const { nameTaken, typeTaken } = await import('./elements')
  const d = { blocks: [{ id: 'server' }], pools: [{ id: 'staff' }], vars: [{ name: 'x' }, { name: 'y' }], entities: [{ name: 'Job' }],
    agents: [{ name: 'A', params: [{ name: 'speed' }] }, { name: 'B' }] }
  expect(nameTaken(d, null, 'y')).toBe(true)
  expect(nameTaken(d, null, 'server')).toBe(true)
  expect(nameTaken(d, null, 'staff')).toBe(true)
  expect(nameTaken(d, null, 'z')).toBe(false)
  expect(nameTaken(d, 'A', 'speed')).toBe(true)
  expect(nameTaken(d, 'A', 'x')).toBe(false) // Main's names are not the agent type's
  expect(typeTaken(d, 'B')).toBe(true)
  expect(typeTaken(d, 'Job')).toBe(true)
  expect(typeTaken(d, 'C')).toBe(false)
})

test('data elements are elements of Main and of agent types, named and started by their kind', () => {
  let d = addElement(doc, null, 'data', 0, 0, 'histogram').doc
  d = addElement(d, null, 'data', 10, 0, 'output').doc
  d = addElement(d, null, 'data', 20, 0, 'dataset').doc
  expect(d.data).toEqual([{ name: 'histogram_data', kind: 'histogram', bins: 10, x: 0, y: 0 },
    { name: 'output', kind: 'output', value: { code: '0' }, x: 10, y: 0 }, { name: 'dataset', kind: 'dataset', x: 20, y: 0 }])
  const t = addAgentType(d)
  const s = addElement(t.doc, 'MyAgent', 'data', 0, 0, 'statistics')
  expect(s.name).toBe('statistics')
  expect(list(s.doc, 'MyAgent', 'data')).toEqual([{ name: 'statistics', kind: 'statistics', x: 0, y: 0 }])
  expect(parseKey('data.output.value')).toEqual({ owner: null, list: 'data', name: 'output' })
  expect(parseKey('agents.MyAgent.data.statistics')).toEqual({ owner: 'MyAgent', list: 'data', name: 'statistics' })
  expect(elementKey('MyAgent', 'data', 'statistics')).toBe('agents.MyAgent.data.statistics')
  // names are shared with Main's other elements
  const v = addElement(addElement(doc, null, 'vars', 0, 0).doc, null, 'data', 0, 0, 'output')
  expect(v.name).toBe('output')
  expect(addElement(v.doc, null, 'data', 0, 0, 'output').name).toBe('output_2')
})
