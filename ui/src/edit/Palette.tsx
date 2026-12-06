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

export function Palette({ types, about, onAdd }: { types: string[]; about: About; onAdd: (type: string) => void }) {
  const [query, setQuery] = useState('')
  const [closed, setClosed] = useState(() => load().closed)
  const fold = (g: string) => {
    const next = closed.includes(g) ? closed.filter((x) => x !== g) : [...closed, g]
    save({ ...load(), closed: next })
    setClosed(next)
  }
  const groups = filter(chips(types, about), query)
  return (
    <aside className="palette">
      <div className="search">
        <Icon name="search" />
        <input type="search" placeholder="Search blocks" aria-label="Search blocks" value={query} onChange={(e) => setQuery(e.target.value)} />
      </div>
      {groups.length === 0 && <div className="palette-none">No block matches "{query.trim()}".</div>}
      {groups.map(([group, cs]) => {
        const open = query.trim() !== '' || !closed.includes(group) // a search shows every match
        return (
          <div key={group} className="group">
            <button className="group-name" aria-expanded={open} onClick={() => fold(group)}><Icon name={open ? 'down' : 'right'} />{group}<span className="count">{cs.length}</span></button>
            {open && cs.map((c) => (
              <div key={c.type} role="button" tabIndex={0} aria-label={c.type} className={`chip${c.type === POOL ? ' pool' : ''}`} draggable title={`${c.text} Drag onto the canvas, or click.`}
                onDragStart={(e) => { e.dataTransfer.setData(DRAG_TYPE, c.type); e.dataTransfer.effectAllowed = 'copy' }} onClick={() => onAdd(c.type)}
                onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onAdd(c.type) } }}>
                <TypeIcon type={c.type} />
                <div>
                  <div className="chip-name">{c.type}</div>
                  <div className="chip-text">{c.text}</div>
                </div>
              </div>
            ))}
          </div>
        )
      })}
    </aside>
  )
}
