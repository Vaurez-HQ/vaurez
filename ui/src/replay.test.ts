import { expect, test } from 'vitest'
import fixture from './__fixtures__/assembly.json'
import { applyRow, newState, type Row } from './replay'

test('applyRow matches Python apply at every checkpoint', () => {
  const s = newState(fixture.meta)
  const rows = fixture.rows as Row[]
  let k = 0
  rows.forEach((r, i) => {
    applyRow(s, r)
    if (i % 1000 === 999) expect(s).toEqual(fixture.states[k++])
  })
  expect(k).toBe(fixture.states.length)
  expect(k).toBe(5)
})
