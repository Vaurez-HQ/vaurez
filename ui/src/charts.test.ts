import { expect, test } from 'vitest'
import { caption, charts, liveValues, stack, upTo, upToLive } from './charts'

test('upTo drops points after t and keeps columns aligned', () => {
  const s = { t: [0, 1, 2, 3], y: [[5, 6, 7, 8], [1, 2, 3, 4]] }
  expect(upTo(s, 2)).toEqual({ t: [0, 1, 2], y: [[5, 6, 7], [1, 2, 3]] })
  expect(upTo(s, 1.5).t).toEqual([0, 1])
  expect(upTo(s, -1)).toEqual({ t: [], y: [[], []] })
  expect(upTo(s, 99).t).toHaveLength(4)
})

test('upToLive appends the live value at t and does not duplicate a grid point', () => {
  const s = { t: [0, 10, 20], y: [[1, 2, 3]] }
  expect(upToLive(s, 14, [7])).toEqual({ t: [0, 10, 14], y: [[1, 2, 7]] })
  expect(upToLive(s, 10, [7])).toEqual({ t: [0, 10], y: [[1, 2]] })
  expect(upToLive(s, 14, null).t).toEqual([0, 10])
})

test('charts: one per pool, per block that holds anything, per exit, per variable', () => {
  const s = { t: [0, 1], contents: { src: [0, 0], q: [0, 2] }, busy: { doc: [0, 1] }, capacity: { doc: [2, 2] }, out: { done: [0, 5] }, vars: { on_hand: [9, 8] } }
  const cs = charts(s)
  expect(cs.map((c) => `${c.kind}:${c.name}`)).toEqual(['pool:doc', 'contents:q', 'out:done', 'var:on_hand'])
  expect(cs[0]).toMatchObject({ labels: ['busy', 'capacity'], series: { t: [0, 1], y: [[0, 1], [2, 2]] } })
  expect(charts({ t: [] })).toEqual([])
})

test('liveValues and caption read the replay state', () => {
  const st: any = { where: { 1: 'q', 2: 'q', 3: 's', 4: null, 5: ['batch', 9] }, pools: { doc: { busy: { 0: 1, 1: 2 }, capacity: 3, failed: [2] }, ok: { busy: {}, capacity: 1, failed: [] } }, out: { k: 3 }, vars: { v: 1.5 } }
  expect(liveValues({ kind: 'contents', name: 'q' }, st)).toEqual([2])
  expect(liveValues({ kind: 'contents', name: 'z' }, st)).toEqual([0])
  expect(liveValues({ kind: 'pool', name: 'doc' }, st)).toEqual([2, 3])
  expect(liveValues({ kind: 'out', name: 'k' }, st)).toEqual([3])
  expect(liveValues({ kind: 'out', name: 'x' }, st)).toEqual([0])
  expect(liveValues({ kind: 'var', name: 'v' }, st)).toEqual([1.5])
  expect(caption({ kind: 'pool', name: 'doc' }, st)).toBe('doc: 2 of 3 busy, 1 failed')
  expect(caption({ kind: 'pool', name: 'ok' }, st)).toBe('ok: 0 of 1 busy')
  expect(caption({ kind: 'contents', name: 'q' }, st)).toBe('q: 2 inside')
  expect(caption({ kind: 'out', name: 'k' }, null)).toBe('k')
})

test('a chart per population: its size over time, live from the agents in the state', () => {
  const cs = charts({ t: [0, 1], vars: { v: [0, 1] }, populations: { passengers: [0, 3] } })
  expect(cs.map((c) => `${c.kind}:${c.name}`)).toEqual(['population:passengers', 'var:v'])
  const st: any = { where: {}, pools: {}, out: {}, vars: {}, agents: { 1: 'passengers', 2: 'passengers', 3: 'crew' } }
  expect(liveValues({ kind: 'population', name: 'passengers' }, st)).toEqual([2])
  expect(caption({ kind: 'population', name: 'passengers' }, st)).toBe('passengers: 2 agents')
})

test('a stacked chart per population and statechart, in the states fills, live from the mirror', () => {
  const graph = {
    populations: [{ name: 'people', agent: 'Person' }],
    statecharts: { Person: { adoption: ['Potential', 'Adopter'], mood: ['Calm', 'Cross'] } },
    statechart_fills: { Person: [{ chart: 'adoption', fills: { Potential: '#8ab4f8', Adopter: '#f28b82' } }] },
  }
  const s = { t: [0, 1], states: { people: { adoption: { Potential: [5, 3], Adopter: [0, 2] }, mood: { Calm: [5, 5], Cross: [0, 0] } } } }
  const cs = charts(s, graph)
  expect(cs.map((c) => [c.kind, c.name, c.labels])).toEqual([
    ['states', 'people.adoption', ['Potential', 'Adopter']], ['states', 'people.mood', ['Calm', 'Cross']]])
  expect(cs[0].colors).toEqual(['#8ab4f8', '#f28b82'])
  expect(cs[1].colors).toHaveLength(2)
  expect(stack([[5, 3], [0, 2]])).toEqual([[5, 3], [5, 5]])
  const st = { charts: { people: { adoption: { Potential: 1, Adopter: 4 } } } } as any
  expect(liveValues(cs[0], st)).toEqual([1, 4])
  expect(caption(cs[0], st)).toBe('people adoption: Potential 1, Adopter 4')
})

test('a stage 2 trace\'s fills (one object per type) colour its stacked chart', () => {
  const graph = { populations: [{ name: 'people', agent: 'Person' }], statechart_fills: { Person: { chart: 'adoption', fills: { Adopter: '#f28b82' } } } }
  const cs = charts({ t: [0], states: { people: { adoption: { Potential: [1], Adopter: [0] } } } }, graph)
  expect(cs[0].colors![1]).toBe('#f28b82')
})
