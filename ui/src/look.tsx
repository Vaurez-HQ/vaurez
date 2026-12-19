// How things look: one glyph and one colour family per block type, and the few interface icons.
// Drawn here (16 by 16, one stroke weight) so the UI needs no icon package.
import type { ReactNode } from 'react'

// The colour family of a block type: the palette group it sits in.
const FAMILY: Record<string, string> = {
  Source: 'flow', Sink: 'flow', Delay: 'flow', Queue: 'flow', SelectOutput: 'flow', Move: 'flow',
  Seize: 'res', Release: 'res', Service: 'res', Pool: 'res', ResourcePool: 'res',
  Batch: 'batch', Unbatch: 'batch', Split: 'batch', Combine: 'batch',
  Hold: 'control', Wait: 'control',
  Parameter: 'agent', Variable: 'agent', Function: 'agent', Event: 'agent', Population: 'agent', 'Agent type': 'agent',
  'Parameter Variation': 'other', 'Monte Carlo': 'other', 'Sensitivity Analysis': 'other', Experiment: 'other',
  Statechart: 'agent', State: 'agent', Transition: 'agent', Branch: 'agent', 'Final state': 'agent',
  Point: 'space', Area: 'space', Line: 'space', Spot: 'space', Path: 'space', Wall: 'space', Scale: 'space', Floor: 'space',
  Rect: 'present', Oval: 'present', Text: 'present', Stroke: 'present', Chart: 'present', Image: 'present',
  'Data Set': 'analysis', Statistics: 'analysis', 'Histogram Data': 'analysis', Output: 'analysis', Data: 'analysis',
  'Time Plot': 'analysis', 'Time Stack Chart': 'analysis', Plot: 'analysis', 'Bar Chart': 'analysis', 'Stack Chart': 'analysis',
  'Pie Chart': 'analysis', Histogram: 'analysis',
}
export const family = (type: string) => FAMILY[type] ?? 'other'

