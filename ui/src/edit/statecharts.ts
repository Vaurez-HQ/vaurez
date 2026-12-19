// Statecharts in the editor (statecharts, stage 3): every edit a pure function from a document to
// a new one, as elements.ts does. Keys are the model file's: an owner's `statecharts`, each with
// `name`, `initial`, `x`, `y` (its entry point), `states`, and `transitions`. Selection keys are
// the paths problems() reports, so a problem selects what it is about.
import type { Doc } from './doc'
import { agentTypes, fresh, nameTaken, type El, type Owner } from './elements'
import { follow } from './follow'

export type Kind = 'state' | 'branch' | 'final'
export const STATE_W = 140, STATE_H = 50 // a new state's size, as the spec's example writes it
export const TRIGGERS = ['timeout', 'rate', 'condition', 'message', 'arrival'] as const
// What a trigger starts with when it is picked: valid at once, and never true for ever.
const START: Record<string, unknown> = { timeout: 1, rate: 1, condition: { code: 'False' }, message: 'go' }

const arr = (v: unknown): El[] => (Array.isArray(v) ? v : [])
const round = (v: number) => Math.round(v)

export const charts = (doc: Doc, owner: Owner): El[] =>
  owner === null ? arr(doc.statecharts) : arr(agentTypes(doc).find((a) => a.name === owner)?.statecharts)
export const states = (c: El): El[] => arr(c.states)
export const transitions = (c: El): El[] => arr(c.transitions)

function withCharts(doc: Doc, owner: Owner, items: El[]): Doc {
  if (owner === null) return { ...doc, statecharts: items }
  return { ...doc, agents: agentTypes(doc).map((a) => (a.name === owner ? { ...a, statecharts: items } : a)) }
}
const editChart = (doc: Doc, owner: Owner, chart: string, fix: (c: El) => El) =>
  withCharts(doc, owner, charts(doc, owner).map((c) => (c.name === chart ? fix(c) : c)))

// Keys: the problem paths of the file.
export const chartKey = (owner: Owner, chart: string) => (owner === null ? `statecharts.${chart}` : `agents.${owner}.statecharts.${chart}`)
export const stateKey = (owner: Owner, chart: string, state: string) => `${chartKey(owner, chart)}.states.${state}`
export const transitionKey = (owner: Owner, chart: string, t: El | { name?: string }, i: number) =>
  `${chartKey(owner, chart)}.transitions${typeof t.name === 'string' ? `.${t.name}` : `[${i}]`}`

