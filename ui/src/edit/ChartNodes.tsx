// Statecharts on an agent type's canvas (statecharts, stage 3), drawn in AnyLogic's manner: states
// as rounded boxes (resizable; a child inside its parent), the entry point as a dot with an arrow
// to the initial state, a branch as a diamond, a final state as a ringed dot, and transitions as
// curves with an icon at the start for their trigger. An internal transition is a loop in its state.
import { BaseEdge, EdgeLabelRenderer, Handle, NodeResizer, Position, useInternalNode, type EdgeProps, type NodeProps } from '@xyflow/react'
import type { ReactNode } from 'react'
import { initialArrow, type ChartNode } from './statecharts'

export interface StateData extends Omit<ChartNode, 'id' | 'kind' | 'x' | 'y'> { bad: boolean; onPick: (key: string) => void; onResize: (b: { x: number; y: number; w: number; h: number }) => void; [k: string]: unknown }

// One handle all round: with the canvas in loose connection mode, a drag from any state to any
// other is a transition, whichever way it goes.
const Ends = () => (
  <>
    <Handle id="in" type="target" position={Position.Top} className="sc-handle" />
    <Handle id="out" type="source" position={Position.Bottom} className="sc-handle" />
  </>
)

// A trigger's icon, in a small white disc: clock, rate, question mark, envelope, arrival flag.
export function TriggerIcon({ trigger }: { trigger?: string }) {
  const path: Record<string, ReactNode> = {
    timeout: <><circle cx="8" cy="8" r="5" /><path d="M8 5v3.2l2 1.2" /></>,
    rate: <path d="M3 12.5c2-8 4-8 5-4s3 4 5-4" />,
    condition: <path d="M5.5 6a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .8-1 1.5M8 12.2v.1" />,
    message: <><rect x="2.5" y="4" width="11" height="8" rx="1" /><path d="m2.5 4.5 5.5 4 5.5-4" /></>,
    arrival: <path d="M4.5 13.5v-11M4.5 3h7l-2 2.5 2 2.5h-7" />,
    default: <path d="M4 8h8M9 5l3 3-3 3" />,
  }
  return (
    <svg className="sc-trigger" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-label={trigger}>
      <circle cx="8" cy="8" r="7.5" fill="#fff" stroke="#c3c9d3" strokeWidth="1" />
      <g transform="translate(1.6 1.6) scale(0.8)">{path[trigger ?? ''] ?? null}</g>
    </svg>
  )
}

export function StateNode({ id, data, selected }: NodeProps) {
  const d = data as StateData
  return (
    <div className={`sc-state${d.composite ? ' composite' : ''}${selected ? ' selected' : ''}${d.bad ? ' bad' : ''}`} data-key={id}
      style={{ width: d.w, height: d.h, ...(d.fill && !d.composite ? { background: d.fill } : {}), ...(d.fill && d.composite ? { borderColor: d.fill } : {}) }}>
      <NodeResizer isVisible={selected} minWidth={60} minHeight={30} lineClassName="sc-resize" handleClassName="sc-resize-handle"
        onResizeEnd={(_, p) => d.onResize({ x: p.x, y: p.y, w: p.width, h: p.height })} />
      <Ends />
      <span className="sc-label">{d.label}</span>
      {d.loops.length > 0 && (
        <div className="sc-loops">
          {d.loops.map((l) => (
            <button key={l.key} className="sc-loop nodrag" title={`internal transition ${l.label}`} aria-label={`internal transition ${l.label}`}
              onClick={(e) => { e.stopPropagation(); d.onPick(l.key) }}>
              <svg viewBox="0 0 22 14" width="22" height="14" fill="none" stroke="currentColor" strokeWidth="1.3"><path d="M3 12C0 4 8 0 11 6s9 4 8-4" /><path d="m17 2 2 0 0 2" /></svg>
              <TriggerIcon trigger={l.trigger} />
            </button>
          ))}
        </div>
      )}
      {d.bad && <span className="node-flag" title="has problems: see the list under the canvas">!</span>}
    </div>
  )
}

export function BranchNode({ id, data, selected }: NodeProps) {
  const d = data as StateData
  return (
    <div className={`sc-branch${selected ? ' selected' : ''}${d.bad ? ' bad' : ''}`} data-key={id} title={`branch ${d.label}`}>
      <Ends />
      <div className="sc-diamond" />
      <span className="sc-small-label">{d.label}</span>
    </div>
  )
}

export function FinalNode({ id, data, selected }: NodeProps) {
  const d = data as StateData
  return (
    <div className={`sc-final${selected ? ' selected' : ''}${d.bad ? ' bad' : ''}`} data-key={id} title={`final state ${d.label}`}>
      <Ends />
      <div className="sc-ring"><div className="sc-dot" style={d.fill ? { background: d.fill } : undefined} /></div>
      <span className="sc-small-label">{d.label}</span>
    </div>
  )
}