const GLYPH: Record<string, ReactNode> = {
  'Data Set': <><circle cx="4" cy="11" r="1" fill="currentColor" stroke="none" /><circle cx="7" cy="8" r="1" fill="currentColor" stroke="none" /><circle cx="10" cy="9" r="1" fill="currentColor" stroke="none" /><circle cx="13" cy="4.5" r="1" fill="currentColor" stroke="none" /><path d="M2 2.5v11h12" /></>,
  Statistics: <path d="M3 13.5h10M8 3v10M5 5h6M5 11h6" />,
  'Histogram Data': <path d="M2.5 13.5h11M4 13.5v-4h2.5v4M6.5 13.5v-8H9v8M9 13.5v-6h2.5v6" />,
  Output: <><rect x="2.5" y="3.5" width="11" height="9" rx="1.5" /><path d="M5 8h6M8.5 5.5 11 8l-2.5 2.5" /></>,
  Data: <path d="M3 4h10M3 8h10M3 12h6" />,
  'Time Plot': <path d="M2.5 13.5h11M2.5 2.5v11M4 11l3-4 2.5 2.5L13 4.5" />,
  'Time Stack Chart': <path d="M2.5 13.5h11M2.5 2.5v11M2.5 10l4-2 3 1 4-3M2.5 7l4-3 3 1.5 4-2" />,
  Plot: <><path d="M2.5 13.5h11M2.5 2.5v11" /><circle cx="6" cy="9" r="1" fill="currentColor" stroke="none" /><circle cx="9" cy="6" r="1" fill="currentColor" stroke="none" /><circle cx="12" cy="8" r="1" fill="currentColor" stroke="none" /></>,
  'Bar Chart': <path d="M2.5 13.5h11M4 13.5V8h2v5.5M7.5 13.5V4h2v9.5M11 13.5V6.5h2v7" />,
  'Stack Chart': <><rect x="6" y="2.5" width="4" height="11" /><path d="M6 6.5h4M6 10h4" /></>,
  'Pie Chart': <><circle cx="8" cy="8" r="5.5" /><path d="M8 2.5V8l4.5 3" /></>,
  Histogram: <path d="M2.5 13.5h11M3.5 13.5v-3h3v3M6.5 13.5V5h3v8.5M9.5 13.5V8h3v5.5" />,
  Source: <><circle cx="3.5" cy="8" r="1.6" fill="currentColor" stroke="none" /><path d="M6.5 8h7M10.5 5l3 3-3 3" /></>,
  Sink: <path d="M2 8h7.5M6.5 5l3 3-3 3M13 3.5v9" />,
  Delay: <><circle cx="8" cy="8" r="5.5" /><path d="M8 5v3.2l2 1.3" /></>,
  Move: <><path d="M2.5 12.5c1.5-5.5 5-2.5 7.5-7.5" strokeDasharray="1.8 2.2" /><path d="M7.8 4.2h3.4v3.4" /></>,
  Queue: <><rect x="2" y="5.5" width="3" height="5" rx="0.8" /><rect x="6.5" y="5.5" width="3" height="5" rx="0.8" /><rect x="11" y="5.5" width="3" height="5" rx="0.8" /></>,
  SelectOutput: <path d="M2 8h3.5M5.5 8c3 0 3-4 6-4h2.5M5.5 8c3 0 3 4 6 4h2.5" />,
  Seize: <path d="M8 2.5v6M5.5 6 8 8.5 10.5 6M3 10.5V13h10v-2.5" />,
  Release: <path d="M8 8.5v-6M5.5 5 8 2.5 10.5 5M3 10.5V13h10v-2.5" />,
  Service: <><circle cx="8" cy="8" r="2.4" /><path d="M8 2v2M8 12v2M2 8h2M12 8h2M3.8 3.8l1.4 1.4M10.8 10.8l1.4 1.4M3.8 12.2l1.4-1.4M10.8 5.2l1.4-1.4" /></>,
  Pool: <><circle cx="5" cy="5.5" r="2" /><circle cx="11" cy="5.5" r="2" /><circle cx="8" cy="11" r="2" /></>,
  Batch: <path d="M2.5 5.5 8 2.5l5.5 3v5L8 13.5l-5.5-3zM2.5 5.5 8 8.5l5.5-3M8 8.5v5" />,
  Unbatch: <><rect x="2.5" y="2.5" width="4" height="4" rx="0.8" /><rect x="9.5" y="2.5" width="4" height="4" rx="0.8" /><rect x="6" y="9.5" width="4" height="4" rx="0.8" /></>,
  Split: <><rect x="2.5" y="5.5" width="7" height="8" rx="1.4" /><path d="M6 5.5v-2a1 1 0 0 1 1-1h5.5a1 1 0 0 1 1 1V10a1 1 0 0 1-1 1h-3" /></>,
  Combine: <path d="M2 4h2c3 0 3 4 6 4h4M2 12h2c3 0 3-4 6-4M11.5 5.5 14 8l-2.5 2.5" />,
  Hold: <path d="M5.5 3.5v9M10.5 3.5v9" />,
  Wait: <path d="M4.5 2.5h7L8 8l3.5 5.5h-7L8 8z" />,
  Custom: <path d="M6 4 2.5 8 6 12M10 4l3.5 4L10 12" />,
}
// The agent layer's elements, and the floor's tools (agent layer, stage 3).
Object.assign(GLYPH, {
  Parameter: <path d="M5 13V3h3.5a2.8 2.8 0 0 1 0 5.6H5" />,
  Variable: <path d="M3.5 3.5 8 12.5l4.5-9" />,
  Function: <path d="M10.5 3c-2-.5-3 .5-3.3 2.5L6 13M4.5 7h5" />,
  Event: <path d="M9 2 4 9h4l-1 5 5-7H8z" />,
  Population: <><circle cx="5" cy="5" r="1.8" /><circle cx="11" cy="5" r="1.8" /><path d="M2 13c0-2 1.4-3.5 3-3.5s3 1.5 3 3.5M8 13c0-2 1.4-3.5 3-3.5s3 1.5 3 3.5" /></>,
  'Agent type': <><circle cx="8" cy="4.5" r="2.2" /><path d="M3.5 14c0-3 2-5 4.5-5s4.5 2 4.5 5" /></>,
  Statechart: <><circle cx="3" cy="3" r="1.4" fill="currentColor" stroke="none" /><path d="M3 4.5v3.5h2" /><rect x="5.5" y="6" width="8.5" height="5" rx="2" /></>,
  State: <rect x="2" y="4.5" width="12" height="7" rx="2.5" />,
  Transition: <path d="M2.5 12.5c3-7 7-8 11-8M10.5 2.5l3 2-2.5 2.6" />,
  Branch: <path d="M8 2.5 13.5 8 8 13.5 2.5 8z" />,
  'Final state': <><circle cx="8" cy="8" r="5.5" /><circle cx="8" cy="8" r="2.8" fill="currentColor" stroke="none" /></>,
  Point: <><circle cx="8" cy="8" r="2.2" fill="currentColor" stroke="none" /><circle cx="8" cy="8" r="5" /></>,
  Area: <rect x="2.5" y="3.5" width="11" height="9" rx="1" strokeDasharray="2 1.6" />,
  Line: <><path d="M2.5 12.5 13.5 3.5" /><circle cx="5" cy="10.5" r="1" fill="currentColor" stroke="none" /><circle cx="8" cy="8" r="1" fill="currentColor" stroke="none" /><circle cx="11" cy="5.5" r="1" fill="currentColor" stroke="none" /></>,
  Spot: <><rect x="2.5" y="2.5" width="11" height="11" rx="1" /><circle cx="6" cy="6" r="1.2" fill="currentColor" stroke="none" /><circle cx="10" cy="10" r="1.2" fill="currentColor" stroke="none" /></>,
  Path: <><circle cx="3" cy="12" r="1.5" /><circle cx="13" cy="4" r="1.5" /><path d="M4.3 11 7 8.5h2L11.7 5" /></>,
  Wall: <path d="M2.5 3.5h11v9h-11zM2.5 8h11M6 3.5V8M10 8v4.5" />,
  Scale: <path d="M2 10.5h12M3.5 8.5v4M12.5 8.5v4M6.5 10V9M9.5 10V9M5 6h6M9 4l2 2-2 2M7 4 5 6l2 2" />,
  Floor: <path d="M2 11 8 14l6-3-6-3zM2 7l6 3 6-3-6-3z" />,
  Rect: <rect x="2.5" y="4" width="11" height="8" rx="1" />,
  Oval: <ellipse cx="8" cy="8" rx="5.5" ry="4" />,
  Text: <path d="M3.5 4V3h9v1M8 3v10M6 13h4" />,
  Stroke: <path d="M2.5 11c2-5 4 1 6-3s3-3 5-4" />,
  Chart: <path d="M2.5 13.5h11M4 11l3-4 2.5 2.5L13 4.5" />,
  Image: <><rect x="2.5" y="3" width="11" height="10" rx="1" /><path d="m2.5 11 3.5-3.5 3 3 1.5-1.5 3 3" /><circle cx="10.5" cy="6" r="1" /></>,
})
// Experiments, one glyph per mode (Phase 9).
Object.assign(GLYPH, {
  'Parameter Variation': <path d="M2.5 13.5h11M4 11V8M7 11V5.5M10 11V7M13 11V3.5" />,
  'Monte Carlo': <path d="M2.5 13.5h11M3.5 13.5v-3h2v-5h2v-3h2v5h2v3h2v3" />,
  'Sensitivity Analysis': <path d="M8 2.5v11M4 4h8M5.5 7h5M3 10h10M6.5 13h3" />,
  Experiment: <path d="M6 2.5h4M7 2.5v4L3.5 12.5a1 1 0 0 0 .9 1.5h7.2a1 1 0 0 0 .9-1.5L9 6.5v-4" />,
})
GLYPH.ResourcePool = GLYPH.Pool
const UNKNOWN = <rect x="3" y="3" width="10" height="10" rx="2" />

