// The Model tree: Main first, then each agent type; inside, one group per kind of element, shown
// only when it has members. A row's key is the selection key the canvas and the panel use.
import { useState } from 'react'
import { Icon, TypeIcon } from '../look'
import { blocks, pools, type Doc } from './doc'
import { agentTypes, AGENT_LISTS, DATA_LABEL, elementKey, list, MAIN_LISTS, type List, type Owner } from './elements'
import { spaceOf } from './space'
import { chartKey, charts, stateKey, states, transitionKey, transitions } from './statecharts'
import { MODES, type Mode } from './experiments'
import { CHART_LABEL, plotKey, plots } from './analysis'

// The tree's own rows: a # keeps them apart from block ids, which are Python identifiers.
export const SPACE_ROW = '#space', MAIN_ROW = '#main', EXPERIMENTS_ROW = '#experiments'
// An experiment's row: its name is a file name, so it may hold anything but a slash.
export const expKey = (name: string) => `#exp/${name}`
export const expName = (key: string) => (key.startsWith('#exp/') ? key.slice(5) : null)
export interface ExpRow { name: string; mode: string | null; result: boolean }

export const LIST_TITLE: Record<List, string> = { params: 'Parameters', vars: 'Variables', functions: 'Functions', events: 'Events', populations: 'Populations', data: 'Data' }
export const LIST_TYPE: Record<List, string> = { params: 'Parameter', vars: 'Variable', functions: 'Function', events: 'Event', populations: 'Population', data: 'Data' }
// A data element shows its kind (Data Set, Statistics, Histogram Data, Output).
export const typeOf = (l: List, e: Record<string, any>) => (l === 'data' ? DATA_LABEL[e.kind] ?? 'Data' : LIST_TYPE[l])

export interface Row { key: string; label: string; type: string; depth?: number }
const KIND_TYPE: Record<string, string> = { state: 'State', branch: 'Branch', final: 'Final state' }

// An owner's statecharts: each chart, then its states and transitions one step in.
function chartRows(doc: Doc, owner: Owner): Row[] {
  return charts(doc, owner).flatMap((c) => [
    { key: chartKey(owner, c.name), label: c.name, type: 'Statechart' },
    ...states(c).map((s) => ({ key: stateKey(owner, c.name, s.name), label: s.name, type: KIND_TYPE[s.kind ?? 'state'] ?? 'State', depth: 3 })),
    ...transitions(c).map((t, i) => ({ key: transitionKey(owner, c.name, t, i), label: typeof t.name === 'string' ? t.name : `${t.from} to ${t.to}`, type: 'Transition', depth: 3 })),
  ])
}
export interface Group { title: string; rows: Row[]; menu?: string } // menu: the group has its own right-click menu
export interface Branch { owner: Owner; title: string; key: string; groups: Group[] }

// The tree as data, so it can be tested without a screen.
// `exps`: the model's experiments, once known; their group shows even empty, so New has a place.
export function tree(doc: Doc, exps?: ExpRow[]): Branch[] {
  const els = (owner: Owner, lists: List[]): Group[] => lists.map((l) => ({
    title: LIST_TITLE[l], rows: list(doc, owner, l).map((e) => ({ key: elementKey(owner, l, e.name), label: e.name, type: typeOf(l, e) })),
  }))
  const sp = spaceOf(doc)
  const main: Group[] = [
    { title: 'Blocks', rows: blocks(doc).map((b) => ({ key: b.id, label: b.id, type: b.type ?? '?' })) },
    { title: 'Pools', rows: pools(doc).map((p) => ({ key: p.id, label: p.id, type: 'Pool' })) },
    ...els(null, MAIN_LISTS),
    { title: 'Statecharts', rows: chartRows(doc, null) },
    { title: 'Charts', rows: plots(doc).filter((c) => typeof c.name === 'string').map((c) => ({ key: plotKey(c.name), label: c.name, type: CHART_LABEL[c.kind] ?? 'Chart' })) },
    { title: 'Space', rows: sp ? [{ key: SPACE_ROW, label: `floor: ${sp.places.length} places, ${(sp.paths ?? []).length} paths`, type: 'Floor' }] : [] },
  ]
  const experiments: Group[] = exps ? [{ title: 'Experiments', menu: EXPERIMENTS_ROW,
    rows: exps.map((e) => ({ key: expKey(e.name), label: e.name, type: MODES[e.mode as Mode] ?? 'Experiment' })) }] : []
  return [
    { owner: null, title: 'Main', key: MAIN_ROW, groups: [...main.filter((g) => g.rows.length), ...experiments] },
    ...agentTypes(doc).map((a) => ({ owner: a.name, title: a.name, key: `agents.${a.name}`,
      groups: [...els(a.name, AGENT_LISTS), { title: 'Statecharts', rows: chartRows(doc, a.name) }].filter((g) => g.rows.length) })),
  ]
}

interface Props {
  doc: Doc
  exps?: ExpRow[]
  selected: string | null
  onSelect: (key: string, owner: Owner) => void
  onMenu: (at: { x: number; y: number; key: string; owner: Owner }) => void
}

export function Tree({ doc, exps, selected, onSelect, onMenu }: Props) {
  const [shut, setShut] = useState<string[]>([])
  const toggle = (k: string) => setShut((s) => (s.includes(k) ? s.filter((x) => x !== k) : [...s, k]))
  const row = (r: Row, owner: Owner, depth: number) => (
    <div key={r.key} role="treeitem" aria-selected={selected === r.key} className={`tree-row${selected === r.key ? ' on' : ''}`} style={{ paddingLeft: 8 + depth * 14 }}
      onClick={() => onSelect(r.key, owner)} onContextMenu={(e) => { e.preventDefault(); onSelect(r.key, owner); onMenu({ x: e.clientX, y: e.clientY, key: r.key, owner }) }}>
      <TypeIcon type={r.type} /><span>{r.label}</span>
    </div>
  )
  return (
    <div className="tree" role="tree" aria-label="Model">
      {tree(doc, exps).map((b) => (
        <div key={b.key}>
          <div role="treeitem" aria-selected={selected === b.key} aria-expanded={!shut.includes(b.key)} className={`tree-row branch${selected === b.key ? ' on' : ''}`}
            onClick={() => onSelect(b.key, b.owner)}
            onContextMenu={(e) => { if (b.owner === null) return; e.preventDefault(); onSelect(b.key, b.owner); onMenu({ x: e.clientX, y: e.clientY, key: b.key, owner: b.owner }) }}>
            <button className="ghost fold" aria-label={`fold ${b.title}`} onClick={(e) => { e.stopPropagation(); toggle(b.key) }}><Icon name={shut.includes(b.key) ? 'right' : 'down'} /></button>
            <TypeIcon type={b.owner === null ? 'Floor' : 'Agent type'} /><b>{b.title}</b>
          </div>
          {!shut.includes(b.key) && b.groups.map((g) => {
            const gk = `${b.key}/${g.title}`
            return (
              <div key={gk}>
                <div className="tree-row group-row" style={{ paddingLeft: 22 }} onClick={() => toggle(gk)}
                  onContextMenu={g.menu ? (e) => { e.preventDefault(); onMenu({ x: e.clientX, y: e.clientY, key: g.menu!, owner: b.owner }) } : undefined}>
                  <Icon name={shut.includes(gk) ? 'right' : 'down'} /><span>{g.title}</span><span className="count">{g.rows.length}</span>
                </div>
                {!shut.includes(gk) && g.rows.map((r) => row(r, b.owner, r.depth ?? 2))}
              </div>
            )
          })}
        </div>
      ))}
    </div>
  )
}
