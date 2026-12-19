// Properties: what is picked, in sections that fold and remember it. The header reads `name - Kind`.
// Nothing picked: the agent type's own properties (for Main, the model's settings).
import { useEffect, useState, type ReactNode } from 'react'
import { TypeIcon } from '../look'
import type { Catalog, Check } from './api'
import { codeMentions, find, isCode, isPool, rename, setField, setTop, target, type Doc } from './doc'
import { agentTypes, DATA_LABEL, list, nameTaken, parseKey, renameAgentType, renameElement, setAgentType, setElement, setTrigger, TRIGGER_KEYS, typeTaken, type List, type Owner } from './elements'
import { Field } from './Fields'
import { addSeries, CHART_LABEL, moveSeries, parsePlotKey, plotKey, plots, plotTaken, removeSeries, renamePlot, setPlot, setSeries, sources, TIME_KINDS } from './analysis'
import { LIST_TYPE } from './Tree'
import { asEntities, codeLines, codeText } from './values'
import { asNumber, Entities, Json, Text } from './Widgets'
import { chartNameTaken, charts, parseChartKey, renameChart, renameState, setChart, setState, setTransition, setTransitionTrigger, states, stateKey, transitionIndex, transitionKey, transitions, TRIGGERS, type ChartRef } from './statecharts'

const ID = /^[A-Za-z_][A-Za-z0-9_]*$/
const SECTIONS = 'vz-panel-sections' // which sections are folded, by title, in this browser

interface Props { doc: Doc; check: Check; catalog: Catalog & { elements?: Record<string, { name: string; kind: string; options: string[] }[]> }; selected: string | null; owner: Owner; onChange: (doc: Doc) => void; onSelect: (id: string | null) => void }

export function Panel(props: Props) {
  const { doc, selected, owner } = props
  const sc = selected ? parseChartKey(selected) : null
  const el = selected && !sc ? parseKey(selected) : null
  const chart = sc ? charts(doc, sc.owner).find((c) => c.name === sc.chart) : undefined
  const pl = selected ? parsePlotKey(selected) : null
  let body: ReactNode = <ModelPanel {...props} />
  if (pl && plots(doc).some((c) => c.name === pl.name)) body = <PlotPanel {...props} name={pl.name} />
  else if (sc && chart) body = <ChartPanel {...props} at={sc} />
  else if (selected && find(doc, selected)) body = <ItemPanel {...props} id={selected} />
  else if (el && 'list' in el && el.list === 'data' && list(doc, el.owner, 'data').some((e) => e.name === el.name)) body = <DataPanel {...props} at={el} />
  else if (el && 'list' in el && list(doc, el.owner, el.list).some((e) => e.name === el.name)) body = <ElementPanel {...props} at={el} />
  else if (el && 'agent' in el && agentTypes(doc).some((a) => a.name === el.agent)) body = <AgentPanel {...props} name={el.agent} />
  else if (!selected && owner !== null && agentTypes(doc).some((a) => a.name === owner)) body = <AgentPanel {...props} name={owner} />
  return <aside className="panel" aria-label="Properties">{body}</aside>
}

// A section that folds, and stays as the user left it (per title, across elements and reloads).
function Section({ title, children, shut = false }: { title: string; children: ReactNode; shut?: boolean }) {
  const read = (): Record<string, boolean> => { try { return JSON.parse(localStorage.getItem(SECTIONS) ?? '{}') } catch { return {} } }
  const [open, setOpen] = useState(() => read()[title] ?? !shut)
  return (
    <details className="section" open={open} onToggle={(e) => {
      const now = (e.currentTarget as HTMLDetailsElement).open
      setOpen(now)
      try { localStorage.setItem(SECTIONS, JSON.stringify({ ...read(), [title]: now })) } catch { /* storage off: it just does not remember */ }
    }}>
      <summary>{title}</summary>
      {children}
    </details>
  )
}

function Head({ name, kind, icon, text }: { name: string; kind: string; icon: string; text?: string }) {
  return (
    <div className="panel-head">
      <TypeIcon type={icon} />
      <div>
        <h3>{name} - {kind}</h3>
        {text && <div className="muted small">{text}</div>}
      </div>
    </div>
  )
}

function Row({ label, children, problems = [] }: { label: string; children: ReactNode; problems?: string[] }) {
  return (
    <div className="field">
      <div className="field-name"><span>{label}</span></div>
      {children}
      {problems.map((m, i) => <div key={i} className="field-error">{m}</div>)}
    </div>
  )
}

