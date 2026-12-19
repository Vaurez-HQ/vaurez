// Port of src/vz/serve/state.py: new_state and apply. Keep line for line.
export type Data = Record<string, any> | null
// [seq, t, kind, entity, block, port, resource, unit, data]
export type Row = [number, number, string, number | null, string | null, string | null, string | null, number | null, Data]
export type Where = string | null | ['batch', number]
export interface Pool { busy: Record<string, number>; failed: number[]; capacity: number }
export interface State {
  t: number
  seq: number
  where: Record<string, Where>
  blocked: Record<string, string | null>
  out: Record<string, number>
  pools: Record<string, Pool>
  vars: Record<string, any>
  gates: Record<string, boolean>
  floor?: Floor
  agents?: Record<string, string> // agent -> its population; only when the header lists populations
  // only when the header lists statecharts: population -> chart -> leaf -> count, and agent -> chart -> its leaf
  charts?: Record<string, Record<string, Record<string, number>>>
  chart_of?: Record<string, Record<string, string>>
  // only when the header lists data elements: per element, pooled over owners, the values added so
  // far, their sum, and the last x and v
  data?: Record<string, { n: number; sum: number; x: number | null; v: number | null }>
}
// A location in a move row: a place id, a point along a path, or a point off every path.
export type Loc = string | { path: string; at: number } | { x: number; y: number }
// [t0, time, from, to, paths, block, cut, had]; cut: null, or the t the walk was cut short;
// had: the slot it stood on at `from`, or null. An agent's walk has no block and may end at a point.
export type Walk = [number, number, Loc, Loc, string[], string | null, number | null, number | null]
export interface Floor {
  of: Record<string, string>
  lines: string[]
  at: Record<string, string>
  key: Record<string, number>
  slot: Record<string, number>
  used: Record<string, Record<string, string>>
  walk: Record<string, Walk>
  // type, attrs, created, since (in its block), and an agent's population
  ent: Record<string, [string | null, Record<string, any>, number, number] | [string | null, Record<string, any>, number, number, string]>
  pos?: Record<string, Loc> // an agent standing where no place is; only when the header lists populations
}

export function newState(meta: any): State {
  const g = meta.graph
  const s: State = { t: 0, seq: -1, where: {}, blocked: {}, out: {}, pools: {}, vars: {}, gates: {} }
  for (const p of g.pools ?? []) s.pools[p.id] = { busy: {}, failed: [], capacity: p.size }
  for (const v of g.vars ?? []) s.vars[v.name] = v.initial
  for (const b of g.blocks) if ('gate' in b) s.gates[b.id] = b.gate.open
  if ('space' in g) {
    const f: Floor = { of: {}, lines: [], at: {}, key: {}, slot: {}, used: {}, walk: {}, ent: {} }
    for (const b of g.blocks) if (b.place) f.of[b.id] = b.place
    for (const p of g.space.places ?? []) if (p.kind === 'line') f.lines.push(p.id)
    s.floor = f
  }
  if (g.populations?.length) {
    s.agents = {}
    if (s.floor) s.floor.pos = {}
  }
  if (g.statecharts) {
    s.charts = {}
    for (const p of g.populations ?? []) {
      const cs = g.statecharts[p.agent]
      if (!cs) continue
      s.charts[p.name] = {}
      for (const [c, leaves] of Object.entries(cs as Record<string, string[]>)) s.charts[p.name][c] = Object.fromEntries(leaves.map((l) => [l, 0]))
    }
    s.chart_of = {}
  }
  if (g.data?.length) s.data = Object.fromEntries(g.data.map((d: any) => [d.name, { n: 0, sum: 0, x: null, v: null }]))
  return s
}

// Statecharts: the count of each population's agents in each leaf state, and each agent's leaf.
function chartRow(s: State, r: Row): void {
  const [, , kind, e, b, , , , data] = r
  if (b !== null) return
  const k = String(e)
  const of = s.chart_of!
  if (kind === 'create') {
    const counts = s.charts![data!.population]
    if (!counts) return
    const held: Record<string, string> = {}
    for (const c in counts) {
      held[c] = data!.attrs[c]
      counts[c][held[c]] += 1
    }
    of[k] = held
  } else if (kind === 'attr' && k in of) {
    const counts = s.charts![s.agents![k]]
    for (const [c, leaf] of Object.entries(data!)) {
      if (!(c in of[k])) continue
      counts[c][of[k][c]] -= 1
      counts[c][leaf as string] += 1
      of[k][c] = leaf as string
    }
  } else if (kind === 'destroy' && k in of) {
    const counts = s.charts![s.agents![k]]
    for (const [c, leaf] of Object.entries(of[k])) counts[c][leaf] -= 1
    delete of[k]
  }
}

function leave(f: Floor, k: string): void {
  const place = f.at[k]
  delete f.at[k]
  delete f.key[k]
  const i = f.slot[k]
  delete f.slot[k]
  if (i !== undefined) delete f.used[place][String(i)]
}

function arrive(f: Floor, k: string, place: string, key: number): void {
  leave(f, k)
  f.at[k] = place
  f.key[k] = key
  if (!f.lines.includes(place)) {
    const used = (f.used[place] ??= {})
    let i = 0
    while (String(i) in used) i++
    used[String(i)] = k
    f.slot[k] = i
  }
}

