import { useCallback, useEffect, useRef, type DragEvent } from 'react'
import { Background, BackgroundVariant, Controls, MarkerType, MiniMap, ReactFlow, useEdgesState, useNodesInitialized, useNodesState, useReactFlow, type Connection, type Edge, type Node } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import type { Check } from './api'
import { blocks, conns, pools, target, type Doc } from './doc'
import { BlockNode, PoolNode } from './Nodes'

const nodeTypes = { block: BlockNode, pool: PoolNode }
export const DRAG_TYPE = 'application/vz-block'

function poolSummary(p: Record<string, any>): string {
  if (Array.isArray(p.schedule)) return 'schedule'
  return typeof p.capacity === 'number' ? `capacity ${p.capacity}` : 'capacity 1'
}

function bad(doc: Doc, check: Check) {
  const nodes = new Set<string>()
  const edges = new Set<number>()
  for (const p of check.problems) {
    const t = target(doc, p.where)
    if (t.node) nodes.add(t.node)
    if (t.edge !== undefined) edges.add(t.edge)
  }
  return { nodes, edges }
}

// The document as React Flow nodes. What React Flow keeps on a node (its measured size, whether it
// is selected) is carried over from `prev`.
function toNodes(doc: Doc, check: Check, prev: Node[]): Node[] {
  const old = new Map(prev.map((n) => [n.id, n]))
  const wrong = bad(doc, check).nodes
  const node = (item: Record<string, any>, type: string, data: Record<string, unknown>): Node => ({
    ...old.get(item.id), id: item.id, type, position: { x: item.x ?? 0, y: item.y ?? 0 }, data,
  })
  return [
    ...blocks(doc).map((b) => node(b, 'block', { type: b.type ?? '?', inputs: check.ports[b.id]?.inputs ?? [], outputs: check.ports[b.id]?.outputs ?? [], bad: wrong.has(b.id) })),
    ...pools(doc).map((p) => node(p, 'pool', { summary: poolSummary(p), bad: wrong.has(p.id) })),
  ]
}

function toEdges(doc: Doc, check: Check, prev: Edge[]): Edge[] {
  const old = new Map(prev.map((e) => [e.id, e]))
  const wrong = bad(doc, check).edges
  const seen = new Set<string>()
  return conns(doc).map((c, i) => {
    let id = `${c.from}.${c.out}`
    if (seen.has(id)) id += `#${i}` // an output connected twice is a problem, but both lines still show
    seen.add(id)
    const color = wrong.has(i) ? '#c93a3a' : '#8a93a3' // --danger and the edge grey of index.css
    return {
      ...old.get(id), id, source: c.from, sourceHandle: c.out, target: c.to, targetHandle: c.in, data: { index: i },
      markerEnd: { type: MarkerType.ArrowClosed, color }, style: { stroke: color, strokeWidth: 1.5 },
    }
  })
}

interface Props {
  doc: Doc
  check: Check
  picked: string[]
  onPick: (ids: string[]) => void
  onAdd: (type: string, x: number, y: number) => void
  onMove: (to: Record<string, { x: number; y: number }>) => void
  onConnect: (from: string, out: string, to: string, inp: string) => void
  onRemove: (nodes: string[], edges: number[]) => void
  // a right click: on a node, on a connection (its index), or on the empty canvas (neither)
  onMenu: (at: { x: number; y: number; node?: string; edge?: number }) => void
}

export function Canvas({ doc, check, picked, onPick, onAdd, onMove, onConnect, onRemove, onMenu }: Props) {
  const flow = useReactFlow()
  // Nodes and edges live in React Flow's state (it keeps measured sizes and selection there);
  // the document is the truth and is copied in on every change.
  // filled at mount, so the first view fits the model
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>(toNodes(doc, check, []))
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(toEdges(doc, check, []))

  useEffect(() => {
    setNodes((prev) => toNodes(doc, check, prev))
    setEdges((prev) => toEdges(doc, check, prev))
  }, [doc, check, setNodes, setEdges])

  // The editor holds which nodes are picked: the canvas reports its selection there, and a pick
  // made outside the canvas (a new block, a paste, a click in the problems list) is applied here.
  useEffect(() => {
    setNodes((ns) => ns.map((n) => (!!n.selected === picked.includes(n.id) ? n : { ...n, selected: picked.includes(n.id) })))
  }, [picked, setNodes])

  // Fit the model into view once, when its nodes have been measured. An empty model has nothing
  // to fit, and the first block dropped on it must not move the view.
  const measured = useNodesInitialized()
  const fitted = useRef(blocks(doc).length + pools(doc).length === 0)
  useEffect(() => {
    if (!measured || fitted.current) return
    fitted.current = true
    void flow.fitView({ maxZoom: 1, padding: '8%' })
  }, [measured, flow])

  // stable, or React Flow reports the selection again on every render
  const selectionChanged = useCallback(({ nodes: ns }: { nodes: Node[] }) => onPick(ns.map((n) => n.id)), [onPick])

  const drop = (e: DragEvent) => {
    const type = e.dataTransfer.getData(DRAG_TYPE)
    if (!type) return
    e.preventDefault()
    const at = flow.screenToFlowPosition({ x: e.clientX, y: e.clientY })
    onAdd(type, at.x - 80, at.y - 28) // the pointer holds the middle of the new node
  }

  const menu = (e: { preventDefault: () => void; clientX: number; clientY: number }, on: { node?: string; edge?: number } = {}) => {
    e.preventDefault()
    onMenu({ x: e.clientX, y: e.clientY, ...on })
  }
  const empty = blocks(doc).length + pools(doc).length === 0

  return (
    <div className="canvas" onDrop={drop} onDragOver={(e) => { if (e.dataTransfer.types.includes(DRAG_TYPE)) e.preventDefault() }}>
      <ReactFlow
        nodes={nodes} edges={edges} nodeTypes={nodeTypes}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeDragStop={(_, __, dragged) => onMove(Object.fromEntries(dragged.map((n) => [n.id, n.position])))}
        onConnect={(c: Connection) => { if (c.sourceHandle && c.targetHandle) onConnect(c.source, c.sourceHandle, c.target, c.targetHandle) }}
        onDelete={({ nodes: ns, edges: es }) => onRemove(ns.map((n) => n.id), es.map((e) => (e.data as { index: number }).index))}
        onSelectionChange={selectionChanged}
        onNodeContextMenu={(e, n) => menu(e, { node: n.id })}
        onSelectionContextMenu={(e, ns) => menu(e, { node: ns[0]?.id })}
        onEdgeContextMenu={(e, edge) => menu(e, { edge: (edge.data as { index: number }).index })}
        onPaneContextMenu={(e) => menu(e)}
        deleteKeyCode={['Backspace', 'Delete']} minZoom={0.1}
      >
        <Background variant={BackgroundVariant.Dots} gap={20} size={1.5} color="#d3d8e0" />
        <Controls showInteractive={false} />
        {!empty && <MiniMap pannable zoomable style={{ width: 150, height: 96 }} nodeColor="#c3c9d3" nodeStrokeWidth={0} nodeBorderRadius={6} maskColor="rgb(243 244 247 / 0.7)" />}
      </ReactFlow>
      {empty && (
        <div className="empty">
          <div className="empty-card">
            <h3>An empty model</h3>
            <ol>
              <li>Drag a block from the left onto the canvas.</li>
              <li>Connect ports: drag from an output on the right of a block to an input on the left of another.</li>
              <li>Press Run when the model has no problems.</li>
            </ol>
          </div>
        </div>
      )}
    </div>
  )
}
