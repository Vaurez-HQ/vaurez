import { useEffect, useLayoutEffect, useRef } from 'react'
import { useViewportStore } from '@xyflow/react'
import type { Layout } from './layout'
import { hitTest, placeDots, type Dot, type Glide } from './player'
import type { State } from './replay'

const R = 5

// Canvas over the flowchart. Render it as a child of <ReactFlow> so it shares the viewport transform.
export function Dots({ positions, state, glides, onClickEntity }: { positions: Layout; state: State; glides: Glide[]; onClickEntity?: (eid: number) => void }) {
  const { transform, width, height } = useViewportStore()
  const ref = useRef<HTMLCanvasElement>(null)
  const live = useRef({ positions, state, glides, transform, width, height })
  useLayoutEffect(() => {
    live.current = { positions, state, glides, transform, width, height }
  })
  const dots = useRef<Dot[]>([])

  // Hit test in flow coordinates, about 8 screen pixels wide at any zoom.
  const dotAt = (x: number, y: number, zoom: number) => hitTest(dots.current, x, y, 8 / zoom)

  // Redraw every frame so glides animate between player ticks.
  useEffect(() => {
    let id = 0
    const draw = () => {
      id = requestAnimationFrame(draw)
      const c = ref.current
      const ctx = c?.getContext('2d')
      if (!c || !ctx) return
      const { positions, state, glides, transform: [tx, ty, zoom], width, height } = live.current
      const dpr = window.devicePixelRatio || 1
      if (c.width !== Math.round(width * dpr)) c.width = Math.round(width * dpr)
      if (c.height !== Math.round(height * dpr)) c.height = Math.round(height * dpr)
      ctx.setTransform(dpr * zoom, 0, 0, dpr * zoom, dpr * tx, dpr * ty)
      ctx.clearRect(-tx / zoom, -ty / zoom, width / zoom, height / zoom)
      // ponytail: placeDots runs every frame and scans lay.edges per glide (O(glides x edges)); index edges by from/to, or recompute only on state change, if frames drop on big models
      dots.current = placeDots(positions, state, glides, performance.now())
      ctx.fillStyle = '#0e7a62' // --accent of index.css
      ctx.beginPath()
      const r = Math.max(R, 4 / zoom) // never under 4 screen pixels, however far the view is zoomed out
      for (const d of dots.current) {
        ctx.moveTo(d.x + r, d.y)
        ctx.arc(d.x, d.y, r, 0, 2 * Math.PI)
      }
      ctx.fill()
    }
    id = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(id)
  }, [])

  // The canvas lets pointer events through (pan and zoom keep working); clicks are caught on the parent.
  useEffect(() => {
    const host = ref.current?.parentElement
    if (!host || !onClickEntity) return
    const click = (ev: MouseEvent) => {
      const r = host.getBoundingClientRect()
      const [tx, ty, zoom] = live.current.transform
      const eid = dotAt((ev.clientX - r.left - tx) / zoom, (ev.clientY - r.top - ty) / zoom, zoom)
      if (eid !== null) onClickEntity(eid)
    }
    host.addEventListener('click', click)
    return () => host.removeEventListener('click', click)
  }, [onClickEntity])

  return <canvas ref={ref} style={{ position: 'absolute', left: 0, top: 0, width, height, pointerEvents: 'none', zIndex: 5 }} />
}