function ItemPanel({ doc, check, catalog, selected, onChange, onSelect, id }: Props & { id: string }) {
  void selected
  const item = find(doc, id)!
  const pool = isPool(doc, id)
  const type = pool ? 'ResourcePool' : item.type ?? ''
  const fields = catalog.types[type] ?? []
  const [note, setNote] = useState<string | null>(null)
  useEffect(() => setNote(null), [id])

  // This node's problems: by field for the fields shown, the rest (a port not connected) at the top.
  const byField: Record<string, string[]> = {}
  const general: string[] = []
  for (const p of check.problems) {
    const t = target(doc, p.where)
    if (t.node !== id) continue
    if (t.field && fields.some((f) => f.name === t.field)) (byField[t.field] ??= []).push(p.message)
    else general.push(t.field ? `${t.field}: ${p.message}` : p.message)
  }

  const setId = (text: string) => {
    const next = text.trim()
    if (!ID.test(next)) throw new Error('letters, digits, and _ only, not starting with a digit')
    if (find(doc, next)) throw new Error(`${next} is taken`)
    const renamed = rename(doc, id, next)
    onChange(renamed)
    onSelect(next)
    // set after the selection effect above has cleared the old note
    setTimeout(() => setNote(codeMentions(renamed, id) ? `Code still says ${id}. Rename does not change code.` : null))
  }
  const row = (f: (typeof fields)[number]) => (
    <Field key={f.name} spec={f} value={item[f.name]} ctx={{ catalog, doc, ports: check.ports, self: id }} problems={byField[f.name] ?? []} set={(v) => onChange(setField(doc, id, f.name, v))} />
  )
  const shared = fields.filter((f) => f.shared)
  return (
    <>
      <Head name={id} kind={pool ? 'Pool' : type || 'Block'} icon={pool ? 'Pool' : type} text={catalog.about[type]?.text} />
      <Section title="General">
        <div className="field">
          <div className="field-name"><span>id</span></div>
          <Text mono value={id} onCommit={setId} label="id" />
          {note && <div className="field-note">{note}</div>}
        </div>
        {general.map((m, i) => <div key={i} className="field-error">{m}</div>)}
        {fields.filter((f) => !f.shared).map(row)}
      </Section>
      {shared.length > 0 && <Section title="Advanced" shut={!shared.some((f) => f.name in item)}>{shared.map(row)}</Section>}
    </>
  )
}

// What a field of an element holds, as text, and back. A value is JSON (a bare word is a string);
// code is {"code": ...}, shown with its Python box ticked.
const show = (v: unknown): string => (v === undefined ? '' : isCode(v) ? v.code : typeof v === 'string' ? v : JSON.stringify(v))
function fromText(text: string, code: boolean, number: boolean): unknown {
  if (text.trim() === '') return undefined
  if (code) return { code: text }
  if (number) {
    const n = asNumber(text)
    if (n === undefined) throw new Error('a number, or tick Python')
    return n
  }
  try { return JSON.parse(text) } catch { return text }
}

function ValueField({ label, value, set, number = false, problems }: { label: string; value: unknown; set: (v: unknown) => void; number?: boolean; problems: string[] }) {
  const code = isCode(value)
  return (
    <Row label={label} problems={problems}>
      <div className="value-row">
        <Text mono value={show(value)} label={label} parse={(t) => fromText(t, code, number)} onCommit={set} placeholder={number ? 'a number' : 'a value: 1, "text", true, [1, 2]'} />
        <label className="small"><input type="checkbox" checked={code} aria-label={`${label} is Python`} onChange={(e) => set(e.target.checked ? { code: show(value) || '0' } : fromText(show(value), false, number) ?? (number ? 0 : undefined))} /> Python</label>
      </div>
    </Row>
  )
}

// Python with `self`: a string, or lines when it has more than one, as model files write it.
const bodyValue = (t: string): string | string[] | undefined => (t.trim() === '' ? undefined : t.includes('\n') ? t.split('\n') : t)
const BODY_HINT: Record<string, string> = {
  body: 'Python with self (and the arguments); return a value if it gives one',
  action: 'Python with self: what happens when it fires',
  on_startup: 'Python with self: after the agent is made',
  on_arrival: 'Python with self: when a move_to ends',
  on_destroy: 'Python with self: before the agent is removed',
  on_message: 'Python with self, msg, and sender: every message, after the statecharts have seen it',
}

