import { expect, test } from 'vitest'
import { chartsAt } from './EntityPanel'

test('chartsAt gives each chart its state at the playhead and its changes up to it', () => {
  const charts = { sc: [[1.5, 'A'], [2.5, 'B1'], [4.5, 'Gone']] as [number, string][] }
  expect(chartsAt(charts, 3)).toEqual([{ chart: 'sc', now: 'B1', changes: [[1.5, 'A'], [2.5, 'B1']] }])
  expect(chartsAt(charts, 1)).toEqual([{ chart: 'sc', now: null, changes: [] }])
  expect(chartsAt(undefined, 3)).toEqual([])
})
