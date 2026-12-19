// How the experiment page saves its recipe: a moment after the last edit, one save at a time, the
// newest recipe each time. `close` sends an edit still waiting for its timer, so leaving the page
// (another tab, its x, a tree row) does not lose it. A failed save is sent again by the next flush,
// which is how Run makes sure the file it runs is the recipe on the screen.
import type { Recipe } from './experiments'

export function saver(send: (r: Recipe) => Promise<unknown>, wait = 300) {
  let latest: Recipe | null = null // the recipe on the screen
  let sent: Recipe | null = null // the last one sent
  let ok = true // whether that send went through
  let error = '' // why it did not
  let timer: ReturnType<typeof setTimeout> | undefined
  let queue: Promise<boolean> = Promise.resolve(true)
  // Resolves true when the file holds the recipe on the screen.
  const flush = (): Promise<boolean> => {
    clearTimeout(timer)
    queue = queue.then(async () => {
      const r = latest
      if (!r || r === sent) return ok
      sent = r
      try { await send(r); ok = true } catch (e) { ok = false; error = (e as Error).message; sent = null } // not on disk: send it again next time
      return ok
    })
    return queue
  }
  return {
    edit(r: Recipe) { latest = r; clearTimeout(timer); timer = setTimeout(flush, wait) },
    flush,
    error: () => error,
    close: (): Promise<boolean> => (latest !== null && latest !== sent ? flush() : (clearTimeout(timer), Promise.resolve(ok))),
  }
}