function ElementPanel({ doc, check, catalog, onChange, onSelect, at }: Props & { at: { owner: Owner; list: List; name: string } }) {
  const { owner, list: l, name } = at
  const e = list(doc, owner, l).find((x) => x.name === name)!
  const kind = { params: 'param', vars: 'var', functions: 'function', events: 'event', populations: 'population', data: 'data' }[l]
  const fields = (catalog.elements?.[kind] ?? []).filter((f) => !['name', 'x', 'y'].includes(f.name))
  const prefix = owner === null ? `${l}.${name}` : `agents.${owner}.${l}.${name}`
  const problems = (key: string) => check.problems.filter((p) => p.where === `${prefix}.${key}`).map((p) => p.message)
  const own = check.problems.filter((p) => p.where === prefix || p.where === `${prefix}.name`).map((p) => p.message)
  const set = (key: string, v: unknown) => onChange(setElement(doc, owner, l, name, key, v))
  const setName = (text: string) => {
    const next = text.trim()
    if (!ID.test(next)) throw new Error('letters, digits, and _ only, not starting with a digit')
    if (next !== name && nameTaken(doc, owner, next)) throw new Error(`${next} is taken`)
    onChange(renameElement(doc, owner, l, name, next))
    onSelect(owner === null ? `${l}.${next}` : `agents.${owner}.${l}.${next}`)
  }
  const trigger = l === 'events' ? (typeof e.trigger === 'string' ? e.trigger : 'manual') : ''
  const field = (f: { name: string; kind: string; options: string[] }) => {
    const v = e[f.name]
    if (f.kind === 'value') return <ValueField key={f.name} label={f.name} value={v} set={(x) => set(f.name, x)} problems={problems(f.name)} />
    if (f.kind === 'delay' || f.kind === 'interval') {
      if (!TRIGGER_KEYS[trigger]?.includes(f.name)) return null
      return <ValueField key={f.name} label={f.name} value={v} number set={(x) => set(f.name, x)} problems={problems(f.name)} />
    }
    if (f.kind === 'body') return <Row key={f.name} label={f.name} problems={problems(f.name)}><Text mono lines={4} label={f.name} value={codeText(v) ?? ''} parse={bodyValue} onCommit={(x) => set(f.name, x)} placeholder={BODY_HINT[f.name]} /></Row>
    if (f.kind === 'args') return <Row key={f.name} label="arguments" problems={problems(f.name)}><Text mono label="arguments" value={typeof v === 'string' ? v : ''} parse={(t) => t.trim() || undefined} onCommit={(x) => set(f.name, x)} placeholder="none; or a, b" /></Row>
    if (f.kind === 'choice') {
      return (
        <Row key={f.name} label={f.name} problems={problems(f.name)}>
          <select aria-label={f.name} value={trigger} onChange={(ev) => onChange(setTrigger(doc, owner, name, ev.target.value))}>{f.options.map((o) => <option key={o}>{o}</option>)}</select>
        </Row>
      )
    }
    if (f.kind === 'agent') {
      return (
        <Row key={f.name} label="agent type" problems={problems(f.name)}>
          <select aria-label="agent type" value={typeof v === 'string' ? v : ''} onChange={(ev) => set(f.name, ev.target.value || undefined)}>
            <option value="">(none)</option>
            {agentTypes(doc).map((a) => <option key={a.name}>{a.name}</option>)}
          </select>
        </Row>
      )
    }
    if (f.kind === 'int') return <Row key={f.name} label={f.name} problems={problems(f.name)}><Text number label={f.name} value={typeof v === 'number' ? String(v) : ''} parse={asNumber} onCommit={(x) => set(f.name, x)} placeholder="default: 0" /></Row>
    if (f.kind === 'flag') return <Row key={f.name} label={f.name} problems={problems(f.name)}><label className="small"><input type="checkbox" aria-label={f.name} checked={v !== false} onChange={(ev) => set(f.name, ev.target.checked ? undefined : false)} /> each change is a trace row</label></Row>
    if (f.kind === 'init') return <Row key={f.name} label="start values" problems={problems(f.name)}><Json value={v} set={(x) => set(f.name, x)} placeholder='{"speed": 1.3, "at": "door"}' /></Row>
    return null
  }
  const by = (names: string[]) => fields.filter((f) => names.includes(f.name)).map(field)
  return (
    <>
      <Head name={name} kind={LIST_TYPE[l]} icon={LIST_TYPE[l]} text={owner === null ? 'of Main' : `of agent type ${owner}`} />
      <Section title="General">
        <Row label="name" problems={own}><Text mono label="name" value={name} onCommit={setName} /></Row>
        {by(['default', 'initial', 'args', 'agent', 'size'])}
      </Section>
      {l === 'events' && <Section title="Trigger">{by(['trigger', 'at', 'first', 'every', 'rate'])}</Section>}
      {(l === 'events' || l === 'functions') && <Section title="Action">{by(['action', 'body'])}</Section>}
      {(l === 'vars' || l === 'populations') && <Section title="Advanced" shut>{by(['traced', 'init'])}</Section>}
    </>
  )
}

