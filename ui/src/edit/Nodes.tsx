import { useEffect } from 'react'
import { Handle, Position, useUpdateNodeInternals, type NodeProps } from '@xyflow/react'
import { TypeIcon } from '../look'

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
