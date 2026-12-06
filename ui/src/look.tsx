// How things look: one glyph and one colour family per block type, and the few interface icons.
// Drawn here (16 by 16, one stroke weight) so the UI needs no icon package.
import type { ReactNode } from 'react'

// The colour family of a block type: the palette group it sits in.
const FAMILY: Record<string, string> = {
  Source: 'flow', Sink: 'flow', Delay: 'flow', Queue: 'flow', SelectOutput: 'flow', Move: 'flow',
  Seize: 'res', Release: 'res', Service: 'res', Pool: 'res', ResourcePool: 'res',
  Batch: 'batch', Unbatch: 'batch', Split: 'batch', Combine: 'batch',
  Hold: 'control', Wait: 'control',
}
export const family = (type: string) => FAMILY[type] ?? 'other'

const GLYPH: Record<string, ReactNode> = {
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
