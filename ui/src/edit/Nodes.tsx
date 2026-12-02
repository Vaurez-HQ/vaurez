import { useEffect } from 'react'
import { Handle, Position, useUpdateNodeInternals, type NodeProps } from '@xyflow/react'

export const NODE_W = 160
const ROW = 18
export const nodeHeight = (inputs: number, outputs: number) => Math.max(56, 30 + ROW * Math.max(inputs, outputs))

export interface BlockData { type: string; inputs: string[]; outputs: string[]; bad: boolean; [k: string]: unknown }
export interface PoolData { summary: string; bad: boolean; [k: string]: unknown }

// One handle per port, spread down the side. A port is named when its side has more than one.
function Side({ names, kind }: { names: string[]; kind: 'target' | 'source' }) {
  const left = kind === 'target'
  return names.map((name, i) => {
    const top = `${((i + 1) / (names.length + 1)) * 100}%`
    return (
      <div key={name}>
        <Handle id={name} type={kind} position={left ? Position.Left : Position.Right} style={{ top }} title={name} />
        {names.length > 1 && <span className={`port ${left ? 'in' : 'out'}`} style={{ top }}>{name}</span>}
      </div>
    )
  })
}

export function BlockNode({ id, data, selected }: NodeProps) {
  const d = data as BlockData
  const update = useUpdateNodeInternals()
  const ports = [...d.inputs, '|', ...d.outputs].join(',')
  // handles moved: React Flow must measure them again. `update` is left out of the deps on purpose:
  // it is a new function on every render, and calling it renders this node.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => update(id), [id, ports])
  return (
    <div className={`node${selected ? ' selected' : ''}${d.bad ? ' bad' : ''}`} style={{ width: NODE_W, height: nodeHeight(d.inputs.length, d.outputs.length) }}>
      <Side names={d.inputs} kind="target" />
      <div className="node-type">{d.type}</div>
      <div className="node-id">{id}</div>
      <Side names={d.outputs} kind="source" />
    </div>
  )
}

export function PoolNode({ id, data, selected }: NodeProps) {
  const d = data as PoolData
  return (
    <div className={`node pool${selected ? ' selected' : ''}${d.bad ? ' bad' : ''}`} style={{ width: NODE_W }}>
      <div className="node-type">Pool</div>
      <div className="node-id">{id}</div>
      <div className="node-type">{d.summary}</div>
    </div>
  )
}