function copy(f: Floor, k: string, src: string, t: number): void {
  if (src in f.at) arrive(f, k, f.at[src], t)
  else if (src in f.walk) f.walk[k] = [...f.walk[src]]
}

function floorRow(f: Floor, r: Row): void {
  const [, t, kind, e, b, , , , data] = r
  const k = String(e)
  if (kind === 'create' && b === null && 'population' in data!) { // an agent: no block, maybe a place or a point
    f.ent[k] = [data!.type ?? null, { ...(data!.attrs ?? {}) }, t, t, data!.population]
    const at = data!.at
    if (typeof at === 'string') arrive(f, k, at, t)
    else if (at != null) f.pos![k] = at
    return
  }
  if (kind === 'move' && b === null) { // an agent's walk: no block, to a place or a point
    const had = f.at[k] === data!.from ? (f.slot[k] ?? null) : null
    f.walk[k] = [t, data!.time, data!.from, data!.to, data!.paths, null, null, had]
    if (typeof data!.to === 'string') {
      delete f.pos![k]
      arrive(f, k, data!.to, t + data!.time)
    } else {
      leave(f, k)
      f.pos![k] = data!.to
    }
    return
  }
  switch (kind) {
    case 'create':
      f.ent[k] = [data!.type ?? null, { ...(data!.attrs ?? {}) }, t, t]
      if (data!.clone_of != null) copy(f, k, String(data!.clone_of), t)
      else if (b !== null && b in f.of) arrive(f, k, f.of[b], t)
      break
    case 'attr':
      if (k in f.ent && data) Object.assign(f.ent[k][1], data)
      break
    case 'enter': {
      if (k in f.ent) f.ent[k][3] = t
      const place = b === null ? undefined : f.of[b]
      if (place !== undefined && f.at[k] !== place) {
        delete f.walk[k]
        arrive(f, k, place, t)
      }
      break
    }
    case 'move':
      f.walk[k] = [t, data!.time, data!.from, data!.to, data!.paths, b, null, f.at[k] === data!.from ? (f.slot[k] ?? null) : null]
      arrive(f, k, data!.to, t + data!.time)
      break
    case 'exit': {
      const w = f.walk[k]
      if (w !== undefined && w[5] === b && w[6] === null) {
        if (t < w[0] + w[1]) {
          w[6] = t
          leave(f, k)
        } else delete f.walk[k]
      }
      break
    }
    case 'batch': {
      const into = String(data!.into)
      if (!(into in f.at) && !(into in f.walk)) copy(f, into, k, t)
      leave(f, k)
      delete f.walk[k]
      break
    }
    case 'unbatch':
      if (k in f.ent) f.ent[k][3] = t
      copy(f, k, String(data!.from), t)
      break
    case 'destroy':
    case 'drop':
      leave(f, k)
      delete f.walk[k]
      delete f.ent[k]
      if (f.pos) delete f.pos[k]
      break
  }
}

export function applyRow(s: State, r: Row): void {
  const [seq, t, kind, e, b, , res, unit, data] = r
  const k = String(e)
  switch (kind) {
    case 'create':
      if (b !== null) s.where[k] = b
      else {
        s.agents![k] = data!.population // an agent: in a population, not in a block
        if (s.charts) chartRow(s, r)
      }
      break
    case 'enter':
      s.where[k] = b
      break
    case 'exit':
      s.where[k] = null
      delete s.blocked[k]
      break
    case 'batch':
      s.where[k] = ['batch', data!.into]
      break
    case 'unbatch':
      s.where[k] = b
      break
    case 'destroy':
    case 'drop':
      delete s.where[k]
      if (b === null && s.charts) chartRow(s, r) // before the agent leaves `agents`: its population is read there
      if (b === null && s.agents) delete s.agents[k]
      if (b !== null) s.out[b] = (s.out[b] ?? 0) + 1
      delete s.blocked[k]
      break
    case 'block':
      s.blocked[k] = b
      break
    case 'unblock':
      delete s.blocked[k]
      break
    case 'seize':
      s.pools[res!].busy[String(unit)] = e!
      break
    case 'release':
      delete s.pools[res!].busy[String(unit)]
      break
    case 'fail':
      s.pools[res!].failed.push(unit!)
      break
    case 'repair': {
      const f = s.pools[res!].failed
      f.splice(f.indexOf(unit!), 1)
      break
    }
    case 'capacity':
      s.pools[res!].capacity = data!.capacity
      break
    case 'var':
      s.vars[data!.name] = data!.value
      break
    case 'gate':
      s.gates[b!] = data!.open
      break
    case 'attr':
      if (s.charts) chartRow(s, r)
      break
    case 'custom': {
      const d = b === null && s.data && data && typeof data.data === 'string' ? s.data[data.data] : undefined
      if (d) {
        d.x = data!.x ?? null
        d.v = data!.v
        if (data!.v !== null) { // an Output of null adds no value
          d.n += 1
          d.sum += data!.v
        }
      }
      break
    }
  }
  if (s.floor) floorRow(s.floor, r)
  s.t = t
  s.seq = seq
}
