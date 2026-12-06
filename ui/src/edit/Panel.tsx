import { useEffect, useState } from 'react'
import { Icon, TypeIcon } from '../look'
import type { Catalog, Check } from './api'
import { codeMentions, find, isPool, rename, setField, setTop, target, type Doc } from './doc'
import { Field } from './Fields'
import { asEntities, asVars, codeLines, codeText } from './values'
import { asNumber, Entities, Json, Text, Vars } from './Widgets'

const ID = /^[A-Za-z_][A-Za-z0-9_]*$/

interface Props { doc: Doc; check: Check; catalog: Catalog; selected: string | null; onChange: (doc: Doc) => void; onSelect: (id: string) => void }

export function Panel(props: Props) {
  const item = props.selected === null ? undefined : find(props.doc, props.selected)
  return <aside className="panel">{item ? <ItemPanel {...props} id={item.id} /> : <ModelPanel {...props} />}</aside>
}

function ItemPanel({ doc, check, catalog, id, onChange, onSelect }: Props & { id: string }) {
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
      <div className="panel-head">
        <TypeIcon type={pool ? 'Pool' : type} />
        <div>
          <h3>{pool ? 'Pool' : type || 'Block'}</h3>
          {catalog.about[type]?.text && <div className="muted small">{catalog.about[type].text}</div>}
        </div>
      </div>
      <div className="field">
        <div className="field-name"><span>id</span></div>
        <Text mono value={id} onCommit={setId} />
        {note && <div className="field-note">{note}</div>}
      </div>
      {general.map((m, i) => <div key={i} className="field-error">{m}</div>)}
      {fields.filter((f) => !f.shared).map(row)}
      {shared.length > 0 && (
        <details open={shared.some((f) => f.name in item)}>
          <summary>Every block</summary>
          {shared.map(row)}
        </details>
      )}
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
  const [vars, entities, code] = [asVars(doc.vars), asEntities(doc.entities), codeText(doc.code)]
  return (
    <>
      <div className="panel-head">
        <span className="tile f-other"><Icon name="model" /></span>
        <div>
          <h3>Model</h3>
          <div className="muted small">Settings for the whole model. Pick a block to edit it.</div>
        </div>
      </div>
      <div className="field">
        <div className="field-name"><span>name</span></div>
        <Text value={typeof doc.name === 'string' ? doc.name : ''} parse={(s) => s.trim() || undefined} onCommit={(v) => onChange(setTop(doc, 'name', v))} />
        {problems('name')}
      </div>
      <div className="field">
        <div className="field-name"><span>seed</span></div>
        <Text number value={num(doc.seed)} parse={asNumber} onCommit={(v) => onChange(setTop(doc, 'seed', v))} placeholder="default: 0" />
        {problems('seed')}
      </div>
      <h4>Run</h4>
      {([['until', 'default: 1000'], ['warmup', 'default: 0'], ['replications', 'default: 1']] as const).map(([key, hint]) => (
        <div className="field" key={key}>
          <div className="field-name"><span>{key}</span></div>
          <Text number value={num(run[key])} parse={asNumber} onCommit={(v) => setRun(key, v)} placeholder={hint} />
        </div>
      ))}
      {problems('run')}
      <h4>Variables</h4>
      <div className="field">
        {vars ? <Vars value={vars} set={(v) => onChange(setTop(doc, 'vars', v))} /> : <Json value={doc.vars} set={(v) => onChange(setTop(doc, 'vars', v))} />}
        {problems('vars')}
      </div>
      <h4>Entity types</h4>
      <div className="field">
        {entities ? <Entities value={entities} set={(v) => onChange(setTop(doc, 'entities', v))} /> : <Json value={doc.entities} set={(v) => onChange(setTop(doc, 'entities', v))} />}
        {problems('entities')}
      </div>
      <h4>Code</h4>
      <div className="field">
        {code === null
          ? <Json value={doc.code} set={(v) => onChange(setTop(doc, 'code', v))} />
          : <Text mono lines={8} value={code} parse={codeLines} onCommit={(v) => onChange(setTop(doc, 'code', v))} placeholder="Python: constants, helper functions, Custom block generators" />}
        {problems('code')}
      </div>
      <h4>Notes</h4>
      <div className="field">
        <Text lines={3} value={typeof doc.notes === 'string' ? doc.notes : ''} parse={(s) => (s.trim() === '' ? undefined : s)} onCommit={(v) => onChange(setTop(doc, 'notes', v))} placeholder="what this model is for, what to expect from it" />
        {problems('notes')}
      </div>
    </>
  )
}
