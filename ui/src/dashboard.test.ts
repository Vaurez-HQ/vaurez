import { expect, test } from 'vitest'
import fx from './__fixtures__/dashboard.json'
import data from './__fixtures__/data.json'
import { applyRow, newState, type Row } from './replay'
import { chartData, liveValue } from './dashboard'

test.each(fx.cases.map((c: any) => [c.at, c]))('chartData matches Python chart_data at t=%s', (_at, c: any) => {
  expect(chartData(fx.graph, fx.series as any, c.at)).toEqual(c.charts)
})

test('liveValue reads a data element from the state: last value or mean', () => {
  const s = newState(data.meta)
  for (const r of data.rows as Row[]) applyRow(s, r)
  const g = data.meta.graph
  expect(liveValue(['data', 'd'], g, s)).toBe(s.data!.d.v)
  expect(liveValue(['data', 'h'], g, s)).toBe(s.data!.h.sum / s.data!.h.n)
  expect(liveValue(['data', 's'], g, s)).toBe(s.data!.s.v) // continuous: the level now
  expect(liveValue(['population', 'bots', 'size'], g, s)).toBe(Object.keys(s.agents!).length)
})
