import { useState } from 'react'
import { Icon, TypeIcon } from '../look'
import { DRAG_TYPE } from './Canvas'
import { load, save } from './prefs'

export const POOL = 'Pool'
export interface Chip { type: string; group: string; text: string }
type About = Record<string, { group: string; text: string }>

// The catalog's types as palette chips. ResourcePool is placed as a pool, so its chip is called Pool.
export function chips(types: string[], about: About): Chip[] {
  return types.map((t) => ({ type: t === 'ResourcePool' ? POOL : t, group: about[t]?.group ?? 'Other', text: about[t]?.text ?? '' }))
}

// The chips whose name or text holds the query (any case), grouped in first-seen order.
export function filter(all: Chip[], query: string): [string, Chip[]][] {
  const q = query.trim().toLowerCase()
  const out = new Map<string, Chip[]>()
  for (const c of all) {
    if (q && !`${c.type} ${c.text}`.toLowerCase().includes(q)) continue
    out.set(c.group, [...(out.get(c.group) ?? []), c])
  }
  return [...out]
}

// The palette's sections after Process (AnyLogic's Agent, Space Markup, and Presentation palettes).
export const AGENT_CHIPS: Chip[] = [
  { type: 'Parameter', group: 'Agent', text: 'A value fixed for a run; an experiment can vary it.' },
  { type: 'Variable', group: 'Agent', text: 'A value that changes; traced ones are charted.' },
  { type: 'Function', group: 'Agent', text: 'Python with self, called by name.' },
  { type: 'Event', group: 'Agent', text: 'An action at a time, every so often, at a rate, or when restarted.' },
  { type: 'Population', group: 'Agent', text: 'Agents of one type, made and removed during a run.' },
  { type: 'Agent type', group: 'Agent', text: 'A new kind of agent, with its own canvas.' },
]
export const SPACE_CHIPS: Chip[] = [
  { type: 'Point', group: 'Space', text: 'A place that is one point on the floor.' },
  { type: 'Area', group: 'Space', text: 'A place that is a room or a zone.' },
  { type: 'Line', group: 'Space', text: 'A place where entities stand in a line.' },
  { type: 'Spot', group: 'Space', text: 'An exact standing point inside an area.' },
  { type: 'Path', group: 'Space', text: 'A way between two places that walks follow.' },
  { type: 'Wall', group: 'Space', text: 'A wall, drawn only.' },
  { type: 'Scale', group: 'Space', text: 'Sets the floor\'s unit from a known distance on its picture.' },
]
export const PRESENT_CHIPS: Chip[] = [
  { type: 'Rect', group: 'Presentation', text: 'A rectangle on the floor.' },
  { type: 'Oval', group: 'Presentation', text: 'An oval on the floor.' },
  { type: 'Text', group: 'Presentation', text: 'A label on the floor.' },
  { type: 'Stroke', group: 'Presentation', text: 'A drawn line on the floor.' },
  { type: 'Chart', group: 'Presentation', text: 'A small live chart on the floor.' },
  { type: 'Image', group: 'Presentation', text: 'The floor\'s background picture.' },
]
// AnyLogic's Statechart palette: a chart starts at its entry point; a transition is drawn between states.
export const STATECHART_CHIPS: Chip[] = [
  { type: 'Statechart', group: 'Statechart', text: 'A new statechart: its entry point and a first state.' },
  { type: 'State', group: 'Statechart', text: 'A state; dropped inside another, it is a child of it.' },
  { type: 'Transition', group: 'Statechart', text: 'Drag from one state\'s edge to another; on a picked state, a loop inside it.' },
  { type: 'Branch', group: 'Statechart', text: 'A decision that takes no time: conditions, then a default.' },
  { type: 'Final state', group: 'Statechart', text: 'Entering it ends the statechart.' },
]
// AnyLogic's Analysis palette: data elements collect numbers in the run; charts draw the trace.
export const ANALYSIS_CHIPS: Chip[] = [
  { type: 'Data Set', group: 'Data', text: 'Points (x, y): sampled every so often, or added by hand.' },
  { type: 'Statistics', group: 'Data', text: 'Values added during the run: count, mean, min, max, std.' },
  { type: 'Histogram Data', group: 'Data', text: 'Values added during the run, counted in bins.' },
  { type: 'Output', group: 'Data', text: 'One number worked out when the run ends.' },
  { type: 'Time Plot', group: 'Charts', text: 'Values over time, as lines.' },
  { type: 'Time Stack Chart', group: 'Charts', text: 'Values over time, stacked.' },
  { type: 'Plot', group: 'Charts', text: 'A Data Set\'s points, x against y.' },
  { type: 'Bar Chart', group: 'Charts', text: 'Values now, a bar each.' },
  { type: 'Stack Chart', group: 'Charts', text: 'Values now, stacked in one bar.' },
  { type: 'Pie Chart', group: 'Charts', text: 'Values now, as shares of a whole.' },
  { type: 'Histogram', group: 'Charts', text: 'Histogram Data or Statistics, counted in bins.' },
]
// What an agent type's canvas takes; everything else belongs on Main's (charts are Main's only).
export const ON_AGENT = new Set(['Parameter', 'Variable', 'Function', 'Event', 'Agent type', ...STATECHART_CHIPS.map((c) => c.type),
  'Data Set', 'Statistics', 'Histogram Data', 'Output'])

