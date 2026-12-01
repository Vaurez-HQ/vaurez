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
}

export function newState(meta: any): State {
  const g = meta.graph
  const s: State = { t: 0, seq: -1, where: {}, blocked: {}, out: {}, pools: {}, vars: {}, gates: {} }
  for (const p of g.pools ?? []) s.pools[p.id] = { busy: {}, failed: [], capacity: p.size }
  for (const v of g.vars ?? []) s.vars[v.name] = v.initial
  for (const b of g.blocks) if ('gate' in b) s.gates[b.id] = b.gate.open
  return s
}

export function applyRow(s: State, r: Row): void {
  const [seq, t, kind, e, b, , res, unit, data] = r
  const k = String(e)
  switch (kind) {
    case 'create':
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
  }
  s.t = t
  s.seq = seq
}
