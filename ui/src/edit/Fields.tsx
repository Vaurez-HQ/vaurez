import type { Catalog, FieldSpec, Ports } from './api'
import { isCode, pools as poolItems, type Doc } from './doc'
import { asNumbers, asPairs, asPoolList, asQuantities, fromQuantities, inputPorts, toPython } from './values'
import { asNumber, empty, Json, Numbers, Pairs, PoolChecks, Preview, Quantities, Text, type Set } from './Widgets'

// What a field's widget may need besides its value.
export interface Context { catalog: Catalog; doc: Doc; ports: Record<string, Ports>; self: string }

const shown = (d: unknown) => (d === null || d === undefined ? '' : String(d))
const isObject = (v: unknown): v is Record<string, any> => typeof v === 'object' && v !== null && !Array.isArray(v)
const poolIds = (doc: Doc) => poolItems(doc).map((p) => p.id)

// A time: one number, a distribution with its named parameters, or a rate that changes over the day.
function Time({ value, set, spec, catalog }: { value: any; set: Set; spec: Pick<FieldSpec, 'required' | 'default'>; catalog: Catalog }) {
  const steps = isObject(value) && Object.keys(value).every((k) => k === 'rate_schedule' || k === 'period') ? asPairs(value.rate_schedule ?? 0) : null
  const dist: string | null = typeof value === 'number' ? 'constant'
    : steps ? 'rate schedule'
    : value?.dist && Array.isArray(value.args) && value.dist in catalog.dists ? value.dist : null
  if (value !== undefined && value !== null && dist === null) return <Json value={value} set={set} />
  const pick = (name: string) => {
    if (name === '') set(undefined)
    else if (name === 'constant') set(1)
    else if (name === 'rate schedule') set({ rate_schedule: [[0, 1]], period: 1440 })
    else set({ dist: name, args: name === 'empirical' ? [[1]] : catalog.dists[name].map(() => 1) })
  }
  return (
    <>
      <select value={dist ?? ''} onChange={(e) => pick(e.target.value)}>
        {!spec.required && <option value="">default ({shown(spec.default) || 'none'})</option>}
        {spec.required && dist === null && <option value="">choose</option>}
        <option value="constant">constant</option>
        {Object.keys(catalog.dists).map((d) => <option key={d}>{d}</option>)}
        <option value="rate schedule">rate schedule (arrivals per time unit)</option>
      </select>
      {dist === 'constant' && <Text number value={String(value)} parse={asNumber} onCommit={set} />}
      {steps && (
        <>
          <Pairs rows={steps} labels={['from time', 'rate']} set={(rows) => set({ ...value, rate_schedule: rows })} />
          <label className="arg">
            <span>period</span>
            <Text number value={shown(value.period)} placeholder="none: does not repeat" parse={asNumber}
              onCommit={(p) => set(p === undefined ? { rate_schedule: value.rate_schedule } : { ...value, period: p })} />
          </label>
        </>
      )}
      {dist !== null && dist in catalog.dists && (
        <>
          {catalog.dists[dist].map((param, i) => (
            <label key={param} className="arg">
              <span>{param}</span>
              {dist === 'empirical'
                ? <Text mono value={JSON.stringify(value.args[i])} parse={(s) => JSON.parse(s)} onCommit={(v) => set({ ...value, args: [v] })} />
                : <Text number value={shown(value.args[i])} parse={asNumber} onCommit={(v) => set({ ...value, args: value.args.map((a: any, j: number) => (j === i ? (v ?? a) : a)) })} />}
            </label>
          ))}
          <Preview value={value} />
        </>
      )}
    </>
  )
}

// A choice: the Python default, or one of the options. `extra` adds an option that is not a plain
// string (a reroute port, a pool list) with the widget that edits it.
function Choice({ value, set, spec, extra }: { value: any; set: Set; spec: FieldSpec; extra?: { label: string; is: boolean; start: () => any; body: React.ReactNode } }) {
  const unset = value === undefined || value === null
  const options = spec.options.filter((o) => typeof o === 'string')
  if (!unset && !options.includes(value) && !extra?.is) return <Json value={value} set={set} />
  const EXTRA = '\u0000extra'
  return (
    <>
      <select value={unset ? '' : extra?.is ? EXTRA : value} onChange={(e) => set(e.target.value === '' ? undefined : e.target.value === EXTRA ? extra!.start() : e.target.value)}>
        <option value="">default ({shown(spec.default) || 'none'})</option>
        {options.map((o) => <option key={o}>{o}</option>)}
        {extra && <option value={EXTRA}>{extra.label}</option>}
      </select>
      {extra?.is && extra.body}
    </>
  )
}

