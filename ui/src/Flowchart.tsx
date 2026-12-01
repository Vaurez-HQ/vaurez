import { useEffect, useMemo, useState } from 'react'
import { ReactFlow, type Edge, type Node } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { BlockNode } from './BlockNode'
import { counters, layout, type Graph, type Layout } from './layout'
import type { State } from './replay'

const nodeTypes = { block: BlockNode }

export function Flowchart({ graph, state, onReady }: { graph: Graph; state: State; onReady?: (l: Layout) => void }) {
  const [lay, setLay] = useState<Layout | null>(null)
  useEffect(() => {
    let live = true
    layout(graph).then((l) => {
      if (!live) return
      setLay(l)
      onReady?.(l)
    })
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [graph])
  const counts = useMemo(() => counters(state, graph), [state, graph])
  const nodes: Node[] = useMemo(
    () =>
      (lay?.nodes ?? []).map((n) => {
        const b = graph.blocks.find((x) => x.id === n.id)!
        return { id: n.id, type: 'block', position: { x: n.x, y: n.y }, data: { type: b.type, label: b.id, counts: counts[b.id] } }
      }),
    [lay, graph, counts],
  )
  const edges: Edge[] = useMemo(
    () => graph.connections.map((c, i) => ({ id: String(i), source: c.from, target: c.to })),
    [graph],
  )
  return (
    <div style={{ width: '100%', height: '100%' }}>
      <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} nodesDraggable={false} nodesConnectable={false} fitView minZoom={0.1} />
    </div>
  )
}
