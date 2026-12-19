import { expect, test } from 'vitest'
import fx from './__fixtures__/dashboard.json'
import data from './__fixtures__/data.json'
import { applyRow, newState, type Row } from './replay'
import { chartData, liveValue } from './dashboard.ts'

test.each(fx.cases.map((c: any) => [c.at, c]))('chartData matches Python chart_data at t=%s', (_at, c: any) => {
  expect(chartData(fx.graph, fx.series as any, c.at)).toEqual(c.charts)
})

test.each(fx.capped_cases.map((c: any) => [c.at, c]))('over the cap (binned and sampled) chartData matches Python at t=%s', (_at, c: any) => {
  expect(chartData(fx.graph, fx.capped as any, c.at)).toEqual(c.charts)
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

import { boxes, live } from './dashboard.ts'

test('boxes: a chart stands where it was put; one with no place goes below, two to a row', () => {
  const s = [{ source: ['var', 'n'] }]
  expect(boxes([{ name: 'a', kind: 'bar', series: s, x: 10, y: 20, w: 300, h: 100 },
    { name: 'b', kind: 'pie', series: s }, { name: 'c', kind: 'pie', series: s }, { name: 'd', kind: 'pie', series: s, w: 200 }]))
    .toEqual([{ x: 10, y: 20, w: 300, h: 100 }, { x: 0, y: 140, w: 480, h: 260 }, { x: 500, y: 140, w: 480, h: 260 },
      { x: 0, y: 420, w: 200, h: 260 }])
})

test('live: a time chart reaches the playhead with the state; a bar takes the state values', () => {
  const s = newState(data.meta)
  for (const r of data.rows as Row[]) applyRow(s, r)
  const c = { name: 'c', kind: 'time_plot', series: [{ source: ['population', 'bots', 'size'] }, { source: ['data', 'd'] }] }
  const got = live({ name: 'c', kind: 'time_plot', t: [0, 1], y: [[2, 3], [null, 4]] }, c, data.meta.graph, s, 1.5)
  expect(got.t).toEqual([0, 1, 1.5])
  expect(got.y).toEqual([[2, 3, Object.keys(s.agents!).length], [null, 4, 4]])
  expect(live({ name: 'c', kind: 'time_plot', t: [0, 1.5], y: [[2, 3], [1, 2]] }, c, data.meta.graph, s, 1.5).t).toEqual([0, 1.5])
  const bar = { ...c, kind: 'bar' }
  expect(live({ name: 'c', kind: 'bar', values: [0, 0] }, bar, data.meta.graph, s, 12).values).toEqual([Object.keys(s.agents!).length, s.data!.d.v])
})

test('a histogram of many values draws: no spread of every value into Math.min or Math.max', () => {
  const v = Array.from({ length: 200_000 }, (_, i) => i % 1000)
  const t = v.map(() => 0)
  const g = { data: [{ name: 'h', kind: 'histogram', bins: 4, low: null, high: null }],
    charts: [{ name: 'c', kind: 'histogram', series: [{ source: ['data', 'h'] }] }] }
  const [d] = chartData(g, { t: [0], data: { h: { t, x: v.map(() => null), v } } }, 0)
  expect(d.edges).toEqual([0, 249.75, 499.5, 749.25, 999])
  expect(d.counts![0].reduce((a, b) => a + b, 0)).toBe(200_000)
})

import { ticks } from './dashboard.ts'

test('ticks: round steps of 1, 2, or 5 times a power of ten, inside the range', () => {
  expect(ticks(0, 1000)).toEqual([0, 200, 400, 600, 800, 1000])
  expect(ticks(0, 3)).toEqual([0, 0.5, 1, 1.5, 2, 2.5, 3])
  expect(ticks(4.41, 28.81)).toEqual([5, 10, 15, 20, 25])
  expect(ticks(0, 0.3)).toEqual([0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3])
  expect(ticks(2, 2)).toEqual([2])
})
