// A drawing property written as JavaScript: compiled once, called each frame.
// Strict mode, with the page's own names shadowed. That stops accidents (an expression that
// reaches for `document` gets undefined); it is not a security wall, which is why the page asks
// before it evaluates anything from a file.
const SHADOW = ['window', 'document', 'globalThis', 'self', 'top', 'parent', 'frames', 'fetch', 'XMLHttpRequest', 'WebSocket',
  'localStorage', 'sessionStorage', 'indexedDB', 'navigator', 'location', 'history', 'alert', 'confirm', 'prompt', 'open',
  'Function', 'postMessage', 'setTimeout', 'setInterval', 'requestAnimationFrame', 'process', 'require']

export type Fn = (...args: any[]) => unknown
const cache = new Map<string, Fn>()

// `names` are what the text may use, in the order the caller passes them. `statement`: a click's
// code, run for what it does; otherwise an expression, run for its value.
export function compile(text: string, names: string[], statement = false): Fn {
  const key = `${statement ? 's' : 'e'}|${names.join(',')}|${text}`
  let fn = cache.get(key)
  if (!fn) {
    try {
      // The newline lets an expression end in a line comment.
      fn = new Function(...names, ...SHADOW.filter((n) => !names.includes(n)), `"use strict"; ${statement ? text : `return (${text}\n)`}`) as Fn
    } catch (e) {
      const err = e as Error
      fn = () => { throw err } // a text that does not parse fails each time it is used, like one that throws
    }
    cache.set(key, fn)
  }
  return fn
}

// A name for a drawing that only that drawing has: where `vz serve`, which has no file to name,
// keeps the answer to "run this drawing's JavaScript?". Another trace has another drawing, so it asks again.
export async function fingerprint(v: unknown): Promise<string> {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(v ?? null)))
  return [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, '0')).join('')
}