export type ChartRef = { owner: Owner; chart: string; state?: string; transition?: { name: string } | { index: number } }
// A selection key, or a problem's `where`, as the chart and the state or transition it names.
export function parseChartKey(key: string): ChartRef | null {
  const m = /^(?:agents\.([^.]+)\.)?statecharts\.([^.[]+)(.*)$/.exec(key)
  if (!m) return null
  const ref: ChartRef = { owner: m[1] ?? null, chart: m[2] }
  const rest = m[3]
  let r
  if ((r = /^\.states\.([^.[]+)/.exec(rest))) ref.state = r[1]
  else if ((r = /^\.transitions\[(\d+)\]/.exec(rest))) ref.transition = { index: +r[1] }
  else if ((r = /^\.transitions\.([^.[]+)/.exec(rest))) ref.transition = { name: r[1] }
  return ref
}
// The index of the transition a key names, or -1.
export function transitionIndex(c: El, ref: { name: string } | { index: number }): number {
  return 'index' in ref ? (ref.index < transitions(c).length ? ref.index : -1) : transitions(c).findIndex((t) => t.name === ref.name)
}

// Names a new chart may not take: its owner's element names (Main's are shared with blocks and pools).
const chartTaken = (doc: Doc, owner: Owner, name: string) => nameTaken(doc, owner, name) || charts(doc, owner).some((c) => c.name === name)

export function addChart(doc: Doc, owner: Owner, x: number, y: number): { doc: Doc; name: string } {
  let name = 'statechart'
  for (let n = 2; chartTaken(doc, owner, name); n++) name = `statechart_${n}`
  const c = { name, initial: 'state', x: round(x), y: round(y), states: [{ name: 'state', x: round(x), y: round(y) + 40, w: STATE_W, h: STATE_H }], transitions: [] }
  return { doc: withCharts(doc, owner, [...charts(doc, owner), c]), name }
}

// A state's box on the canvas: its x, y, w, h (a branch and a final state are small and fixed).
export function box(s: Record<string, any>): { x: number; y: number; w: number; h: number } {
  const kind = s.kind ?? 'state'
  const [w, h] = kind === 'branch' ? [30, 30] : kind === 'final' ? [26, 26] : [typeof s.w === 'number' ? s.w : STATE_W, typeof s.h === 'number' ? s.h : STATE_H]
  return { x: typeof s.x === 'number' ? s.x : 0, y: typeof s.y === 'number' ? s.y : 0, w, h }
}
const descendants = (c: El, name: string): string[] => {
  const out: string[] = []
  const walk = (n: string) => states(c).filter((s) => s.parent === n).forEach((s) => { out.push(s.name); walk(s.name) })
  walk(name)
  return out
}

// The parent a state gets where it stands: the smallest plain state (not itself or one of its own)
// whose box holds the middle of its box. A new parent with no initial takes it; an old one whose
// initial it was takes another child, or none.
function settle(c: El, name: string): El {
  const me = states(c).find((s) => s.name === name)
  if (!me) return c
  const b = box(me)
  const [mx, my] = [b.x + b.w / 2, b.y + b.h / 2]
  const own = new Set([name, ...descendants(c, name)])
  const holders = states(c).filter((s) => (s.kind ?? 'state') === 'state' && !own.has(s.name)).filter((s) => {
    const o = box(s)
    return mx >= o.x && mx <= o.x + o.w && my >= o.y && my <= o.y + o.h
  })
  const parent = holders.sort((a, z) => box(a).w * box(a).h - box(z).w * box(z).h)[0]?.name
  const old = me.parent
  if (parent === old) return c
  let ss = states(c).map((s) => {
    if (s.name !== name) return s
    if (parent === undefined) { const { parent: _, ...rest } = s; return rest as El }
    return { ...s, parent }
  })
  ss = ss.map((s) => {
    if (s.name === parent && s.initial === undefined && me.kind !== 'branch') return { ...s, initial: name }
    if (s.name === old && s.initial === name) {
      const next = ss.find((x) => x.parent === old && x.name !== name && x.kind !== 'branch')?.name
      if (next) return { ...s, initial: next }
      const { initial: _, ...rest } = s
      return rest as El
    }
    return s
  })
  return { ...c, states: ss }
}

export function addState(doc: Doc, owner: Owner, chart: string, kind: Kind, x: number, y: number): { doc: Doc; name: string } {
  const c = charts(doc, owner).find((x) => x.name === chart)!
  const name = fresh(kind, states(c).map((s) => s.name))
  const s: El = { name, ...(kind === 'state' ? {} : { kind }), x: round(x), y: round(y), ...(kind === 'state' ? { w: STATE_W, h: STATE_H } : {}) }
  return { doc: editChart(doc, owner, chart, (c) => settle({ ...c, states: [...states(c), s] }, name)), name }
}

// Moves states and charts' entry points by key. A state's children move with it; each moved state
// then takes the parent it stands in.
export function moveStates(doc: Doc, owner: Owner, to: Record<string, { x: number; y: number }>): Doc {
  return withCharts(doc, owner, charts(doc, owner).map((c) => {
    let out = c
    const at = to[chartKey(owner, c.name)]
    if (at) out = { ...out, x: round(at.x), y: round(at.y) }
    const moved = states(c).filter((s) => to[stateKey(owner, c.name, s.name)])
    if (!moved.length) return out
    const shift: Record<string, [number, number]> = {}
    for (const s of moved) {
      const p = to[stateKey(owner, c.name, s.name)]
      const d: [number, number] = [round(p.x) - box(s).x, round(p.y) - box(s).y]
      shift[s.name] = d
      for (const k of descendants(c, s.name)) if (!to[stateKey(owner, c.name, k)]) shift[k] = d
    }
    out = { ...out, states: states(out).map((s) => (shift[s.name] ? { ...s, x: box(s).x + shift[s.name][0], y: box(s).y + shift[s.name][1] } : s)) }
    for (const s of moved) out = settle(out, s.name)
    return out
  }))
}

// One field of a state, the chart, or a transition; undefined removes the key.
const put = (e: El, key: string, value: unknown): El => {
  if (value !== undefined) return { ...e, [key]: value }
  const { [key]: _, ...rest } = e
  return rest as El
}
export const setChart = (doc: Doc, owner: Owner, chart: string, key: string, value: unknown) =>
  editChart(doc, owner, chart, (c) => put(c, key, value))
export const setState = (doc: Doc, owner: Owner, chart: string, name: string, key: string, value: unknown) =>
  editChart(doc, owner, chart, (c) => ({ ...c, states: states(c).map((s) => (s.name === name ? put(s, key, value) : s)) }))
export const setTransition = (doc: Doc, owner: Owner, chart: string, i: number, key: string, value: unknown) =>
  editChart(doc, owner, chart, (c) => ({ ...c, transitions: transitions(c).map((t, j) => (j === i ? put(t, key, value) : t)) }))

// A new trigger keeps the transition's other keys and gets its own value, written after `trigger`.
export function setTransitionTrigger(doc: Doc, owner: Owner, chart: string, i: number, trigger: string): Doc {
  return editChart(doc, owner, chart, (c) => ({
    ...c,
    transitions: transitions(c).map((t, j) => {
      if (j !== i) return t
      const out: El = {} as El
      for (const [k, v] of Object.entries(t)) if (!(TRIGGERS as readonly string[]).includes(k)) out[k] = v
      out.trigger = trigger
      const ordered: El = {} as El
      for (const k of ['name', 'from', 'to', 'trigger']) if (k in out) ordered[k] = out[k]
      if (trigger in START) ordered[trigger] = t[trigger] ?? START[trigger]
      for (const [k, v] of Object.entries(out)) if (!(k in ordered)) ordered[k] = v
      return ordered
    }),
  }))
}

// A transition from one state to another; from a state to itself it is internal. Out of a branch,
// the first is its default, and each one after is a condition put before the default.
export function addTransition(doc: Doc, owner: Owner, chart: string, from: string, to: string): { doc: Doc; name: string } {
  const c = charts(doc, owner).find((x) => x.name === chart)!
  const name = fresh('transition', transitions(c).map((t) => t.name).filter((n) => typeof n === 'string'))
  const src = states(c).find((s) => s.name === from)
  let ts = transitions(c)
  if (src?.kind === 'branch') {
    const out = ts.filter((t) => t.from === from)
    if (!out.length) ts = [...ts, { name, from, to, default: true }]
    else {
      const at = ts.findIndex((t) => t.from === from && t.default === true)
      const t = { name, from, to, condition: { code: 'False' } }
      ts = at < 0 ? [...ts, t] : [...ts.slice(0, at), t, ...ts.slice(at)]
    }
  } else if (from === to) ts = [...ts, { name, from, to, trigger: 'rate', rate: 1, internal: true }]
  else ts = [...ts, { name, from, to, trigger: 'timeout', timeout: 1 }]
  return { doc: editChart(doc, owner, chart, (c) => ({ ...c, transitions: ts })), name }
}

// Names follow: parents, initials (the state's parent's and the chart's), and transitions' ends.
export function renameState(doc: Doc, owner: Owner, chart: string, old: string, name: string): Doc {
  const r = (v: unknown) => (v === old ? name : v)
  const out = editChart(doc, owner, chart, (c) => ({
    ...c,
    ...(c.initial === old ? { initial: name } : {}),
    states: states(c).map((s) => {
      let out = s.name === old ? { ...s, name } : s
      if (s.parent === old) out = { ...out, parent: name }
      if (s.initial === old) out = { ...out, initial: name }
      return out
    }),
    transitions: transitions(c).map((t) => (t.from === old || t.to === old ? { ...t, from: r(t.from), to: r(t.to) } : t)),
  }))
  return owner === null ? out : follow(out, { state: chart, chart, agent: owner }, old, name) // a chart series counting agents in it
}
export const renameChart = (doc: Doc, owner: Owner, old: string, name: string) => {
  const out = editChart(doc, owner, old, (c) => ({ ...c, name }))
  return owner === null ? out : follow(out, { statechart: old, agent: owner }, old, name)
}
export const chartNameTaken = chartTaken

// Removes states with their children and every transition that touches them. An initial that
// named one moves on to the first state left at that level, or goes.
export function removeStates(doc: Doc, owner: Owner, chart: string, names: string[]): Doc {
  return editChart(doc, owner, chart, (c) => {
    const gone = new Set(names.flatMap((n) => [n, ...descendants(c, n)]))
    const left = states(c).filter((s) => !gone.has(s.name))
    const firstAt = (parent: unknown) => left.find((s) => s.parent === parent && s.kind !== 'branch')?.name
    const ss = left.map((s) => (gone.has(s.initial) ? put(s, 'initial', firstAt(s.name)) : s))
    let out: El = { ...c, states: ss, transitions: transitions(c).filter((t) => !gone.has(t.from) && !gone.has(t.to)) }
    if (gone.has(c.initial)) out = put(out, 'initial', firstAt(undefined))
    return out
  })
}
export const removeTransitions = (doc: Doc, owner: Owner, chart: string, indexes: number[]) =>
  editChart(doc, owner, chart, (c) => ({ ...c, transitions: transitions(c).filter((_, i) => !indexes.includes(i)) }))
export const removeChart = (doc: Doc, owner: Owner, chart: string) => withCharts(doc, owner, charts(doc, owner).filter((c) => c.name !== chart))

// What the canvas draws of an owner's statecharts. A state's depth (1 at the top) orders it over
// its parent; a transition's offset bends parallel ones apart; an internal transition is a loop
// drawn on its state, not an edge.
export interface ChartNode {
  id: string; kind: 'entry' | Kind; x: number; y: number; w: number; h: number; depth: number
  label: string; fill?: string; composite: boolean; loops: { key: string; trigger: string; label: string }[]
}
export interface ChartEdge { id: string; kind: 'entry' | 'initial' | 'transition'; source: string; target: string; trigger?: string; label?: string; offset: number; index?: number }

export function chartView(doc: Doc, owner: Owner): { nodes: ChartNode[]; edges: ChartEdge[] } {
  const nodes: ChartNode[] = [], edges: ChartEdge[] = []
  for (const c of charts(doc, owner)) {
    const ss = states(c)
    const names = new Set(ss.map((s) => s.name))
    const depth = (s: El): number => {
      let d = 1, p = s.parent
      for (const seen = new Set<string>(); typeof p === 'string' && names.has(p) && !seen.has(p); d++) { seen.add(p); p = ss.find((x) => x.name === p)?.parent }
      return d
    }
    const first = ss.find((s) => s.name === c.initial)
    const ck = chartKey(owner, c.name)
    nodes.push({ id: ck, kind: 'entry', x: typeof c.x === 'number' ? c.x : box(first ?? {}).x, y: typeof c.y === 'number' ? c.y : box(first ?? {}).y - 40,
      w: 14, h: 14, depth: 0, label: c.name, composite: false, loops: [] })
    if (first) edges.push({ id: `${ck}#entry`, kind: 'entry', source: ck, target: stateKey(owner, c.name, first.name), offset: 0 })
    for (const s of ss) {
      const loops = transitions(c).map((t, i) => [t, i] as const).filter(([t]) => t.internal === true && t.from === s.name)
        .map(([t, i]) => ({ key: transitionKey(owner, c.name, t, i), trigger: String(t.trigger ?? ''), label: typeof t.name === 'string' ? t.name : '' }))
      const kind = (['state', 'branch', 'final'].includes(s.kind) ? s.kind : 'state') as Kind
      nodes.push({ id: stateKey(owner, c.name, s.name), kind, ...box(s), depth: depth(s), label: s.name,
        ...(typeof s.fill === 'string' ? { fill: s.fill } : {}), composite: ss.some((x) => x.parent === s.name), loops })
    }
    for (const s of ss) {
      if (typeof s.initial === 'string' && names.has(s.initial)) {
        const k = stateKey(owner, c.name, s.name)
        edges.push({ id: `${k}#initial`, kind: 'initial', source: k, target: stateKey(owner, c.name, s.initial), offset: 0 })
      }
    }
    const ts = transitions(c).map((t, i) => [t, i] as const).filter(([t]) => t.internal !== true && names.has(t.from) && names.has(t.to))
    for (const [t, i] of ts) {
      const same = ts.filter(([u]) => (u.from === t.from && u.to === t.to) || (u.from === t.to && u.to === t.from))
      const n = same.findIndex(([, j]) => j === i)
      const offset = same.length > 1 ? (n - (same.length - 1) / 2) * 70 * (t.from <= t.to ? 1 : -1) : 0
      edges.push({ id: transitionKey(owner, c.name, t, i), kind: 'transition', source: stateKey(owner, c.name, t.from), target: stateKey(owner, c.name, t.to),
        trigger: t.default === true ? 'default' : typeof t.trigger === 'string' ? t.trigger : typeof t.condition === 'object' ? 'condition' : undefined,
        label: typeof t.name === 'string' ? t.name : undefined, offset, index: i })
    }
  }
  return { nodes, edges }
}

// A state's new box, then parents settled again where it could change them: the state itself, its
// children, and every state whose middle stands in its old or new box.
export function resizeState(doc: Doc, owner: Owner, chart: string, name: string, b: { x: number; y: number; w: number; h: number }): Doc {
  return editChart(doc, owner, chart, (c) => {
    const me = states(c).find((s) => s.name === name)
    if (!me) return c
    const inside = (s: El, o: { x: number; y: number; w: number; h: number }) => {
      const m = box(s)
      const [mx, my] = [m.x + m.w / 2, m.y + m.h / 2]
      return mx >= o.x && mx <= o.x + o.w && my >= o.y && my <= o.y + o.h
    }
    const nb = { x: round(b.x), y: round(b.y), w: round(b.w), h: round(b.h) }
    const old = box(me)
    let out: El = { ...c, states: states(c).map((s) => (s.name === name ? { ...s, ...nb } : s)) }
    const touched = states(out).filter((s) => s.name === name || s.parent === name || inside(s, old) || inside(s, nb))
    // bigger first, so a container settles before what it holds
    for (const s of touched.sort((a, z) => box(z).w * box(z).h - box(a).w * box(a).h)) out = settle(out, s.name)
    return out
  })
}

// The dashed arrow that marks a composite's initial child, in canvas units: from a dot just above
// and left of the child's top left corner to the child's edge, toward its corner, so it never
// crosses the child's name in the middle.
export function initialArrow(child: { x: number; y: number; w: number; h: number }): { from: { x: number; y: number }; to: { x: number; y: number } } {
  const from = { x: child.x - 22, y: child.y - 18 }
  const aim = { x: child.x + Math.min(16, child.w / 4), y: child.y + Math.min(12, child.h / 4) } // a point just inside the corner
  // where the segment from `from` toward `aim` meets the box: on its top edge or its left edge
  const dx = aim.x - from.x, dy = aim.y - from.y
  const tTop = (child.y - from.y) / dy, tLeft = (child.x - from.x) / dx
  const t = Math.max(tTop, tLeft) // the later of the two crossings is the one on the box
  return { from, to: { x: from.x + dx * t, y: from.y + dy * t } }
}
