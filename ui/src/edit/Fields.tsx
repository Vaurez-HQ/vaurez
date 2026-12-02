import { useEffect, useState } from 'react'
import type { Catalog, FieldSpec } from './api'
import { isCode, type Doc } from './doc'

// A text box that writes when it loses focus (or on Enter, on one line), so one edit is one undo step.
// `parse` turns the text into the value to write; throwing keeps the text and shows the reason.
export function Text({ value, onCommit, parse = (s) => s, lines = 1, placeholder, mono, number }: {
  value: string; onCommit: (v: any) => void; parse?: (text: string) => any; lines?: number; placeholder?: string; mono?: boolean; number?: boolean
}) {
  const [text, setText] = useState(value)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => { setText(value); setError(null) }, [value])
  const commit = () => {
    if (text === value) return
    try {
      onCommit(parse(text))
      setError(null)
    } catch (e) {
      setError((e as Error).message)
    }
  }
  const shared = { value: text, placeholder, className: mono ? 'mono' : undefined, onBlur: commit, spellCheck: false }
  return (
    <>
      {lines > 1
        ? <textarea {...shared} rows={lines} onChange={(e) => setText(e.target.value)} />
        : <input {...shared} type={number ? 'number' : 'text'} step="any" onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur() }} />}
      {error && <div className="field-error">{error}</div>}
    </>
  )
}

const empty = (text: string) => text.trim() === ''
// '' clears the field; anything else must be the right kind of text.
export const asNumber = (text: string) => {
  if (empty(text)) return undefined
  const n = Number(text)
  if (!Number.isFinite(n)) throw new Error('not a number')
  return n
}
export const asJson = (text: string) => {
  if (empty(text)) return undefined
  try {
    return JSON.parse(text)
  } catch {
    throw new Error('not JSON')
  }
}
const shown = (d: unknown) => (d === null || d === undefined ? '' : String(d))

type Set = (value: any) => void

// Any value as JSON text: the widget for kinds that get a real one in slice 2, and for a value
// whose shape the kind's own widget does not know. Never rewrites what it shows.
function Json({ value, set, placeholder }: { value: any; set: Set; placeholder?: string }) {
  return <Text mono value={value === undefined ? '' : JSON.stringify(value)} parse={asJson} onCommit={set} placeholder={placeholder ?? 'JSON'} />
}

// A time: one number, or a distribution with its named parameters.
function Time({ value, set, spec, catalog }: { value: any; set: Set; spec: FieldSpec; catalog: Catalog }) {
  const dist: string | null = typeof value === 'number' ? 'constant' : value?.dist && Array.isArray(value.args) && value.dist in catalog.dists ? value.dist : null
  if (value !== undefined && value !== null && dist === null) return <Json value={value} set={set} /> // a rate schedule, or something unknown
  const pick = (name: string) => {
    if (name === '') set(undefined)
    else if (name === 'constant') set(1)
    else set({ dist: name, args: name === 'empirical' ? [[1]] : catalog.dists[name].map(() => 1) })
  }
  return (
    <>
      <select value={dist ?? ''} onChange={(e) => pick(e.target.value)}>
        {!spec.required && <option value="">default ({shown(spec.default) || 'none'})</option>}
        {spec.required && dist === null && <option value="">choose</option>}
        <option value="constant">constant</option>
        {Object.keys(catalog.dists).map((d) => <option key={d}>{d}</option>)}
      </select>
      {dist === 'constant' && <Text number value={String(value)} parse={asNumber} onCommit={set} />}
      {dist !== null && dist !== 'constant' && catalog.dists[dist].map((param, i) => (
        <label key={param} className="arg">
          <span>{param}</span>
          {dist === 'empirical'
            ? <Text mono value={JSON.stringify(value.args[i])} parse={asJson} onCommit={(v) => set({ ...value, args: [v ?? []] })} />
            : <Text number value={shown(value.args[i])} parse={asNumber} onCommit={(v) => set({ ...value, args: value.args.map((a: any, j: number) => (j === i ? (v ?? a) : a)) })} />}
        </label>
      ))}
    </>
  )
}

function Plain({ value, set, spec, catalog, doc }: { value: any; set: Set; spec: FieldSpec; catalog: Catalog; doc: Doc }) {
  const unset = value === undefined || value === null
  const placeholder = spec.required ? 'required' : `default: ${shown(spec.default) || 'none'}`
  switch (spec.kind) {
    case 'number': case 'int':
      if (!unset && typeof value !== 'number') break
      return <Text number value={unset ? '' : String(value)} parse={asNumber} onCommit={set} placeholder={placeholder} />
    case 'string':
      if (!unset && typeof value !== 'string') break
      return <Text value={unset ? '' : value} parse={(s) => (empty(s) ? undefined : s)} onCommit={set} placeholder={placeholder} />
    case 'flag':
      if (!unset && typeof value !== 'boolean') break
      // the same as the default is written as nothing, so an untouched block stays short in the file
      return <input type="checkbox" checked={unset ? spec.default === true : value} onChange={(e) => set(e.target.checked === spec.default ? undefined : e.target.checked)} />
    case 'choice':
      if (!unset && !spec.options.includes(value)) break
      return (
        <select value={unset ? '' : value} onChange={(e) => set(e.target.value === '' ? undefined : e.target.value)}>
          <option value="">default ({shown(spec.default) || 'none'})</option>
          {spec.options.map((o) => <option key={o}>{o}</option>)}
        </select>
      )
    case 'entity': {
      if (!unset && typeof value !== 'string') break
      const declared = Array.isArray(doc.entities) ? doc.entities.map((e: any) => e?.name).filter((n: unknown) => typeof n === 'string') : []
      return (
        <select value={unset ? '' : value} onChange={(e) => set(e.target.value === '' ? undefined : e.target.value)}>
          <option value="">default ({shown(spec.default)})</option>
          {[...new Set([...declared, ...(unset ? [] : [value])])].map((n) => <option key={n}>{n}</option>)}
        </select>
      )
    }
    case 'time':
      return <Time value={value} set={set} spec={spec} catalog={catalog} />
  }
  return <Json value={unset ? undefined : value} set={set} placeholder={`${placeholder} (JSON)`} />
}

// One field of a block or pool: its widget, a switch to write it as a Python expression, its problems.
export function Field({ spec, value, set, catalog, doc, problems }: { spec: FieldSpec; value: any; set: Set; catalog: Catalog; doc: Doc; problems: string[] }) {
  const code = isCode(value)
  const alwaysCode = spec.kind === 'code' && (value === undefined || value === null || code)
  return (
    <div className={`field${problems.length ? ' bad' : ''}`}>
      <div className="field-name">
        <span>{spec.name}{spec.required && ' *'}</span>
        {spec.kind !== 'code' && (
          <button className={`py${code ? ' on' : ''}`} title="write this field as a Python expression" onClick={() => set(code ? undefined : { code: value === undefined || value === null ? 'None' : JSON.stringify(value) })}>py</button>
        )}
      </div>
      {code || alwaysCode
        ? <Text mono lines={code && value.code.includes('\n') ? 4 : 2} value={code ? value.code : ''} parse={(s) => (empty(s) ? undefined : { code: s })} onCommit={set} placeholder={spec.kind === 'code' ? 'Python expression, e.g. lambda e: ...' : 'Python expression'} />
        : <Plain value={value} set={set} spec={spec} catalog={catalog} doc={doc} />}
      {problems.map((m, i) => <div key={i} className="field-error">{m}</div>)}
    </div>
  )
}