const ICON: Record<string, ReactNode> = {
  play: <path d="M5 3.2v9.6L12.5 8z" fill="currentColor" />,
  pause: <path d="M5.5 3.5v9M10.5 3.5v9" strokeWidth="2.2" />,
  undo: <path d="M6 3.5 3 6.5l3 3M3 6.5h6a3.5 3.5 0 0 1 0 7H7" />,
  redo: <path d="m10 3.5 3 3-3 3M13 6.5H7a3.5 3.5 0 0 0 0 7h2" />,
  search: <><circle cx="7" cy="7" r="4" /><path d="m10 10 3.5 3.5" /></>,
  down: <path d="m4 6 4 4 4-4" />,
  right: <path d="m6 4 4 4-4 4" />,
  plus: <path d="M8 3v10M3 8h10" />,
  check: <path d="m3.5 8.5 3 3 6-7" />,
  alert: <><path d="M8 2.5 14 13H2z" /><path d="M8 6.5v3M8 11.2v.1" /></>,
  file: <><path d="M4 2.5h5l3 3v8H4z" /><path d="M9 2.5v3h3" /></>,
  model: <><rect x="2" y="6" width="4" height="4" rx="1" /><rect x="10" y="2.5" width="4" height="4" rx="1" /><rect x="10" y="9.5" width="4" height="4" rx="1" /><path d="M6 8h2M8 4.5v7M8 4.5h2M8 11.5h2" /></>,
  x: <path d="m4 4 8 8M12 4l-8 8" />,
}

const Svg = ({ children }: { children: ReactNode }) => (
  <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>
)

export const Icon = ({ name }: { name: keyof typeof ICON }) => <Svg>{ICON[name]}</Svg>

// A block type's glyph on a tile in its family's colour.
export function TypeIcon({ type }: { type: string }) {
  return <span className={`tile f-${family(type)}`}><Svg>{GLYPH[type] ?? UNKNOWN}</Svg></span>
}
