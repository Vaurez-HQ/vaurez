// The inputs the settings panel is built from. Each shows a value and calls `set` with a new one;
// none of them knows about blocks or the document.
import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { previewDist, type Preview as PreviewData } from './api'
import { defaultText, defaultValue, fresh, type EntityType, type Var } from './values'

export type Set = (value: any) => void

// A text box that writes when it loses focus (or on Enter, on one line), so one edit is one undo step.
// `parse` turns the text into the value to write; throwing keeps the text and shows the reason.
// With `lines`, a text area that grows with its text and indents with Tab.
export function Text({ value, onCommit, parse = (s) => s, lines = 1, placeholder, mono, number, label }: {
  value: string; onCommit: (v: any) => void; parse?: (text: string) => any; lines?: number; placeholder?: string; mono?: boolean; number?: boolean; label?: string
}) {
  const [text, setText] = useState(value)
  const [error, setError] = useState<string | null>(null)
  const area = useRef<HTMLTextAreaElement>(null)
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
  const tab = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== 'Tab' || e.shiftKey || e.metaKey || e.ctrlKey || e.altKey) return
    e.preventDefault()
    const el = e.currentTarget
    const [from, to] = [el.selectionStart, el.selectionEnd]
    setText(text.slice(0, from) + '    ' + text.slice(to))
    requestAnimationFrame(() => area.current?.setSelectionRange(from + 4, from + 4)) // after React has written the text
  }
  const shared = { value: text, placeholder, className: mono ? 'mono' : undefined, onBlur: commit, spellCheck: false, 'aria-label': label }
  return (
    <>
      {lines > 1
        ? <textarea {...shared} ref={area} rows={Math.min(Math.max(lines, text.split('\n').length + 1), 30)} onChange={(e) => setText(e.target.value)} onKeyDown={tab} />
        : <input {...shared} type={number ? 'number' : 'text'} step="any" onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur() }} />}
      {error && <div className="field-error">{error}</div>}
    </>
  )
}

export const empty = (text: string) => text.trim() === ''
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
const needNumber = (text: string) => {
  const n = asNumber(text)
  if (n === undefined) throw new Error('needs a number')
  return n
}
const needName = (taken: string[]) => (text: string) => {
  const name = text.trim()
  if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(name)) throw new Error('letters, digits, and _ only, not starting with a digit')
  if (taken.includes(name)) throw new Error(`${name} is taken`)
  return name
}

// Any value as JSON text: for a value whose shape the kind's own widget does not know. Never rewrites what it shows.
export function Json({ value, set, placeholder }: { value: any; set: Set; placeholder?: string }) {
  return <Text mono value={value === undefined ? '' : JSON.stringify(value)} parse={asJson} onCommit={set} placeholder={placeholder ?? 'JSON'} />
}

const Remove = ({ onClick }: { onClick: () => void }) => <button className="x" title="remove" onClick={onClick}>×</button>
const without = <T,>(list: T[], i: number) => list.filter((_, j) => j !== i)
const replaced = <T,>(list: T[], i: number, v: T) => list.map((x, j) => (j === i ? v : x))

// A checkbox per pool. A pool that is named but no longer exists is still listed, so it can be unticked.
export function PoolChecks({ value, pools, set }: { value: string[]; pools: string[]; set: (v: string[] | undefined) => void }) {
  const all = [...pools, ...value.filter((p) => !pools.includes(p))]
  if (!all.length) return <div className="muted small">no pools yet: add one from the palette</div>
  const toggle = (p: string) => {
    const next = value.includes(p) ? value.filter((x) => x !== p) : [...value, p]
    set(next.length ? next : undefined)
  }
  return (
    <div className="checks">
      {all.map((p) => (
        <label key={p} className={pools.includes(p) ? undefined : 'missing'}>
          <input type="checkbox" checked={value.includes(p)} onChange={() => toggle(p)} /> {p}
        </label>
      ))}
    </div>
  )
}

// Pools with how many units of each: a row per pool.
export function Quantities({ rows, pools, set }: { rows: [string, number][]; pools: string[]; set: (rows: [string, number][]) => void }) {
  const used = rows.map(([p]) => p)
  const free = pools.filter((p) => !used.includes(p))
  return (
    <div className="rows">
      {rows.map(([pool, qty], i) => (
        <div className="row" key={pool}>
          <select value={pool} className={pools.includes(pool) ? undefined : 'missing'} onChange={(e) => set(replaced(rows, i, [e.target.value, qty]))}>
            {[pool, ...free].map((p) => <option key={p}>{p}</option>)}
          </select>
          <Text number value={String(qty)} parse={needNumber} onCommit={(n) => set(replaced(rows, i, [pool, n]))} />
          <Remove onClick={() => set(without(rows, i))} />
        </div>
      ))}
      {free.length > 0
        ? <select value="" onChange={(e) => set([...rows, [e.target.value, 1]])}><option value="">add a pool</option>{free.map((p) => <option key={p}>{p}</option>)}</select>
        : !rows.length && <div className="muted small">no pools yet: add one from the palette</div>}
    </div>
  )
}

