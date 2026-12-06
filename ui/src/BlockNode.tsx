import { Handle, Position, type NodeProps } from '@xyflow/react'
import type { Counts } from './layout'
import { TypeIcon } from './look'

export interface BlockData { type: string; label: string; counts?: Counts; [k: string]: unknown }

// A block in the replay: the editor's look, plus what is in it now. Its size is NODE_W by NODE_H of layout.ts.
export function BlockNode({ data }: NodeProps) {
  const d = data as BlockData
  const c = d.counts
  return (
    <div className="node replay">
      <Handle type="target" position={Position.Left} />
      <div className="node-head">
        <TypeIcon type={d.type} />
        <div className="node-text">
          <div className="node-type">{d.type}</div>
          <div className="node-id">{d.label}</div>
        </div>
      </div>
      {c && (
        <div className="node-counts">
          {c.contents} in
          {c.blocked > 0 && `, ${c.blocked} blocked`}
          {c.busy !== undefined && `, ${c.busy}/${c.total} busy`}
          {!!c.failed && <span className="failed">, {c.failed} failed</span>}
          {c.open !== undefined && (c.open ? ', open' : ', closed')}
        </div>
      )}
      <Handle type="source" position={Position.Right} />
    </div>
  )
}