// `agentTab`: an agent type's canvas is showing, so only its kinds of element can be placed.
export function Palette({ types, about, onAdd, agentTab }: { types: string[]; about: About; onAdd: (type: string) => void; agentTab: boolean }) {
  const [query, setQuery] = useState('')
  const [closed, setClosed] = useState(() => load().closed)
  const fold = (g: string) => {
    const next = closed.includes(g) ? closed.filter((x) => x !== g) : [...closed, g]
    save({ ...load(), closed: next })
    setClosed(next)
  }
  const searching = query.trim() !== ''
  const sections: [string, [string, Chip[]][]][] = [
    ['Process', filter(chips(types, about), query)],
    ...([['Agent', AGENT_CHIPS], ['Statechart', STATECHART_CHIPS], ['Analysis', ANALYSIS_CHIPS], ['Space', SPACE_CHIPS], ['Presentation', PRESENT_CHIPS]] as const)
      .map(([name, cs]): [string, [string, Chip[]][]] => [name, filter(cs, query)]),
  ].filter(([, groups]) => groups.length > 0) as [string, [string, Chip[]][]][]
  const chip = (c: Chip) => {
    const off = agentTab && !ON_AGENT.has(c.type)
    return (
      <div key={c.type} role="button" tabIndex={0} aria-label={c.type} aria-disabled={off || undefined} className={`chip${c.type === POOL ? ' pool' : ''}${off ? ' off' : ''}`}
        draggable={!off} title={off ? `${c.type}: on Main's canvas only` : `${c.text} Drag onto the canvas, or click.`}
        onDragStart={(e) => { e.dataTransfer.setData(DRAG_TYPE, c.type); e.dataTransfer.effectAllowed = 'copy' }} onClick={() => { if (!off) onAdd(c.type) }}
        onKeyDown={(e) => { if (!off && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); onAdd(c.type) } }}>
        <TypeIcon type={c.type} />
        <div>
          <div className="chip-name">{c.type}</div>
          <div className="chip-text">{c.text}</div>
        </div>
      </div>
    )
  }
  return (
    <div className="palette-body">
      <div className="search">
        <Icon name="search" />
        <input type="search" placeholder="Search" aria-label="Search blocks" value={query} onChange={(e) => setQuery(e.target.value)} />
      </div>
      {sections.length === 0 && <div className="palette-none">Nothing matches "{query.trim()}".</div>}
      {sections.map(([section, groups]) => {
        const open = searching || !closed.includes(section) // a search shows every match
        const n = groups.reduce((s, [, cs]) => s + cs.length, 0)
        return (
          <div key={section} className="group section">
            <button className="group-name" aria-expanded={open} onClick={() => fold(section)}><Icon name={open ? 'down' : 'right'} />{section}<span className="count">{n}</span></button>
            {open && groups.map(([group, cs]) => (
              <div key={group}>
                {(section === 'Process' || section === 'Analysis') && <div className="subgroup">{group}</div>}
                {cs.map(chip)}
              </div>
            ))}
          </div>
        )
      })}
    </div>
  )
}
