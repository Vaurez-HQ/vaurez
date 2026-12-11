// Settings for what is picked on the floor: the space itself, a place, a path, a wall, a spot.
import { useState } from 'react'
import { Icon } from '../look'
import { length, maps } from '../floor/geometry'
import type { Check } from './api'
import { blocks, pools, setField, type Doc } from './doc'
import { ShapeFields } from './ShapeFields'
import { fillSpots, moveSpot, renamePlace, setLook, setPath, setPlace, setShape, setSpace, spaceOf, standing, type Sel, type Shape } from './space'
import { asNumber, Text } from './Widgets'

const ID = /^[A-Za-z_][A-Za-z0-9_]*$/
interface Props { doc: Doc; check: Check; sel: Sel[]; onChange: (doc: Doc) => void; onSel: (sel: Sel[]) => void }
const above0 = (s: string) => { const n = asNumber(s); if (n !== undefined && !(n > 0)) throw new Error('must be above 0'); return n }

function Num({ name, value, set, hint, parse = asNumber }: { name: string; value: unknown; set: (v: number | undefined) => void; hint?: string; parse?: (s: string) => number | undefined }) {
  return (
    <div className="field">
      <div className="field-name"><span>{name}</span></div>
      <Text number value={typeof value === 'number' ? String(value) : ''} parse={parse} onCommit={set} placeholder={hint} />
    </div>
  )
}
const Head = ({ title, text }: { title: string; text: string }) => (
  <div className="panel-head">
    <span className="tile f-other"><Icon name="model" /></span>
    <div><h3>{title}</h3><div className="muted small">{text}</div></div>
  </div>
)

export function FloorPanel(props: Props) {
  const { doc, sel } = props
  const sp = spaceOf(doc)
  const one = sel.length === 1 ? sel[0] : undefined
  let body = <SpacePanel {...props} />
  if (!sp) body = <Head title="Floor" text="This model has no floor yet." />
  else if (sel.length > 1) body = <Head title={`${sel.length} picked`} text="Drag to move them together, Delete to remove them." />
  else if (one && 'place' in one && sp.places.some((p) => p.id === one.place)) body = <PlacePanel {...props} id={one.place} />
  else if (one && 'path' in one && sp.paths?.some((p) => p.id === one.path)) body = <PathPanel {...props} id={one.path} />
  else if (one && 'wall' in one) body = <Head title="Wall" text={`${sp.walls?.[one.wall]?.points.length ?? 0} corners. Drag a handle to move one. Walls are drawn only: nothing in the model stops at them.`} />
  else if (one && 'spot' in one) body = <SpotPanel {...props} spot={one.spot} />
  else if (one && 'shape' in one && sp.shapes?.[one.shape]) body = <ShapePanel {...props} i={one.shape} />
  return <aside className="panel">{body}</aside>
}

function Problems({ check, prefix }: { check: Check; prefix: string }) {
  return <>{check.problems.filter((p) => p.where === prefix || p.where.startsWith(`${prefix}.`)).map((p, i) => <div key={i} className="field-error">{p.where.slice(prefix.length + 1) || prefix}: {p.message}</div>)}</>
}

function SpacePanel({ doc, check, onChange }: Props) {
  const sp = spaceOf(doc)!
  return (
    <>
      <Head title="Floor" text="The whole floor. Pick a place, a path, or a wall to edit it." />
      <div className="field">
        <div className="field-name"><span>unit</span></div>
        <Text value={typeof sp.unit === 'string' ? sp.unit : ''} parse={(s) => s.trim() || undefined} onCommit={(v) => onChange(setSpace(doc, { unit: v }))} placeholder="default: m" />
      </div>
      <Num name="speed (units per time unit)" value={sp.speed} set={(v) => onChange(setSpace(doc, { speed: v }))} hint="default: 1" parse={above0} />
      <Num name="width" value={sp.width} set={(v) => onChange(setSpace(doc, { width: v }))} hint="none: no sheet is drawn" parse={above0} />
      <Num name="height" value={sp.height} set={(v) => onChange(setSpace(doc, { height: v }))} hint="none" parse={above0} />
      {check.problems.filter((p) => /^space\.(unit|speed|width|height|image)/.test(p.where)).map((p, i) => <div key={i} className="field-error">{p.where}: {p.message}</div>)}
      {(sp as any).image && typeof (sp as any).image === 'object' && (
        <>
          <h4>Background picture</h4>
          <div className="muted small mono">{String((sp as any).image.file)}</div>
          {(['x', 'y', 'width'] as const).map((key) => (
            <Num key={key} name={key === 'width' ? 'width (in the floor\'s unit; the Scale tool sets it from two points)' : key} value={(sp as any).image[key]}
              set={(v) => { if (v !== undefined) onChange(setSpace(doc, { image: { ...(sp as any).image, [key]: v } })) }} parse={key === 'width' ? above0 : asNumber} />
          ))}
          <button onClick={() => onChange(setSpace(doc, { image: undefined }))}>remove the picture</button>
        </>
      )}
      <div className="muted small">{sp.places.length} places, {sp.paths?.length ?? 0} paths, {sp.walls?.length ?? 0} walls, {sp.shapes?.length ?? 0} shapes</div>
      <Looks doc={doc} check={check} onChange={onChange} />
    </>
  )
}

