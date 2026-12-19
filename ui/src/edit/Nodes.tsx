import { useEffect, useRef } from 'react'
import { Handle, NodeResizer, Position, useUpdateNodeInternals, type NodeProps } from '@xyflow/react'
import { ChartBody } from '../Dashboard.tsx'
import type { ChartDecl, Drawn } from '../dashboard.ts'
import { CHART_LABEL } from './analysis'
import { TypeIcon } from '../look'
import { drawFloor } from '../floor/draw'
import type { SpaceDoc } from '../floor/geometry'
import { stepOf } from '../floor/scene'

export const NODE_W = 160
const HEAD = 50 // the part with the glyph and the name, on a block that lists its ports underneath
const ROW = 18
// A side with more than one port lists them in rows under the name; one port sits beside the name.
const rows = (inputs: number, outputs: number) => Math.max(inputs > 1 ? inputs : 0, outputs > 1 ? outputs : 0)
export const nodeHeight = (inputs: number, outputs: number) => (rows(inputs, outputs) ? HEAD + ROW * rows(inputs, outputs) + 8 : 56)

export interface BlockData { type: string; inputs: string[]; outputs: string[]; bad: boolean; [k: string]: unknown }
export interface PoolData { summary: string; bad: boolean; [k: string]: unknown }

// One handle per port. A port is named when its side has more than one.
function Side({ names, kind, listed }: { names: string[]; kind: 'target' | 'source'; listed: boolean }) {
  const left = kind === 'target'
  return names.map((name, i) => {
    const top = names.length > 1 ? HEAD + ROW * i + ROW / 2 + 4 : listed ? HEAD / 2 : '50%'
    return (
      <div key={name}>
        <Handle id={name} type={kind} position={left ? Position.Left : Position.Right} style={{ top }} title={name} />
        {names.length > 1 && <span className={`port ${left ? 'in' : 'out'}`} style={{ top }}>{name}</span>}
      </div>
    )
  })
}

const Flag = () => <span className="node-flag" title="has problems: see the list under the canvas">!</span>

export function BlockNode({ id, data, selected }: NodeProps) {
  const d = data as BlockData
  const update = useUpdateNodeInternals()
  const ports = [...d.inputs, '|', ...d.outputs].join(',')
  // handles moved: React Flow must measure them again. `update` is left out of the deps on purpose:
  // it is a new function on every render, and calling it renders this node.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => update(id), [id, ports])
  const listed = rows(d.inputs.length, d.outputs.length) > 0
  return (
    <div className={`node${listed ? ' rows' : ''}${selected ? ' selected' : ''}${d.bad ? ' bad' : ''}`} style={{ width: NODE_W, height: nodeHeight(d.inputs.length, d.outputs.length) }}>
      {listed && <div className="node-ports" />}
      <Side names={d.inputs} kind="target" listed={listed} />
      <div className="node-head">
        <TypeIcon type={d.type} />
        <div className="node-text">
          <div className="node-type">{d.type}</div>
          <div className="node-id">{id}</div>
        </div>
      </div>
      {d.bad && <Flag />}
      <Side names={d.outputs} kind="source" listed={listed} />
    </div>
  )
}

export function PoolNode({ id, data, selected }: NodeProps) {
  const d = data as PoolData
  return (
    <div className={`node pool${selected ? ' selected' : ''}${d.bad ? ' bad' : ''}`} style={{ width: NODE_W }}>
      <div className="node-head">
        <TypeIcon type="Pool" />
        <div className="node-text">
          <div className="node-type">Pool, {d.summary}</div>
          <div className="node-id">{id}</div>
        </div>
      </div>
      {d.bad && <Flag />}
    </div>
  )
}

// An element of Main or of an agent type (agent layer, stage 3): its kind, its name, and a few
// words of what it holds. No ports: elements are reached by name, not by connections.
export interface ElementData { kind: string; summary: string; bad: boolean; label: string; [k: string]: unknown }
export const ELEMENT_W = 150

