import { expect, test } from 'vitest'
import { liveValues, upTo, upToLive } from './charts'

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

test('liveValues reads contents, busy, and out from the state', () => {
  const st: any = { where: { 1: 'q', 2: 'q', 3: 's', 4: null, 5: ['batch', 9] }, pools: { doc: { busy: { 0: 1, 1: 2 } } }, out: { k: 3 } }
  expect(liveValues('Contents', ['q', 's', 'z'], st)).toEqual([2, 1, 0])
  expect(liveValues('Busy', ['doc'], st)).toEqual([2])
  expect(liveValues('Cumulative out', ['k', 'x'], st)).toEqual([3, 0])
})
