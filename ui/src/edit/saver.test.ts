import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { saver } from './saver'

beforeEach(() => { vi.useFakeTimers() })
afterEach(() => { vi.useRealTimers() })

const recipe = (seed: number) => ({ seed }) as never

it('sends the last edit a moment after it, once', async () => {
  const sent: unknown[] = []
  const s = saver(async (r) => { sent.push(r) }, 300)
  s.edit(recipe(1))
  s.edit(recipe(2))
  await vi.advanceTimersByTimeAsync(299)
  expect(sent).toEqual([])
  await vi.advanceTimersByTimeAsync(1)
  expect(sent).toEqual([{ seed: 2 }])
  expect(await s.flush()).toBe(true) // nothing new: not sent again
  expect(sent).toHaveLength(1)
})

it('close sends an edit still waiting for its timer, and only then', async () => {
  const sent: unknown[] = []
  const s = saver(async (r) => { sent.push(r) }, 300)
  s.edit(recipe(7))
  await s.close() // the page goes before the timer: the edit is not lost
  expect(sent).toEqual([{ seed: 7 }])
  await vi.advanceTimersByTimeAsync(1000)
  expect(sent).toHaveLength(1) // and the cleared timer sends nothing more
  await s.close()
  expect(sent).toHaveLength(1)
})