export function ElementNode({ data, selected }: NodeProps) {
  const d = data as ElementData
  return (
    <div className={`node element${selected ? ' selected' : ''}${d.bad ? ' bad' : ''}`} style={{ width: ELEMENT_W }} title={`${d.kind} ${d.label}: ${d.summary}`}>
      <div className="node-head">
        <TypeIcon type={d.kind} />
        <div className="node-text">
          <div className="node-id">{d.label}</div>
          <div className="node-type">{d.summary || d.kind}</div>
        </div>
      </div>
      {d.bad && <Flag />}
    </div>
  )
}

// The floor on Main's canvas, drawn to scale by the replay's own drawing. Double click to edit it.
export interface FloorData { space: SpaceDoc; k: number; x0: number; y0: number; w: number; h: number; [k: string]: unknown }
export const FLOOR_PAD = 12, FLOOR_HEAD = 24

export function FloorNode({ data, selected }: NodeProps) {
  const d = data as FloorData
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const c = ref.current
    const ctx = c?.getContext('2d')
    if (!c || !ctx) return // a test's DOM has no canvas drawing
    const r = window.devicePixelRatio || 1
    c.width = Math.ceil(d.w * r)
    c.height = Math.ceil(d.h * r)
    ctx.setTransform(r, 0, 0, r, 0, 0)
    ctx.clearRect(0, 0, d.w, d.h)
    drawFloor(ctx, d.space, { k: d.k, ox: FLOOR_PAD - d.x0 * d.k, oy: FLOOR_PAD - d.y0 * d.k }, stepOf(d.space))
  }, [d])
  return (
    <div className={`node floor-node${selected ? ' selected' : ''}`} title="The floor. Drag to move it; double click to edit it.">
      <div className="floor-head"><TypeIcon type="Floor" /><span>Floor</span><span className="muted small">double click to edit</span></div>
      <canvas ref={ref} style={{ width: d.w, height: d.h, display: 'block' }} />
    </div>
  )
}

// A chart on Main's canvas (charts and data, stage 3): resizable, drawing the last run's chart at
// its end when there is one whose kind and series count match, and a placeholder of its kind otherwise.
export interface PlotData { c: ChartDecl; drawn?: Drawn; end: number; bad: boolean; onResize: (b: { x: number; y: number; w: number; h: number }) => void; [k: string]: unknown }

export function PlotNode({ data, selected }: NodeProps) {
  const d = data as PlotData
  const w = d.c.w ?? 480, h = d.c.h ?? 260
  const label = CHART_LABEL[d.c.kind] ?? 'Chart'
  const live = d.drawn && d.drawn.kind === d.c.kind && (d.drawn.y ?? d.drawn.counts ?? d.drawn.values ?? []).length === d.c.series.length
  return (
    <div className={`node plot-node${selected ? ' selected' : ''}${d.bad ? ' bad' : ''}`} style={{ width: w, height: h }} data-kind={d.c.kind} data-preview={live ? 'run' : 'none'}>
      <NodeResizer isVisible={selected} minWidth={160} minHeight={100} lineClassName="sc-resize" handleClassName="sc-resize-handle"
        onResizeEnd={(_, p) => d.onResize({ x: p.x, y: p.y, w: p.width, h: p.height })} />
      <div className="plot-head"><TypeIcon type={label} /><b>{d.c.title || d.c.name}</b><span className="muted small">{label}</span></div>
      {live
        ? <div className="nodrag-off"><ChartBody c={d.c} d={d.drawn!} w={w - 16} h={Math.max(40, h - 40)} t={d.end} end={d.end} /></div>
        : <div className="plot-empty"><TypeIcon type={label} /><span>{d.c.series.length ? 'Run the model to see it here.' : 'No series yet: add one in its properties.'}</span></div>}
      {d.bad && <Flag />}
    </div>
  )
}
