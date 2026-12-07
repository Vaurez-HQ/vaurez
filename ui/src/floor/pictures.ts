// The pictures a floor draws (its background, image shapes), loaded once each. `url` says where
// a picture's name is served; with none (a trace opened on its own) there are no pictures.
import { useRef, useState } from 'react'

export interface Pictures { get(name: unknown): HTMLImageElement | undefined; missing: boolean }

export function usePictures(url?: (name: string) => string): Pictures {
  const cache = useRef(new Map<string, HTMLImageElement | 'loading' | 'failed'>())
  const [, bump] = useState(0)
  let missing = false
  return {
    get(name) {
      if (typeof name !== 'string' || !name) return undefined
      if (!url) { missing = true; return undefined }
      const key = url(name)
      const got = cache.current.get(key)
      if (got instanceof HTMLImageElement) return got
      if (got === 'failed') missing = true
      if (!got) {
        cache.current.set(key, 'loading')
        const img = new Image() // only ever an image: nothing inside an SVG runs
        img.onload = () => { cache.current.set(key, img); bump((n) => n + 1) }
        img.onerror = () => { cache.current.set(key, 'failed'); bump((n) => n + 1) }
        img.src = key
      }
      return undefined
    },
    get missing() { return missing },
  }
}
