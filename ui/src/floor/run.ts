// What a drawing's JavaScript can read: `s` the run at the moment on screen, `e` an entity,
// `u` a resource unit. All read only, all built from the replay state, so a scrub gives the
// same values as playing to that time.
import type { State } from '../replay'
import type { Figure, Scene, Unit } from './scene'

export interface E { id: number; type: string | null; block: string | null; population: string | null; x?: number; y?: number; heading?: number; since: number; created: number; blocked: boolean; walking: boolean; holding: string[]; [attr: string]: any }
export interface U { index: number; pool: string; busy: boolean; holder: number | null; failed: boolean; x?: number; y?: number }
export interface S {
  t: number
  block(id: string): { contents: number; entities: E[]; blocked: number; open: boolean | undefined }
  pool(id: string): { busy: number; capacity: number; failed: number; units: U[] }
  var(name: string): any
  out(id: string): number
}
export interface Run { s: S; entity(k: number | string): E; unit(pool: string, index: number): U }

export function runView(meta: { graph: any }, state: State, t: number, sc: Scene): Run {
  const blocks = new Set<string>(meta.graph.blocks.map((b: any) => b.id))
  const fig = new Map<number, Figure>(sc.figures.map((f) => [f.eid, f]))
  const at = new Map<string, Unit>(sc.units.map((u) => [`${u.pool} ${u.index}`, u]))
  const es = new Map<string, E>()
  let inBlock: Map<string, string[]> | null = null
  let held: Map<number, string[]> | null = null

  const holding = (eid: number) => {
    if (!held) {
      held = new Map()
      for (const id in state.pools) for (const e of Object.values(state.pools[id].busy)) held.set(e, [...(held.get(e) ?? []), id])
    }
    return held.get(eid) ?? []
  }
  const entity = (key: number | string): E => {
    const k = String(key)
    let e = es.get(k)
    if (!e) {
      const [type, attrs, created, since, population = null] = state.floor?.ent[k] ?? [null, {}, 0, 0]
      const f = fig.get(Number(k))
      const w = state.where[k]
      // The names below win over a traced attribute of the same name.
      e = Object.freeze({ ...attrs, id: Number(k), type, block: typeof w === 'string' ? w : null, x: f?.x, y: f?.y, heading: f?.heading,
        since, created, population, blocked: k in state.blocked, walking: f?.walking ?? false, holding: holding(Number(k)) })
      es.set(k, e)
    }
    return e
  }
  const unit = (pool: string, index: number): U => {
    const p = state.pools[pool]
    const holder = p?.busy[String(index)]
    const u = at.get(`${pool} ${index}`)
    return Object.freeze({ index, pool, busy: holder !== undefined, holder: holder ?? null, failed: !!p?.failed.includes(index), x: u?.x, y: u?.y })
  }
  const s: S = Object.freeze({
    t,
    block(id: string) {
      if (!blocks.has(id)) throw new Error(`no block "${id}"`)
      if (!inBlock) {
        inBlock = new Map()
        for (const k in state.where) {
          const w = state.where[k]
          if (typeof w === 'string') inBlock.set(w, [...(inBlock.get(w) ?? []), k])
        }
      }
      const ks = inBlock.get(id) ?? []
      return { contents: ks.length, get entities() { return ks.map(entity) }, blocked: Object.values(state.blocked).filter((b) => b === id).length, open: state.gates[id] }
    },
    pool(id: string) {
      const p = state.pools[id]
      if (!p) throw new Error(`no pool "${id}"`)
      const size: number = meta.graph.pools.find((q: any) => q.id === id).size
      return { busy: Object.keys(p.busy).length, capacity: p.capacity, failed: p.failed.length, get units() { return Array.from({ length: size }, (_, i) => unit(id, i)) } }
    },
    var(name: string) {
      if (!(name in state.vars)) throw new Error(`no variable "${name}"`)
      return state.vars[name]
    },
    out: (id: string) => state.out[id] ?? 0,
  })
  return { s, entity, unit }
}
