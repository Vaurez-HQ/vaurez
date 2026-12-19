import { expect, test } from 'vitest'
import { chips, filter } from './Palette'

const about = {
  Source: { group: 'Flow', text: 'Makes entities, one per interarrival time.' },
  Sink: { group: 'Flow', text: 'Takes entities out of the model and counts them.' },
  Seize: { group: 'Resources', text: 'Takes units from a resource pool.' },
  Hold: { group: 'Control', text: 'A gate: entities pass while it is open.' },
  ResourcePool: { group: 'Resources', text: 'A pool of units that entities seize and release.' },
}
const all = chips(['Source', 'Sink', 'Seize', 'Hold', 'ResourcePool'], about)

test('chips: the pool chip is called Pool and keeps the ResourcePool words', () => {
  expect(all.map((c) => c.type)).toEqual(['Source', 'Sink', 'Seize', 'Hold', 'Pool'])
  expect(all.at(-1)).toEqual({ type: 'Pool', group: 'Resources', text: about.ResourcePool.text })
})

test('filter: no query gives every chip, grouped in first-seen order', () => {
  expect(filter(all, '  ').map(([g, cs]) => [g, cs.map((c) => c.type)])).toEqual([
    ['Flow', ['Source', 'Sink']],
    ['Resources', ['Seize', 'Pool']],
    ['Control', ['Hold']],
  ])
})

test('filter: matches name or text, any case; empty groups drop out', () => {
  expect(filter(all, 'SINK').map(([g, cs]) => [g, cs.map((c) => c.type)])).toEqual([['Flow', ['Sink']]])
  expect(filter(all, 'gate').map(([g, cs]) => [g, cs.map((c) => c.type)])).toEqual([['Control', ['Hold']]])
  expect(filter(all, 'units').map(([, cs]) => cs.map((c) => c.type)).flat()).toEqual(['Seize', 'Pool'])
  expect(filter(all, 'nothing like this')).toEqual([])
})

test('chips: a type the about table lacks still shows, under Other', () => {
  expect(chips(['Mystery'], {})).toEqual([{ type: 'Mystery', group: 'Other', text: '' }])
})

test('a Statechart section, its chips on Main\'s canvas and an agent type\'s', async () => {
  const { STATECHART_CHIPS, ON_AGENT } = await import('./Palette')
  expect(STATECHART_CHIPS.map((c) => c.type)).toEqual(['Statechart', 'State', 'Transition', 'Branch', 'Final state'])
  expect(STATECHART_CHIPS.every((c) => c.group === 'Statechart' && ON_AGENT.has(c.type))).toBe(true)
})
