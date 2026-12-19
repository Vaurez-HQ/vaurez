import { expect, test } from 'vitest'
import assembly from './__fixtures__/assembly.json'
import clinic from './__fixtures__/clinic.json'
import drops from './__fixtures__/drops.json'
import floor from './__fixtures__/floor.json'
import inventory from './__fixtures__/inventory.json'
import kanjurmarg from './__fixtures__/kanjurmarg.json'
import agents from './__fixtures__/agents.json'
import charts from './__fixtures__/charts.json'
import data from './__fixtures__/data.json'
import { applyRow, newState, type Row } from './replay'

test.each<[string, any]>([['assembly', assembly], ['clinic', clinic], ['inventory', inventory], ['drops', drops], ['floor', floor],
  ['kanjurmarg', kanjurmarg], ['agents', agents], ['charts', charts], ['data', data]])(
  'applyRow matches Python apply at every checkpoint: %s',
  (_name, fx) => {
    const s = newState(fx.meta)
    const rows = fx.rows as Row[]
    let k = 0
    rows.forEach((r, i) => {
      applyRow(s, r)
      if (i % fx.every === fx.every - 1) expect(s).toEqual(fx.states[k++])
    })
    expect(k).toBe(fx.states.length)
    expect(k).toBe(rows.length / fx.every)
  },
)

test('a trace with no space has no floor part', () => {
  expect('floor' in newState(clinic.meta)).toBe(false)
  expect('floor' in newState(floor.meta)).toBe(true)
})

test('a trace with no populations has no agent parts', () => {
  expect('agents' in newState(floor.meta)).toBe(false)
  expect('pos' in newState(floor.meta).floor!).toBe(false)
  expect('agents' in newState(kanjurmarg.meta)).toBe(true)
})

test('a trace with no statecharts has no chart parts', () => {
  expect('charts' in newState(kanjurmarg.meta)).toBe(false)
  expect('chart_of' in newState(agents.meta)).toBe(false)
  expect(newState(charts.meta).charts!.cells.sc).toEqual({ A: 0, B1: 0, B2: 0, Gone: 0 })
})

test('a trace with no data elements has no data part', () => {
  expect('data' in newState(agents.meta)).toBe(false)
  expect(newState(data.meta).data!.h).toEqual({ n: 0, sum: 0, x: null, v: null })
})
