// The properties of one shape. Each row is a value and a `js` switch: on, the property is a
// JavaScript expression the replay works out each frame; off, a constant. The editor itself
// never runs an expression: it shows the text, and the floor draws the property's default.
import type { Doc } from './doc'
import { blocks, pools } from './doc'
import type { Shape } from './space'
import { asNumber, Text } from './Widgets'

type Kind = 'number' | 'bool' | 'colour' | 'text'
type Row = [name: string, kind: Kind, hint: string]
const OWN: Record<string, Row[]> = {
  rect: [['w', 'number', '1'], ['h', 'number', '1'], ['radius', 'number', '0']],
  oval: [['w', 'number', '1'], ['h', 'number', '1']],
  text: [['text', 'text', ''], ['size', 'number', '1']],
  image: [['w', 'number', '1'], ['h', 'number', '1']],
  chart: [['w', 'number', '1'], ['h', 'number', '1']],
  line: [['closed', 'bool', 'false']], polyline: [['closed', 'bool', 'false']], group: [],
}
const MAIN: Row[] = [['x', 'number', '0'], ['y', 'number', '0'], ['fill', 'colour', 'the kind\'s own'], ['stroke', 'colour', 'the kind\'s own']]
const MORE: Row[] = [['rotation', 'number', '0, in degrees'], ['scale', 'number', '1'], ['opacity', 'number', '1'], ['visible', 'bool', 'true'],
  ['stroke_width', 'number', '1.5, in pixels'], ['z', 'number', '0; above 100 is over the figures'], ['repeat', 'number', 'once; copies know their index i']]
const isJs = (v: unknown): v is { js: string } => typeof v === 'object' && v !== null && typeof (v as any).js === 'string'
export const hasJsProp = (sh: Shape): boolean => Object.values(sh).some(isJs)

function Prop({ sh, row: [name, kind, hint], set }: { sh: Shape; row: Row; set: (patch: Record<string, any>) => void }) {
  const v = sh[name]
  const js = isJs(v)
  const put = (value: any) => set({ [name]: value })
  // switching to js starts from the constant, written as JavaScript
  const toggle = () => put(js ? undefined : { js: v === undefined ? (kind === 'colour' || kind === 'text' ? '""' : kind === 'bool' ? 'true' : '0') : JSON.stringify(v) })
  return (
    <div className="field">
      <div className="field-name">
        <span>{name}</span>
        <button className={`py${js ? ' on' : ''}`} title="write this property as JavaScript, worked out on every frame of the replay" aria-label={`${name} as JavaScript`} onClick={toggle}>js</button>
      </div>
      {js
        ? <Text mono lines={2} value={v.js} parse={(s) => (s.trim() ? { js: s } : undefined)} onCommit={put} placeholder="JavaScript, e.g. s.pool('staff').busy > 2 ? 'crimson' : 'teal'" />
        : kind === 'bool'
          ? <input type="checkbox" aria-label={name} checked={typeof v === 'boolean' ? v : hint === 'true'} onChange={(e) => put(String(e.target.checked) === hint ? undefined : e.target.checked)} />
          : kind === 'number'
            ? <Text number value={typeof v === 'number' ? String(v) : ''} parse={asNumber} onCommit={put} placeholder={`default: ${hint}`} />
            : <Text value={typeof v === 'string' ? v : v === null ? 'none' : ''} parse={(s) => (s.trim() === '' ? undefined : kind === 'colour' && s.trim() === 'none' ? null : s)} onCommit={put}
                placeholder={kind === 'colour' ? `a colour, or none; default: ${hint}` : hint} />}
    </div>
  )
}

export function ShapeFields({ doc, sh, set }: { doc: Doc; sh: Shape; set: (patch: Record<string, any>) => void }) {
  const of: Record<string, string> = sh.kind === 'chart' && typeof sh.of === 'object' && sh.of ? sh.of : {}
  const [what, id] = Object.entries(of)[0] ?? ['pool', '']
  const names: Record<string, string[]> = {
    pool: pools(doc).map((p) => p.id), block: blocks(doc).map((b) => b.id),
    out: blocks(doc).filter((b) => b.type === 'Sink').map((b) => b.id),
    var: Array.isArray(doc.vars) ? doc.vars.map((v: any) => v?.name).filter((n: unknown) => typeof n === 'string') : [],
    population: Array.isArray(doc.populations) ? doc.populations.map((p: any) => p?.name).filter((n: unknown) => typeof n === 'string') : [],
    data: Array.isArray(doc.data) ? doc.data.map((d: any) => d?.name).filter((n: unknown) => typeof n === 'string') : [],
  }
  return (
    <>
      {sh.kind === 'chart' && (
        <div className="field">
          <div className="field-name"><span>shows</span></div>
          <div className="row">
            <select aria-label="chart of" value={what} onChange={(e) => set({ of: { [e.target.value]: names[e.target.value][0] ?? '' } })}>
              <option value="pool">a pool's busy units</option><option value="block">a block's contents</option><option value="out">an exit's count</option><option value="var">a variable</option><option value="population">a population's size</option><option value="data">a data element</option>
            </select>
            <select aria-label="chart id" value={id} onChange={(e) => set({ of: { [what]: e.target.value } })}>
              {[...new Set([id, ...(names[what] ?? [])])].filter(Boolean).map((n) => <option key={n}>{n}</option>)}
            </select>
          </div>
        </div>
      )}
      {sh.kind === 'text' && (
        <div className="field">
          <div className="field-name"><span>align</span></div>
          <select aria-label="align" value={typeof sh.align === 'string' ? sh.align : 'left'} onChange={(e) => set({ align: e.target.value === 'left' ? undefined : e.target.value })}>
            <option>left</option><option>center</option><option>right</option>
          </select>
        </div>
      )}
      {[...(OWN[sh.kind] ?? []), ...MAIN].map((row) => <Prop key={row[0]} sh={sh} row={row} set={set} />)}
      <details open={MORE.some(([n]) => n in sh) || 'on_click' in sh || 'id' in sh}>
        <summary>More</summary>
        {MORE.map((row) => <Prop key={row[0]} sh={sh} row={row} set={set} />)}
        <div className="field">
          <div className="field-name"><span>on_click</span></div>
          <Text mono lines={2} value={typeof sh.on_click === 'string' ? sh.on_click : ''} parse={(s) => s.trim() || undefined} onCommit={(v) => set({ on_click: v })} placeholder="JavaScript run on a click in the replay, e.g. view.chart('lab')" />
        </div>
        <div className="field">
          <div className="field-name"><span>id</span></div>
          <Text mono value={typeof sh.id === 'string' ? sh.id : ''} parse={(s) => s.trim() || undefined} onCommit={(v) => set({ id: v })} placeholder="a name for messages" />
        </div>
      </details>
    </>
  )
}
