import { expect, test } from 'vitest'
import assembly from './__fixtures__/assembly.json'
import clinic from './__fixtures__/clinic.json'
import drops from './__fixtures__/drops.json'
import floor from './__fixtures__/floor.json'
import inventory from './__fixtures__/inventory.json'
import { applyRow, newState, type Row } from './replay'

test.each<[string, any]>([['assembly', assembly], ['clinic', clinic], ['inventory', inventory], ['drops', drops], ['floor', floor]])(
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
