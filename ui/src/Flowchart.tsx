import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Background, BackgroundVariant, ReactFlow, MarkerType, useNodesState, type Edge, type Node } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { BlockNode } from './BlockNode'
import { PolyEdge } from './PolyEdge'
import { counters, layout, type Graph, type Layout, type Pt } from './layout'
import type { State } from './replay'

const nodeTypes = { block: BlockNode }
const edgeTypes = { poly: PolyEdge }

// children render inside <ReactFlow>, so overlays such as Dots share its viewport.
export function Flowchart({ graph, at, state, onReady, children }: { graph: Graph; at?: Record<string, Pt>; state: State; onReady?: (l: Layout) => void; children?: ReactNode }) {
  const [lay, setLay] = useState<Layout | null>(null)
  useEffect(() => {
    let live = true
    layout(graph, at).then((l) => {
      if (!live) return
      setLay(l)
      onReady?.(l)
    }).catch((e) => console.error('layout failed', e))
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [graph, at])
  const counts = useMemo(() => counters(state, graph), [state, graph])
  // Nodes live in state so React Flow keeps its measured sizes and handle bounds (needed for edges to render).
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([])
  useEffect(() => {
    setNodes((lay?.nodes ?? []).map((n) => {
      const b = graph.blocks.find((x) => x.id === n.id)!
      return { id: n.id, type: 'block', position: { x: n.x, y: n.y }, data: { type: b.type, label: b.id, counts: undefined } }
    }))
  }, [lay, graph])
  useEffect(() => {
    setNodes((ns) => ns.map((n) => ({ ...n, data: { ...n.data, counts: counts[n.id] } })))
  }, [counts, lay])
  const edges: Edge[] = useMemo(
    () => (lay?.edges ?? []).map((e, i) => ({ id: String(i), type: 'poly', source: e.from, target: e.to, data: { points: e.points }, markerEnd: { type: MarkerType.ArrowClosed, color: '#8a93a3' } })),
    [lay],
  )
  if (!lay) return <div style={{ width: '100%', height: '100%' }} />
  // ReactFlow mounts only once nodes exist, so fitView sees them.
  return (
    <div style={{ width: '100%', height: '100%' }}>
      <ReactFlow nodes={nodes} onNodesChange={onNodesChange} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes} nodesDraggable={false} nodesConnectable={false} fitView minZoom={0.1}>
        <Background variant={BackgroundVariant.Dots} gap={20} size={1.5} color="#d3d8e0" />
        {children}
      </ReactFlow>
    </div>
  )
}