function PlacePanel({ doc, check, id, onChange, onSel }: Props & { id: string }) {
  const sp = spaceOf(doc)!
  const p = sp.places.find((q) => q.id === id)!
  const [fill, setFill] = useState({ n: 6, rows: 2 })
  const here = standing(doc, id)
  const others = [...blocks(doc), ...pools(doc)].filter((i) => i.place !== id)
  const set = (key: string) => (v: number | undefined) => { if (v !== undefined) onChange(setPlace(doc, id, { [key]: v })) }
  const setId = (text: string) => {
    const next = text.trim()
    if (!ID.test(next)) throw new Error('letters, digits, and _ only, not starting with a digit')
    if (sp.places.some((q) => q.id === next) || sp.paths?.some((q) => q.id === next)) throw new Error(`${next} is taken`)
    onChange(renamePlace(doc, id, next))
    onSel([{ place: next }])
  }
  return (
    <>
      <Head title={p.kind === 'point' ? 'Point' : p.kind === 'area' ? 'Area' : 'Line'} text={p.kind === 'point' ? 'A spot on the floor: a door, a desk, a junction.' : p.kind === 'area' ? 'A room. Entities stand on its spots, then in a grid.' : 'A queue. Entities stand along it in the order they came, the first point its head.'} />
      <div className="field">
        <div className="field-name"><span>id</span></div>
        <Text mono value={id} onCommit={setId} />
      </div>
      <Problems check={check} prefix={`space.${id}`} />
      {p.kind !== 'line' && <><Num name="x" value={p.x} set={set('x')} /><Num name="y" value={p.y} set={set('y')} /></>}
      {p.kind === 'area' && <><Num name="w" value={p.w} set={set('w')} parse={above0} /><Num name="h" value={p.h} set={set('h')} parse={above0} /></>}
      {p.kind === 'line' && <Num name="spacing" value={p.spacing} set={set('spacing')} hint="default: 1" parse={above0} />}
      {p.kind === 'area' && (
        <>
          <h4>Spots</h4>
          <div className="field">
            <div className="muted small">{p.spots?.length ?? 0} spots. The Spot tool adds one with a click; or fill the area:</div>
            <div className="row">
              <input type="number" min={1} aria-label="spots" value={fill.n} onChange={(e) => setFill({ ...fill, n: +e.target.value })} /> spots in
              <input type="number" min={1} aria-label="rows" value={fill.rows} onChange={(e) => setFill({ ...fill, rows: +e.target.value })} /> rows
              <button onClick={() => onChange(fillSpots(doc, id, Math.floor(fill.n), Math.floor(fill.rows)))} disabled={!(fill.n >= 1 && fill.rows >= 1)}>Fill</button>
            </div>
          </div>
        </>
      )}
      <h4>Stands here</h4>
      <div className="field">
        {here.length === 0 && <div className="muted small">No block or pool is at this place.</div>}
        {here.map((i) => (
          <div className="row" key={i.id}>
            <span className="mono grow">{i.id}</span>
            <button className="ghost icon" aria-label={`take ${i.id} off`} title="take it off this place" onClick={() => onChange(setField(doc, i.id, 'place', undefined))}><Icon name="x" /></button>
          </div>
        ))}
        {others.length > 0 && (
          <select aria-label="put a block or pool here" value="" onChange={(e) => { if (e.target.value) onChange(setField(doc, e.target.value, 'place', id)) }}>
            <option value="">put a block or pool here</option>
            {others.map((i) => <option key={i.id} value={i.id}>{i.id}{typeof i.place === 'string' ? ` (now at ${i.place})` : ''}</option>)}
          </select>
        )}
      </div>
    </>
  )
}

function PathPanel({ doc, check, id, onChange }: Props & { id: string }) {
  const sp = spaceOf(doc)!
  const p = sp.paths!.find((q) => q.id === id)!
  const pts = maps(sp).paths.get(id)?.pts
  return (
    <>
      <Head title="Path" text={`${p.from} to ${p.to}${pts ? `, ${+length(pts).toFixed(2)} ${sp.unit ?? ''} long` : ''}. A Move walks the shortest way over the paths.`} />
      <Problems check={check} prefix={`space.${id}`} />
      <div className="field">
        <label className="row"><input type="checkbox" checked={p.oneway === true} onChange={(e) => onChange(setPath(doc, id, { oneway: e.target.checked || undefined }))} /> one way, from {p.from} to {p.to}</label>
      </div>
      <div className="muted small">{p.points?.length ?? 0} bends. Drag a handle to move one.</div>
    </>
  )
}