function Plain({ value, set, spec, ctx }: { value: any; set: Set; spec: FieldSpec; ctx: Context }) {
  const unset = value === undefined || value === null
  const placeholder = spec.required ? 'required' : `default: ${shown(spec.default) || 'none'}`
  const pools = poolIds(ctx.doc)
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
    case 'choice': {
      if (spec.name === 'on_full') {
        const targets = inputPorts(ctx.ports, ctx.self)
        const port = isObject(value) && Object.keys(value).length === 1 && typeof value.port === 'string' ? value.port : null
        return (
          <Choice value={value} set={set} spec={spec} extra={{
            label: 'reroute to another block', is: port !== null, start: () => ({ port: targets[0] ?? '' }),
            body: (
              <select value={port ?? ''} onChange={(e) => set({ port: e.target.value })}>
                {[...new Set([...(port ? [port] : []), ...targets])].map((t) => <option key={t}>{t}</option>)}
              </select>
            ),
          }} />
        )
      }
      if (spec.name === 'release') {
        const list = Array.isArray(value) ? asPoolList(value) : null
        return (
          <Choice value={value} set={set} spec={spec} extra={{
            label: 'only these pools', is: list !== null, start: () => pools.slice(0, 1),
            body: <PoolChecks value={list ?? []} pools={pools} set={(v) => set(v ?? [])} />,
          }} />
        )
      }
      return <Choice value={value} set={set} spec={spec} />
    }
    case 'place': { // one of the floor's places
      if (!unset && typeof value !== 'string') break
      const ids: string[] = Array.isArray(ctx.doc.space?.places) ? ctx.doc.space.places.map((q: any) => q?.id).filter((q: unknown) => typeof q === 'string') : []
      return (
        <select value={unset ? '' : value} onChange={(e) => set(e.target.value || undefined)}>
          <option value="">{spec.name === 'to' ? 'the next block\'s place' : 'none'}</option>
          {[...new Set([...(unset ? [] : [value]), ...ids])].map((id) => <option key={id}>{id}</option>)}
        </select>
      )
    }
    case 'entity': {
      if (!unset && typeof value !== 'string') break
      const declared = Array.isArray(ctx.doc.entities) ? ctx.doc.entities.map((e: any) => e?.name).filter((n: unknown) => typeof n === 'string') : []
      return (
        <select value={unset ? '' : value} onChange={(e) => set(e.target.value === '' ? undefined : e.target.value)}>
          <option value="">default ({shown(spec.default)})</option>
          {[...new Set([...declared, ...(unset ? [] : [value])])].map((n) => <option key={n}>{n}</option>)}
        </select>
      )
    }
    case 'time':
      return <Time value={value} set={set} spec={spec} catalog={ctx.catalog} />
    case 'pools': {
      const list = asPoolList(value)
      if (!list) break
      return <PoolChecks value={list} pools={pools} set={set} />
    }
    case 'quantities': {
      const rows = asQuantities(value)
      if (!rows) break
      return <Quantities rows={rows} pools={pools} set={(r) => set(fromQuantities(r))} />
    }
    case 'alternatives': {
      const options = unset ? [] : Array.isArray(value) ? value.map(asQuantities) : null
      if (!options || options.some((o) => o === null)) break
      const write = (next: [string, number][][]) => set(next.length ? next.map((rows) => fromQuantities(rows) ?? {}) : undefined)
      const rows = options as [string, number][][]
      return (
        <div className="rows">
          {rows.map((option, i) => (
            <div className="card" key={i}>
              <div className="row muted small"><span className="cell">option {i + 1}</span><button className="x" title="remove" onClick={() => write(rows.filter((_, j) => j !== i))}>×</button></div>
              <Quantities rows={option} pools={pools} set={(r) => write(rows.map((o, j) => (j === i ? r : o)))} />
            </div>
          ))}
          <div className="row"><button disabled={!pools.length} onClick={() => write([...rows, [[pools[0], 1]]])}>add an option</button></div>
        </div>
      )
    }
    case 'list': {
      const numbers = asNumbers(value)
      if (!numbers) break
      return <Numbers value={numbers} set={set} sum={spec.name === 'probs'} />
    }
    case 'schedule': {
      const rows = asPairs(value)
      if (!rows) break
      return <Pairs rows={rows} labels={['from time', 'units']} set={(r) => set(r.length ? r : undefined)} />
    }
    case 'failures': {
      if (!unset && !(Array.isArray(value) && value.length === 2)) break
      const start = { dist: 'expo', args: [100] }
      return (
        <>
          <label className="arg"><input type="checkbox" checked={!unset} onChange={(e) => set(e.target.checked ? [start, { dist: 'expo', args: [10] }] : undefined)} /> units fail and are repaired</label>
          {!unset && ['time to failure', 'time to repair'].map((label, i) => (
            <div className="card" key={label}>
              <div className="muted small">{label}</div>
              <Time value={value[i]} spec={{ required: true, default: null }} catalog={ctx.catalog} set={(v) => set(value.map((x: any, j: number) => (j === i ? (v ?? start) : x)))} />
            </div>
          ))}
        </>
      )
    }
  }
  return <Json value={unset ? undefined : value} set={set} placeholder={`${placeholder} (JSON)`} />
}

// One field of a block or pool: its widget, a switch to write it as a Python expression, its problems.
export function Field({ spec, value, set, ctx, problems }: { spec: FieldSpec; value: any; set: Set; ctx: Context; problems: string[] }) {
  const code = isCode(value)
  const alwaysCode = spec.kind === 'code' && (value === undefined || value === null || code)
  return (
    <div className={`field${problems.length ? ' bad' : ''}`}>
      <div className="field-name">
        <span>{spec.name}{spec.required && ' *'}</span>
        {spec.kind !== 'code' && (
          <button className={`py${code ? ' on' : ''}`} title="write this field as a Python expression" onClick={() => set(code ? undefined : { code: toPython(value, spec.kind) })}>py</button>
        )}
      </div>
      {code || alwaysCode
        ? <Text mono lines={2} value={code ? value.code : ''} parse={(s) => (empty(s) ? undefined : { code: s })} onCommit={set} placeholder={spec.kind === 'code' ? 'Python expression, e.g. lambda e: ...' : 'Python expression'} />
        : <Plain value={value} set={set} spec={spec} ctx={ctx} />}
      {problems.map((m, i) => <div key={i} className="field-error">{m}</div>)}
    </div>
  )
}
