// The shipped Kanjurmarg and Bass gained data elements and charts in Phase 10 stage 1, which the
// editor gains in stage 3. Until then, the tests that build them in the editor type the file
// without those parts, and compare rows with the data rows left out (seq renumbered per replication).

// The model document without `data`, `charts`, the untraced vars named in `vars`, and each body
// line that holds `marker` (the lines that feed the data elements).
export function withoutData(doc: any, marker: string, vars: string[] = []) {
  const out = structuredClone(doc)
  delete out.data
  delete out.charts
  out.vars = (out.vars ?? []).filter((v: any) => !vars.includes(v.name))
  const keep = (l: string) => !l.includes(marker)
  for (const f of out.functions ?? []) {
    if (Array.isArray(f.body)) f.body = f.body.filter(keep)
    else if (typeof f.body === 'string') f.body = f.body.split('\n').filter(keep).join('\n')
  }
  return out
}

// Python: rows(t) as tuples with the data read as JSON, data element rows left out, seq renumbered.
export const PLAIN_ROWS = `
def plain(t):
    from vz.core.trace import meta, rows
    names = {d["name"] for d in meta(t)["graph"].get("data", [])}
    out, seq, last = [], 0, None
    for r in rows(t):
        d = json.loads(r[9]) if r[9] else None
        if r[3] == "custom" and isinstance(d, dict) and d.get("data") in names:
            continue
        if r[0] != last:
            seq, last = 0, r[0]
        out.append((r[0], seq, *r[2:9], d))
        seq += 1
    return out
`