// Number rows; with `sum`, their total underneath (probabilities must add to 1).
export function Numbers({ value, set, sum }: { value: number[]; set: (v: number[] | undefined) => void; sum?: boolean }) {
  const total = value.reduce((a, b) => a + b, 0)
  return (
    <div className="rows">
      {value.map((n, i) => (
        <div className="row" key={i}>
          <span className="muted small">{i}</span>
          <Text number value={String(n)} parse={needNumber} onCommit={(v) => set(replaced(value, i, v))} />
          <Remove onClick={() => set(value.length > 1 ? without(value, i) : undefined)} />
        </div>
      ))}
      <div className="row">
        <button onClick={() => set([...value, 0])}>add</button>
        {sum && value.length > 0 && <span className={Math.abs(total - 1) > 1e-9 ? 'field-error' : 'muted small'}>sum {Number(total.toFixed(6))}</span>}
      </div>
    </div>
  )
}

// A two-column table of numbers: a pool schedule, an arrival rate schedule.
export function Pairs({ rows, labels, set }: { rows: [number, number][]; labels: [string, string]; set: (rows: [number, number][]) => void }) {
  const next = (): [number, number] => (rows.length ? [rows[rows.length - 1][0] + 60, rows[rows.length - 1][1]] : [0, 1])
  return (
    <div className="rows">
      <div className="row muted small"><span className="cell">{labels[0]}</span><span className="cell">{labels[1]}</span><span className="x" /></div>
      {rows.map(([a, b], i) => (
        <div className="row" key={i}>
          <Text number value={String(a)} parse={needNumber} onCommit={(v) => set(replaced(rows, i, [v, b]))} />
          <Text number value={String(b)} parse={needNumber} onCommit={(v) => set(replaced(rows, i, [a, v]))} />
          <Remove onClick={() => set(without(rows, i))} />
        </div>
      ))}
      <div className="row"><button onClick={() => set([...rows, next()])}>add a step</button></div>
    </div>
  )
}

// The shape of a distribution, sampled by the server from the engine's own.
export function Preview({ value }: { value: unknown }) {
  const [data, setData] = useState<PreviewData | null>(null)
  const key = JSON.stringify(value)
  useEffect(() => {
    let live = true
    const timer = setTimeout(() => previewDist(JSON.parse(key)).then((d) => { if (live) setData(d) }, () => { if (live) setData(null) }), 150)
    return () => { live = false; clearTimeout(timer) }
  }, [key])
  if (!data) return null
  if (data.error !== undefined) return <div className="field-error">{data.error}</div>
  const top = Math.max(...data.bins, 1)
  const short = (n: number) => Number(n.toPrecision(3))
  return (
    <div className="preview">
      <svg viewBox={`0 0 ${data.bins.length * 4} 24`} preserveAspectRatio="none">
        {data.bins.map((c, i) => <rect key={i} x={i * 4} width={3.4} y={24 - (c / top) * 24} height={(c / top) * 24} />)}
      </svg>
      <div className="muted small">{short(data.lo)} to {short(data.hi)}, mean {short(data.mean)}</div>
    </div>
  )
}

// Model variables: a name and a starting value each.
export function Vars({ value, set }: { value: Var[]; set: (v: Var[] | undefined) => void }) {
  const names = value.map((v) => v.name)
  return (
    <div className="rows">
      {value.map((v, i) => (
        <div className="row" key={i}>
          <Text mono value={v.name} parse={needName(without(names, i))} onCommit={(name) => set(replaced(value, i, { ...v, name }))} />
          <Text number value={v.initial === undefined ? '' : String(v.initial)} placeholder="0" parse={asNumber}
            onCommit={(n) => set(replaced(value, i, n === undefined ? { name: v.name } : { ...v, initial: n }))} />
          <Remove onClick={() => set(value.length > 1 ? without(value, i) : undefined)} />
        </div>
      ))}
      <div className="row"><button onClick={() => set([...value, { name: fresh('var', names), initial: 0 }])}>add a variable</button></div>
    </div>
  )
}

// Entity types: a name and attributes with default values. Every attribute is traced.
export function Entities({ value, set }: { value: EntityType[]; set: (v: EntityType[] | undefined) => void }) {
  const names = value.map((e) => e.name)
  return (
    <div className="rows">
      {value.map((e, i) => {
        const attrs = Object.entries(e.attrs ?? {})
        const write = (next: [string, unknown][]) => set(replaced(value, i, { ...e, attrs: Object.fromEntries(next) }))
        return (
          <div className="card" key={i}>
            <div className="row">
              <Text mono value={e.name} parse={needName(without(names, i))} onCommit={(name) => set(replaced(value, i, { ...e, name }))} />
              <Remove onClick={() => set(value.length > 1 ? without(value, i) : undefined)} />
            </div>
            {attrs.map(([name, def], j) => (
              <div className="row" key={j}>
                <Text mono value={name} parse={needName(without(attrs.map(([n]) => n), j))} onCommit={(n) => write(replaced(attrs, j, [n, def]))} />
                <Text mono value={defaultText(def)} parse={defaultValue} onCommit={(d) => write(replaced(attrs, j, [name, d]))} />
                <Remove onClick={() => write(without(attrs, j))} />
              </div>
            ))}
            <div className="row"><button onClick={() => write([...attrs, [fresh('attr', attrs.map(([n]) => n)), 0]])}>add an attribute</button></div>
          </div>
        )
      })}
      <div className="row"><button onClick={() => set([...value, { name: fresh('Thing', names), attrs: {} }])}>add an entity type</button></div>
    </div>
  )
}
