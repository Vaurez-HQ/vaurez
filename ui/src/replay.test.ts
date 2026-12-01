import { expect, test } from 'vitest'
import assembly from './__fixtures__/assembly.json'
import clinic from './__fixtures__/clinic.json'
import drops from './__fixtures__/drops.json'
import inventory from './__fixtures__/inventory.json'
import { applyRow, newState, type Row } from './replay'

test.each([['assembly', assembly], ['clinic', clinic], ['inventory', inventory], ['drops', drops]])(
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
