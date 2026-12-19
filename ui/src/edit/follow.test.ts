import { expect, test } from 'vitest'
import { remove, rename } from './doc'
import { removeElement, renameElement } from './elements'
import { renameChart, renameState } from './statecharts'

const doc = {
  vz_model: 1,
  vars: [{ name: 'n', initial: 0 }],
  pools: [{ id: 'staff', capacity: 2 }],
  blocks: [{ id: 'q', type: 'Queue' }, { id: 'out', type: 'Sink' }],
  connections: [{ from: 'q', out: 'out', to: 'out', in: 'in' }],
  data: [{ name: 'h', kind: 'histogram' }],
  agents: [{ name: 'P', data: [{ name: 's', kind: 'statistics' }], statecharts: [{ name: 'mood', initial: 'A', states: [{ name: 'A' }, { name: 'B' }] }] }],
  populations: [{ name: 'ps', agent: 'P' }],
  charts: [{ name: 'c', kind: 'bar', series: [
    { source: ['var', 'n'] }, { source: ['pool', 'staff', 'utilization'] }, { source: ['block', 'q', 'contents'] },
    { source: ['population', 'ps', 'size'] }, { source: ['population', 'ps', 'mood.B'] }, { source: ['data', 'h'] }, { source: ['data', 's'] }] }],
  space: { places: [], shapes: [{ kind: 'chart', x: 0, y: 0, w: 4, h: 2, of: { out: 'out' } },
    { kind: 'group', shapes: [{ kind: 'chart', x: 0, y: 0, w: 4, h: 2, of: { var: 'n' } }] }] },
}
const sources = (d: any) => d.charts[0].series.map((s: any) => s.source.join(' '))

test('renaming a var, pool, block, population, data element, state, or statechart follows into chart sources', () => {
  expect(sources(renameElement(doc, null, 'vars', 'n', 'count'))[0]).toBe('var count')
  expect(sources(rename(doc, 'staff', 'nurses'))[1]).toBe('pool nurses utilization')
  expect(sources(rename(doc, 'q', 'line'))[2]).toBe('block line contents')
  const p = renameElement(doc, null, 'populations', 'ps', 'people')
  expect(sources(p).slice(3, 5)).toEqual(['population people size', 'population people mood.B'])
  expect(sources(renameElement(doc, null, 'data', 'h', 'hist'))[5]).toBe('data hist')
  expect(sources(renameElement(doc, 'P', 'data', 's', 'spend'))[6]).toBe('data spend') // an agent type's data element
  expect(sources(renameState(doc, 'P', 'mood', 'B', 'Busy'))[4]).toBe('population ps mood.Busy')
  expect(sources(renameChart(doc, 'P', 'mood', 'temper'))[4]).toBe('population ps temper.B')
  expect(sources(renameState(doc, 'P', 'mood', 'A', 'Idle'))).toEqual(sources(doc)) // a state no source names
})

test('the floor\'s Chart tool follows too, inside groups', () => {
  expect(rename(doc, 'out', 'exit').space.shapes[0].of).toEqual({ out: 'exit' })
  expect(renameElement(doc, null, 'vars', 'n', 'count').space.shapes[1].shapes[0].of).toEqual({ var: 'count' })
})

test('a rename that no source names leaves charts and the floor as they were; a removal leaves the series', () => {
  const d = renameElement(doc, null, 'vars', 'n', 'n2')
  expect(renameElement(d, null, 'vars', 'n2', 'n').charts).toEqual(doc.charts)
  const plain = { vz_model: 1, vars: [{ name: 'n', initial: 0 }], charts: [{ name: 'c', kind: 'bar', series: [{ source: ['var', 'm'] }] }] }
  expect(renameElement(plain, null, 'vars', 'n', 'k').charts).toBe(plain.charts) // untouched: the same object
  expect(removeElement(doc, null, 'vars', 'n').charts).toEqual(doc.charts)
  expect(remove(doc, ['q']).charts).toEqual(doc.charts)
})
