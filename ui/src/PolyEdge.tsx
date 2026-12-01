import { BaseEdge, type EdgeProps } from '@xyflow/react'
import type { Pt } from './layout'

// Draws the ELK polyline, so lines and Task 7 dots share one geometry.
export function PolyEdge({ id, data, markerEnd }: EdgeProps) {
  const pts = (data as { points: Pt[] }).points
  const d = pts.map((p, i) => `${i ? 'L' : 'M'}${p.x},${p.y}`).join(' ')
  return <BaseEdge id={id} path={d} markerEnd={markerEnd} />
}
