import { Handle, Position, type NodeProps } from '@xyflow/react'
import type { Counts } from './layout'

export interface BlockData { type: string; label: string; counts?: Counts; [k: string]: unknown }

export function BlockNode({ data }: NodeProps) {
  const d = data as BlockData
  const c = d.counts
  return (
    <div style={{ width: 160, height: 76, boxSizing: 'border-box', padding: 6, border: '1px solid #556', borderRadius: 6, background: '#fff', fontSize: 12, overflow: 'hidden' }}>
      <Handle type="target" position={Position.Left} />
      <div style={{ color: '#667' }}>{d.type}</div>
      <div style={{ fontWeight: 600, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{d.label}</div>
      {c && (
        <div>
          {c.contents} in
          {c.blocked > 0 && `, ${c.blocked} blocked`}
          {c.busy !== undefined && `, ${c.busy}/${c.total} busy`}
          {!!c.failed && <span style={{ color: '#dc2626' }}>, {c.failed} failed</span>}
          {c.open !== undefined && (c.open ? ', open' : ', closed')}
        </div>
      )}
      <Handle type="source" position={Position.Right} />
    </div>
  )
}