export function EntryNode({ id, data, selected }: NodeProps) {
  const d = data as StateData
  return (
    <div className={`sc-entry${selected ? ' selected' : ''}`} data-key={id} title={`statechart ${d.label}: its entry point`}>
      <Handle id="out" type="source" position={Position.Bottom} className="sc-handle" isConnectable={false} />
      <div className="sc-entry-dot" />
      <span className="sc-small-label">{d.label}</span>
    </div>
  )
}

// The middle of a node's box on the flow, and the point where the line from it to `to` leaves the box.
function centre(n: ReturnType<typeof useInternalNode>) {
  const p = n!.internals.positionAbsolute
  const w = n!.measured.width ?? 0, h = n!.measured.height ?? 0
  return { x: p.x + w / 2, y: p.y + h / 2, w, h }
}
function rim(c: { x: number; y: number; w: number; h: number }, to: { x: number; y: number }) {
  const dx = to.x - c.x, dy = to.y - c.y
  if (!dx && !dy) return { x: c.x, y: c.y }
  const k = Math.min(c.w / 2 / Math.abs(dx || 1e-9), c.h / 2 / Math.abs(dy || 1e-9))
  return { x: c.x + dx * k, y: c.y + dy * k }
}

export interface TransitionData { kind: 'entry' | 'initial' | 'transition'; trigger?: string; label?: string; offset: number; bad: boolean; [k: string]: unknown }

// A transition: a curve from rim to rim of its states, bent by its offset so parallel ones stand
// apart, with its trigger's icon at the start. The entry arrow and a composite's initial are plain.
export function TransitionEdge({ id, source, target, data, selected, markerEnd, style }: EdgeProps) {
  const d = data as TransitionData
  const a = useInternalNode(source), b = useInternalNode(target)
  if (!a || !b) return null
  const ca = centre(a), cb = centre(b)
  if (d.kind === 'initial') { // a composite's initial: a dot by the child's corner and a short dashed arrow to its edge
    const { from, to } = initialArrow({ x: cb.x - cb.w / 2, y: cb.y - cb.h / 2, w: cb.w, h: cb.h })
    return (
      <>
        <circle cx={from.x} cy={from.y} r={3.5} fill="#3b4350" />
        <BaseEdge id={id} path={`M ${from.x} ${from.y} L ${to.x} ${to.y}`} markerEnd={markerEnd} style={{ ...style, strokeDasharray: '4 3' }} />
      </>
    )
  }
  const mx = (ca.x + cb.x) / 2, my = (ca.y + cb.y) / 2
  const len = Math.hypot(cb.x - ca.x, cb.y - ca.y) || 1
  const ctl = { x: mx - ((cb.y - ca.y) / len) * d.offset, y: my + ((cb.x - ca.x) / len) * d.offset }
  const s = rim(ca, ctl), t = rim(cb, ctl)
  const path = `M ${s.x} ${s.y} Q ${ctl.x} ${ctl.y} ${t.x} ${t.y}`
  const q = (u: number) => ({ x: (1 - u) ** 2 * s.x + 2 * (1 - u) * u * ctl.x + u ** 2 * t.x, y: (1 - u) ** 2 * s.y + 2 * (1 - u) * u * ctl.y + u ** 2 * t.y })
  const icon = q(Math.min(0.5, 18 / len)), mid = q(0.5)
  // a label sits on the outer side of its curve, so parallel transitions' names do not cover each other
  const [bx, by] = [ctl.x - mx, ctl.y - my] // where the curve bulges
  const side = !d.offset ? 'translate(-50%, -50%)'
    : Math.abs(bx) >= Math.abs(by) ? (bx < 0 ? 'translate(-100%, -50%) translate(-6px, 0)' : 'translate(6px, -50%)')
      : (by < 0 ? 'translate(-50%, -100%) translate(0, -4px)' : 'translate(-50%, 4px)')
  return (
    <>
      <BaseEdge id={id} path={path} markerEnd={markerEnd} style={{ ...style, ...(selected ? { strokeWidth: 2.5 } : {}) }} interactionWidth={14} />
      {d.kind === 'transition' && (
        <EdgeLabelRenderer>
          <div className="sc-edge-icon" style={{ transform: `translate(-50%, -50%) translate(${icon.x}px, ${icon.y}px)` }}><TriggerIcon trigger={d.trigger} /></div>
          {d.label && <div className={`sc-edge-label${selected ? ' on' : ''}`} style={{ transform: `translate(${mid.x}px, ${mid.y}px) ${side}` }}>{d.label}</div>}
        </EdgeLabelRenderer>
      )}
    </>
  )
}