function SpotPanel({ doc, spot: [area, i], onChange }: Props & { spot: [string, number] }) {
  const at = spaceOf(doc)!.places.find((p) => p.id === area)?.spots?.[i]
  if (!at) return <Head title="Spot" text="This spot is gone." />
  return (
    <>
      <Head title="Spot" text={`Spot ${i + 1} of ${area}: where one entity stands. Spots fill in order.`} />
      <Num name="x" value={at[0]} set={(v) => { if (v !== undefined) onChange(moveSpot(doc, area, i, [v, at[1]])) }} />
      <Num name="y" value={at[1]} set={(v) => { if (v !== undefined) onChange(moveSpot(doc, area, i, [at[0], v])) }} />
    </>
  )
}

function ShapePanel({ doc, check, i, onChange }: Props & { i: number }) {
  const sh = spaceOf(doc)!.shapes![i]
  return (
    <>
      <Head title={`Shape: ${sh.kind}`} text="Drawn on the floor; nothing in the model depends on it. A property switched to js is worked out on every frame of the replay." />
      <Problems check={check} prefix={`space.shapes[${i}]`} />
      <ShapeFields doc={doc} sh={sh} set={(patch) => onChange(setShape(doc, i, patch))} />
    </>
  )
}

// A look per entity type and per pool: the shapes drawn where each entity or unit is, round (0, 0).
// ponytail: a look's shapes are edited as a list of properties; a small drawing of its own with handles is the upgrade
function Looks({ doc, check, onChange }: { doc: Doc; check: Check; onChange: (doc: Doc) => void }) {
  const looks: Record<string, Record<string, Shape>> = spaceOf(doc)!.looks ?? {}
  const declared: string[] = Array.isArray(doc.entities) ? doc.entities.map((e: any) => e?.name).filter((n: unknown) => typeof n === 'string') : []
  const groups: ['entities' | 'pools', string, string[]][] = [
    ['entities', 'Entity types', [...new Set([...(declared.length ? declared : ['Entity']), ...Object.keys(looks.entities ?? {})])]],
    ['pools', 'Pools', [...new Set([...pools(doc).map((p) => p.id), ...Object.keys(looks.pools ?? {})])]],
  ]
  const START: Record<string, Shape> = {
    oval: { kind: 'oval', x: 0, y: 0, w: 0.6, h: 0.6, fill: '#2f6fde' }, rect: { kind: 'rect', x: -0.3, y: -0.3, w: 0.6, h: 0.6, fill: '#e0752d' },
    text: { kind: 'text', x: 0, y: -0.6, text: 'label', size: 0.6, align: 'center' },
  }
  return (
    <>
      <h4>Looks</h4>
      <div className="muted small">How each entity and resource unit is drawn in the replay. With no look: the built-in figure.</div>
      <Problems check={check} prefix="space.looks" />
      {groups.map(([group, title, names]) => names.length > 0 && (
        <div className="field" key={group}>
          <div className="field-name"><span>{title}</span></div>
          {names.map((name) => {
            const look = looks[group]?.[name]
            const put = (patch: Record<string, any>) => { const next = { ...look, ...patch }; for (const k in patch) if (patch[k] === undefined) delete next[k]; onChange(setLook(doc, group, name, next)) }
            const shapes: Shape[] = Array.isArray(look?.shapes) ? look.shapes : []
            if (!look) return <div className="row" key={name}><span className="mono grow">{name}</span><button onClick={() => onChange(setLook(doc, group, name, { shapes: [START.oval] }))}>add a look</button></div>
            return (
              <details key={name}>
                <summary><span className="mono">{name}</span>: {shapes.length} shapes</summary>
                <label className="row"><input type="checkbox" checked={look.face === true} onChange={(e) => put({ face: e.target.checked || undefined })} /> turn to face the way it walks</label>
                <div className="field">
                  <div className="field-name"><span>on_click</span></div>
                  <Text mono value={typeof look.on_click === 'string' ? look.on_click : ''} parse={(t) => t.trim() || undefined} onCommit={(v) => put({ on_click: v })} placeholder="e.g. view.open(e)" />
                </div>
                {shapes.map((sh, n) => (
                  <details key={n}>
                    <summary>{sh.kind} {n + 1}</summary>
                    <ShapeFields doc={doc} sh={sh} set={(patch) => put({ shapes: shapes.map((q, m) => { if (m !== n) return q; const next = { ...q, ...patch }; for (const k in patch) if (patch[k] === undefined) delete next[k]; return next }) })} />
                    <button onClick={() => put({ shapes: shapes.filter((_, m) => m !== n) })}>remove this shape</button>
                  </details>
                ))}
                <div className="row">
                  {Object.keys(START).map((k) => <button key={k} onClick={() => put({ shapes: [...shapes, START[k]] })}>add {k}</button>)}
                  <button onClick={() => onChange(setLook(doc, group, name, undefined))}>remove the look</button>
                </div>
              </details>
            )
          })}
        </div>
      ))}
    </>
  )
}