// A chart (charts and data, stage 3), in AnyLogic's manner: General, Data (a block per series: its
// source picked from what the model has that the kind can draw, title, color; add, remove, move up,
// move down), Scale, Legend.
const CHART_TEXT: Record<string, string> = {
  time_plot: 'Values over time, as lines, up to the playhead.', time_stack: 'Values over time, stacked, up to the playhead.',
  plot: 'Data Sets: x against y.', bar: 'Values at the playhead, a bar each.', stack: 'Values at the playhead, in one stacked bar.',
  pie: 'Values at the playhead, as shares of a whole.', histogram: 'Histogram Data or Statistics: the values so far, in bins.',
}

function PlotPanel({ doc, check, onChange, onSelect, name }: Props & { name: string }) {
  const c = plots(doc).find((x) => x.name === name)!
  const prefix = plotKey(name)
  const problems = (key: string) => check.problems.filter((p) => p.where === `${prefix}.${key}`).map((p) => p.message)
  const own = check.problems.filter((p) => p.where === prefix || p.where === `${prefix}.name`).map((p) => p.message)
  const set = (key: string, v: unknown) => onChange(setPlot(doc, name, key, v))
  const setName = (text: string) => {
    const next = text.trim()
    if (!ID.test(next)) throw new Error('letters, digits, and _ only, not starting with a digit')
    if (next !== name && plotTaken(doc, next)) throw new Error(`${next} is taken`)
    onChange(renamePlot(doc, name, next))
    onSelect(plotKey(next))
  }
  const label = CHART_LABEL[c.kind] ?? 'Chart'
  const offered = sources(doc, c.kind)
  const series = Array.isArray(c.series) ? c.series : []
  const num = (key: string, hint: string) => (
    <Row key={key} label={key.replace('_', ' ')} problems={problems(key)}>
      <Text number label={key} value={typeof c[key] === 'number' ? String(c[key]) : ''} parse={asNumber} onCommit={(v) => set(key, v)} placeholder={hint} />
    </Row>
  )
  return (
    <>
      <Head name={name} kind={label} icon={label} text={CHART_TEXT[c.kind]} />
      <Section title="General">
        <Row label="name" problems={[...own, ...problems('kind')]}><Text mono label="name" value={name} onCommit={setName} /></Row>
        <Row label="title" problems={problems('title')}><Text label="title" value={typeof c.title === 'string' ? c.title : ''} parse={(t) => t.trim() || undefined} onCommit={(v) => set('title', v)} placeholder={`default: ${name}`} /></Row>
      </Section>
      <Section title="Data">
        {problems('series').map((m, i) => <div key={i} className="field-error">{m}</div>)}
        {series.map((sr, i) => {
          const at = `${prefix}.series[${i}]`
          const mine = check.problems.filter((p) => p.where === at || p.where.startsWith(`${at}.`)).map((p) => p.message)
          const key = JSON.stringify(sr.source)
          const opts = offered.some((o) => JSON.stringify(o.source) === key) ? offered : [{ source: sr.source, label: `${(sr.source ?? []).join(' ')} (not in the model)` }, ...offered]
          return (
            <div key={i} className="series-block" data-series={i}>
              <div className="series-head"><b>Series {i + 1}</b>
                <span className="grow" />
                <button className="ghost small" aria-label={`series ${i + 1} up`} disabled={i === 0} onClick={() => onChange(moveSeries(doc, name, i, -1))}>Up</button>
                <button className="ghost small" aria-label={`series ${i + 1} down`} disabled={i === series.length - 1} onClick={() => onChange(moveSeries(doc, name, i, 1))}>Down</button>
                <button className="ghost small" aria-label={`remove series ${i + 1}`} onClick={() => onChange(removeSeries(doc, name, i))}>Remove</button>
              </div>
              <Row label="source" problems={mine}>
                <select aria-label={`series ${i + 1} source`} value={key} onChange={(e) => onChange(setSeries(doc, name, i, 'source', JSON.parse(e.target.value)))}>
                  {opts.map((o) => <option key={JSON.stringify(o.source)} value={JSON.stringify(o.source)}>{o.label}</option>)}
                </select>
              </Row>
              <Row label="title"><Text label={`series ${i + 1} title`} value={typeof sr.title === 'string' ? sr.title : ''} parse={(t) => t.trim() || undefined} onCommit={(v) => onChange(setSeries(doc, name, i, 'title', v))} placeholder="default: its source" /></Row>
              <Row label="color">
                <div className="value-row">
                  <Text mono label={`series ${i + 1} color`} value={typeof sr.color === 'string' ? sr.color : ''} parse={(t) => t.trim() || undefined} onCommit={(v) => onChange(setSeries(doc, name, i, 'color', v))} placeholder="default: the palette's" />
                  <input type="color" aria-label={`series ${i + 1} color picker`} value={/^#[0-9a-f]{6}$/i.test(sr.color ?? '') ? sr.color : '#1f77b4'} onChange={(e) => onChange(setSeries(doc, name, i, 'color', e.target.value))} />
                </div>
              </Row>
            </div>
          )
        })}
        <button aria-label="add series" disabled={!offered.length} title={offered.length ? undefined : 'the model has nothing this chart can draw yet'}
          onClick={() => onChange(addSeries(doc, name, offered[0].source))}>Add series</button>
      </Section>
      {c.kind !== 'pie' && (
        <Section title="Scale">
          {TIME_KINDS.includes(c.kind) && num('window', 'the whole run')}
          {num('y_min', 'from the values')}
          {num('y_max', 'from the values')}
        </Section>
      )}
      <Section title="Legend">
        <Row label="legend" problems={problems('legend')}>
          <label className="small"><input type="checkbox" aria-label="legend" checked={c.legend !== false} onChange={(e) => set('legend', e.target.checked ? undefined : false)} /> show a legend under the chart</label>
        </Row>
      </Section>
    </>
  )
}

// A data element (charts and data, stage 3): its declared values, by its kind.
const DATA_TEXT: Record<string, string> = {
  dataset: 'Points (x, y): add them with add(x, y), or sample a value every so often.',
  statistics: 'Values added with add(v): count, mean, min, max, std; continuous weighs a level by time.',
  histogram: 'Values added with add(v), counted in bins; with no range, the bins span the values.',
  output: 'A number worked out once, when each replication ends.',
}

function DataPanel({ doc, check, onChange, onSelect, at }: Props & { at: { owner: Owner; list: List; name: string } }) {
  const { owner, name } = at
  const e = list(doc, owner, 'data').find((x) => x.name === name)!
  const prefix = owner === null ? `data.${name}` : `agents.${owner}.data.${name}`
  const problems = (key: string) => check.problems.filter((p) => p.where === `${prefix}.${key}`).map((p) => p.message)
  const own = check.problems.filter((p) => p.where === prefix || p.where === `${prefix}.name`).map((p) => p.message)
  const set = (key: string, v: unknown) => onChange(setElement(doc, owner, 'data', name, key, v))
  const setName = (text: string) => {
    const next = text.trim()
    if (!ID.test(next)) throw new Error('letters, digits, and _ only, not starting with a digit')
    if (next !== name && nameTaken(doc, owner, next)) throw new Error(`${next} is taken`)
    onChange(renameElement(doc, owner, 'data', name, next))
    onSelect(owner === null ? `data.${next}` : `agents.${owner}.data.${next}`)
  }
  const num = (key: string, hint: string) => (
    <Row key={key} label={key} problems={problems(key)}>
      <Text number label={key} value={typeof e[key] === 'number' ? String(e[key]) : ''} parse={asNumber} onCommit={(v) => set(key, v)} placeholder={hint} />
    </Row>
  )
  const label = DATA_LABEL[e.kind] ?? 'Data'
  return (
    <>
      <Head name={name} kind={label} icon={label} text={`${DATA_TEXT[e.kind] ?? ''} ${owner === null ? 'Of Main.' : `Of agent type ${owner}; every agent's values are pooled.`}`} />
      <Section title="General">
        <Row label="name" problems={[...own, ...problems('kind')]}><Text mono label="name" value={name} onCommit={setName} /></Row>
        {e.kind === 'statistics' && (
          <Row label="continuous" problems={problems('continuous')}>
            <label className="small"><input type="checkbox" aria-label="continuous" checked={e.continuous === true} onChange={(ev) => set('continuous', ev.target.checked ? true : undefined)} /> a level held over time, its mean weighed by time</label>
          </Row>
        )}
        {e.kind === 'output' && <ValueField label="value" value={e.value} set={(x) => set('value', x)} problems={problems('value')} />}
      </Section>
      {e.kind === 'dataset' && (
        <Section title="Sampling">
          <ValueField label="value" value={e.value} set={(x) => set('value', x)} problems={problems('value')} />
          {num('every', 'none: filled by hand')}
          {num('first', 'default: 0')}
          {num('keep', 'default: every point')}
        </Section>
      )}
      {e.kind === 'histogram' && <Section title="Bins">{num('bins', 'default: 10')}{num('low', 'from the values')}{num('high', 'from the values')}</Section>}
    </>
  )
}

function AgentPanel({ doc, check, onChange, onSelect, name }: Props & { name: string }) {
  const a = agentTypes(doc).find((x) => x.name === name)!
  const prefix = `agents.${name}`
  const problems = (key: string) => check.problems.filter((p) => p.where === `${prefix}.${key}`).map((p) => p.message)
  const setName = (text: string) => {
    const next = text.trim()
    if (!ID.test(next)) throw new Error('letters, digits, and _ only, not starting with a digit')
    if (next !== name && typeTaken(doc, next)) throw new Error(`${next} is taken`)
    onChange(renameAgentType(doc, name, next))
    onSelect(`agents.${next}`)
  }
  return (
    <>
      <Head name={name} kind="Agent type" icon="Agent type" text="Its parameters, variables, functions, and events are on its canvas." />
      <Section title="General">
        <Row label="name" problems={check.problems.filter((p) => p.where === prefix).map((p) => p.message)}><Text mono label="name" value={name} onCommit={setName} /></Row>
      </Section>
      <Section title="Action">
        {(['on_startup', 'on_arrival', 'on_destroy', 'on_message'] as const).map((key) => (
          <Row key={key} label={key} problems={problems(key)}>
            <Text mono lines={3} label={key} value={codeText(a[key]) ?? ''} parse={bodyValue} onCommit={(v) => onChange(setAgentType(doc, name, key, v))} placeholder={BODY_HINT[key]} />
          </Row>
        ))}
      </Section>
    </>
  )
}

function ModelPanel({ doc, check, onChange }: Props) {
  const run = typeof doc.run === 'object' && doc.run !== null && !Array.isArray(doc.run) ? doc.run : {}
  const problems = (prefix: string) => check.problems.filter((p) => p.where === prefix || p.where.startsWith(`${prefix}.`) || p.where.startsWith(`${prefix}:`) || p.where.startsWith(`${prefix}[`))
    .filter((p) => !target(doc, p.where).node).map((p, i) => <div key={i} className="field-error">{p.where}: {p.message}</div>)
  const setRun = (key: string, v: number | undefined) => {
    const { [key]: _, ...rest } = run
    const next = v === undefined ? rest : { ...run, [key]: v }
    onChange(setTop(doc, 'run', Object.keys(next).length ? next : undefined))
  }
  const num = (v: unknown) => (typeof v === 'number' ? String(v) : '')
  const [entities, code] = [asEntities(doc.entities), codeText(doc.code)]
  return (
    <>
      <Head name={typeof doc.name === 'string' && doc.name ? doc.name : 'Main'} kind="Main" icon="Floor" text="The model itself. Pick a block or an element to edit it." />
      <Section title="General">
        <Row label="name"><Text label="model name" value={typeof doc.name === 'string' ? doc.name : ''} parse={(s) => s.trim() || undefined} onCommit={(v) => onChange(setTop(doc, 'name', v))} />{problems('name')}</Row>
        <Row label="seed"><Text number label="seed" value={num(doc.seed)} parse={asNumber} onCommit={(v) => onChange(setTop(doc, 'seed', v))} placeholder="default: 0" />{problems('seed')}</Row>
      </Section>
      <Section title="Run">
        {([['until', 'default: 1000'], ['warmup', 'default: 0'], ['replications', 'default: 1']] as const).map(([key, hint]) => (
          <Row key={key} label={key}><Text number label={key} value={num(run[key])} parse={asNumber} onCommit={(v) => setRun(key, v)} placeholder={hint} /></Row>
        ))}
        {problems('run')}
      </Section>
      <Section title="Entity types" shut={!doc.entities}>
        <div className="field">
          {entities ? <Entities value={entities} set={(v) => onChange(setTop(doc, 'entities', v))} /> : <Json value={doc.entities} set={(v) => onChange(setTop(doc, 'entities', v))} />}
          {problems('entities')}
        </div>
      </Section>
      <Section title="Code">
        <div className="field">
          {code === null
            ? <Json value={doc.code} set={(v) => onChange(setTop(doc, 'code', v))} />
            : <Text mono lines={8} label="code" value={code} parse={codeLines} onCommit={(v) => onChange(setTop(doc, 'code', v))} placeholder="Python: constants, helper functions, Custom block generators" />}
          {problems('code')}
        </div>
      </Section>
      <Section title="Notes" shut={!doc.notes}>
        <div className="field">
          <Text lines={3} label="notes" value={typeof doc.notes === 'string' ? doc.notes : ''} parse={(s) => (s.trim() === '' ? undefined : s)} onCommit={(v) => onChange(setTop(doc, 'notes', v))} placeholder="what this model is for, what to expect from it" />
          {problems('notes')}
        </div>
      </Section>
    </>
  )
}

// A statechart's own panel (its entry point picked), a state's (State, Branch, Final state), or a
// transition's, in folding sections with the `name - Kind` header (statecharts, stage 3).
const KIND_NAME: Record<string, string> = { state: 'State', branch: 'Branch', final: 'Final state' }
const exprShow = (v: unknown) => (isCode(v) ? v.code : '')
const exprValue = (t: string) => (t.trim() === '' ? undefined : { code: t })

function ChartPanel({ doc, check, onChange, onSelect, at }: Props & { at: ChartRef }) {
  const { owner, chart } = at
  const c = charts(doc, owner).find((x) => x.name === chart)!
  const ck = owner === null ? `statecharts.${chart}` : `agents.${owner}.statecharts.${chart}`
  const of = (prefix: string) => (key: string) => check.problems.filter((p) => p.where === `${prefix}.${key}`).map((p) => p.message)
  const own = (prefix: string) => check.problems.filter((p) => p.where === prefix).map((p) => p.message)
  const named = (text: string, taken: (n: string) => boolean) => {
    const next = text.trim()
    if (!ID.test(next)) throw new Error('letters, digits, and _ only, not starting with a digit')
    if (taken(next)) throw new Error(`${next} is taken`)
    return next
  }
  const ti = at.transition ? transitionIndex(c, at.transition) : -1
  if (ti >= 0) {
    const t = transitions(c)[ti]
    const key = transitionKey(owner, chart, t, ti)
    const pr = of(key)
    const src = states(c).find((s) => s.name === t.from)
    const set = (k: string, v: unknown) => onChange(setTransition(doc, owner, chart, ti, k, v))
    const fromBranch = src?.kind === 'branch'
    const trig = typeof t.trigger === 'string' ? t.trigger : ''
    return (
      <>
        <Head name={typeof t.name === 'string' ? t.name : `${t.from} to ${t.to}`} kind="Transition" icon="Transition" text={`${t.from} to ${t.to}${t.internal ? ', internal' : ''}, in statechart ${chart}`} />
        <Section title="General">
          <Row label="name" problems={[...own(key), ...pr('name')]}>
            <Text mono label="name" value={typeof t.name === 'string' ? t.name : ''} placeholder="none"
              onCommit={(text) => { const n = named(text, (x) => x !== t.name && transitions(c).some((u) => u.name === x)); onChange(setTransition(doc, owner, chart, ti, 'name', n)); onSelect(transitionKey(owner, chart, { name: n }, ti)) }} />
          </Row>
          {t.from === t.to && !fromBranch && <Row label="internal" problems={pr('internal')}><label className="small"><input type="checkbox" aria-label="internal" checked={t.internal === true} onChange={(e) => set('internal', e.target.checked ? true : undefined)} /> stays in the state: no exit, no entry</label></Row>}
        </Section>
        {fromBranch ? (
          <Section title="Condition">
            <Row label="default" problems={pr('default')}><label className="small"><input type="checkbox" aria-label="default" checked={t.default === true}
              onChange={(e) => onChange(e.target.checked ? setTransition(setTransition(doc, owner, chart, ti, 'condition', undefined), owner, chart, ti, 'default', true) : setTransition(setTransition(doc, owner, chart, ti, 'default', undefined), owner, chart, ti, 'condition', { code: 'False' }))} /> taken when no condition holds (the last one out)</label></Row>
            {t.default !== true && <Row label="condition" problems={pr('condition')}><Text mono label="condition" value={exprShow(t.condition)} parse={exprValue} onCommit={(v) => set('condition', v)} placeholder="Python with self, true or false" /></Row>}
          </Section>
        ) : (
          <Section title="Trigger">
            <Row label="trigger" problems={pr('trigger')}>
              <select aria-label="trigger" value={trig} onChange={(e) => onChange(setTransitionTrigger(doc, owner, chart, ti, e.target.value))}>
                {!trig && <option value="">choose</option>}
                {TRIGGERS.filter((x) => owner !== null || x !== 'arrival').map((x) => <option key={x}>{x}</option>)}
              </select>
            </Row>
            {(trig === 'timeout' || trig === 'rate') && <ValueField label={trig} value={t[trig]} number set={(v) => set(trig, v)} problems={pr(trig)} />}
            {trig === 'message' && <ValueField label="message" value={t.message} set={(v) => set('message', v)} problems={pr('message')} />}
            {trig === 'condition' && <Row label="condition" problems={pr('condition')}><Text mono label="condition" value={exprShow(t.condition)} parse={exprValue} onCommit={(v) => set('condition', v)} placeholder="Python with self, true or false" /></Row>}
            <Row label="guard" problems={pr('guard')}><Text mono label="guard" value={exprShow(t.guard)} parse={exprValue} onCommit={(v) => set('guard', v)} placeholder="none; or Python with self, checked when it fires" /></Row>
          </Section>
        )}
        <Section title="Action">
          <Row label="action" problems={pr('action')}><Text mono lines={3} label="action" value={codeText(t.action) ?? ''} parse={bodyValue} onCommit={(v) => set('action', v)} placeholder="Python with self: between the exits and the entries" /></Row>
        </Section>
      </>
    )
  }
  const s = at.state ? states(c).find((x) => x.name === at.state) : undefined
  if (s) {
    const key = stateKey(owner, chart, s.name)
    const pr = of(key)
    const kind = typeof s.kind === 'string' && s.kind in KIND_NAME ? s.kind : 'state'
    const set = (k: string, v: unknown) => onChange(setState(doc, owner, chart, s.name, k, v))
    const children = states(c).filter((x) => x.parent === s.name && x.kind !== 'branch')
    return (
      <>
        <Head name={s.name} kind={KIND_NAME[kind]} icon={KIND_NAME[kind]} text={`in statechart ${chart}${typeof s.parent === 'string' ? `, inside ${s.parent}` : ''}`} />
        <Section title="General">
          <Row label="name" problems={[...own(key), ...pr('name')]}>
            <Text mono label="name" value={s.name} onCommit={(text) => { const n = named(text, (x) => x !== s.name && states(c).some((u) => u.name === x)); onChange(renameState(doc, owner, chart, s.name, n)); onSelect(stateKey(owner, chart, n)) }} />
          </Row>
          {kind !== 'branch' && (
            <Row label="fill" problems={pr('fill')}>
              <div className="value-row">
                <input type="color" aria-label="fill colour" value={typeof s.fill === 'string' && /^#[0-9a-f]{6}$/i.test(s.fill) ? s.fill : '#eef3fb'} onChange={(e) => set('fill', e.target.value)} />
                <Text mono label="fill" value={typeof s.fill === 'string' ? s.fill : ''} parse={(t) => t.trim() || undefined} onCommit={(v) => set('fill', v)} placeholder="none: the replay's colour" />
              </div>
            </Row>
          )}
          {children.length > 0 && (
            <Row label="initial" problems={pr('initial')}>
              <select aria-label="initial" value={typeof s.initial === 'string' ? s.initial : ''} onChange={(e) => set('initial', e.target.value || undefined)}>
                {!s.initial && <option value="">choose</option>}
                {children.map((x) => <option key={x.name}>{x.name}</option>)}
              </select>
            </Row>
          )}
        </Section>
        {kind !== 'branch' && (
          <Section title="Action">
            <Row label="on_enter" problems={pr('on_enter')}><Text mono lines={2} label="on_enter" value={codeText(s.on_enter) ?? ''} parse={bodyValue} onCommit={(v) => set('on_enter', v)} placeholder="Python with self: on entering it" /></Row>
            {kind === 'state' && <Row label="on_exit" problems={pr('on_exit')}><Text mono lines={2} label="on_exit" value={codeText(s.on_exit) ?? ''} parse={bodyValue} onCommit={(v) => set('on_exit', v)} placeholder="Python with self: on leaving it" /></Row>}
          </Section>
        )}
      </>
    )
  }
  const tops = states(c).filter((x) => x.kind !== 'branch')
  return (
    <>
      <Head name={chart} kind="Statechart" icon="Statechart" text={owner === null ? 'of Main' : `of agent type ${owner}`} />
      <Section title="General">
        <Row label="name" problems={[...own(ck), ...of(ck)('name')]}>
          <Text mono label="name" value={chart} onCommit={(text) => { const n = named(text, (x) => x !== chart && chartNameTaken(doc, owner, x)); onChange(renameChart(doc, owner, chart, n)); onSelect(owner === null ? `statecharts.${n}` : `agents.${owner}.statecharts.${n}`) }} />
        </Row>
        <Row label="initial" problems={of(ck)('initial')}>
          <select aria-label="initial" value={typeof c.initial === 'string' ? c.initial : ''} onChange={(e) => onChange(setChart(doc, owner, chart, 'initial', e.target.value || undefined))}>
            {!c.initial && <option value="">choose</option>}
            {tops.map((x) => <option key={x.name}>{x.name}</option>)}
          </select>
        </Row>
      </Section>
    </>
  )
}
