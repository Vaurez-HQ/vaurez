import { expect, test } from 'vitest'
import { upTo } from './charts'

test('upTo drops points after t and keeps columns aligned', () => {
  const s = { t: [0, 1, 2, 3], y: [[5, 6, 7, 8], [1, 2, 3, 4]] }
  expect(upTo(s, 2)).toEqual({ t: [0, 1, 2], y: [[5, 6, 7], [1, 2, 3]] })
  expect(upTo(s, 1.5).t).toEqual([0, 1])
  expect(upTo(s, -1)).toEqual({ t: [], y: [[], []] })
  expect(upTo(s, 99).t).toHaveLength(4)
})
