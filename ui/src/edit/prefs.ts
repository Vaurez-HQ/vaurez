import { broken, type Doc } from './doc'

// What the editor remembers in this browser. Every read survives missing, corrupt, or full local
// storage: the worst case is the defaults, never a crash.
export interface Prefs { autosave: boolean; recent: { root: string; file: string }[]; closed: string[] }
export interface Draft { doc: Doc; stamp: string | null }
const KEY = 'vz-prefs'
const RECENT = 8 // per folder

function get(key: string): string | null {
  try { return localStorage.getItem(key) } catch { return null }
}
function put(key: string, value: string): boolean {
  try { localStorage.setItem(key, value); return true } catch { return false }
}
function drop(key: string) {
  try { localStorage.removeItem(key) } catch { /* storage gone: nothing to drop */ }
}
function parse(text: string | null): any {
  try { return text === null ? null : JSON.parse(text) } catch { return null }
}
const isObject = (v: unknown): v is Record<string, any> => typeof v === 'object' && v !== null && !Array.isArray(v)

export function load(): Prefs {
  const p = parse(get(KEY))
  const ok = isObject(p) ? p : {}
  return {
    autosave: ok.autosave === true,
    recent: Array.isArray(ok.recent) ? ok.recent.filter((r: any) => isObject(r) && typeof r.root === 'string' && typeof r.file === 'string') : [],
    closed: Array.isArray(ok.closed) ? ok.closed.filter((g: unknown) => typeof g === 'string') : [],
  }
}
export const save = (p: Prefs) => put(KEY, JSON.stringify(p))

// `file` opened in the folder `root`: it goes first; the folder keeps its newest 8.
export function recent(p: Prefs, root: string, file: string): Prefs {
  let n = 0
  const all = [{ root, file }, ...p.recent.filter((r) => r.root !== root || r.file !== file)]
  return { ...p, recent: all.filter((r) => r.root !== root || ++n <= RECENT) }
}

export const draftKey = (root: string, file: string) => `vz-draft:${root}:${file}`
export function readDraft(root: string, file: string): Draft | null {
  const key = draftKey(root, file)
  const d = parse(get(key))
  if (isObject(d) && broken(d.doc) === null && (typeof d.stamp === 'string' || d.stamp === null)) return { doc: d.doc as Doc, stamp: d.stamp }
  if (get(key) !== null) drop(key) // unreadable, or not a document the editor can show: dropped, not offered
  return null
}
export const writeDraft = (root: string, file: string, doc: Doc, stamp: string | null) => put(draftKey(root, file), JSON.stringify({ doc, stamp }))
export const clearDraft = (root: string, file: string) => drop(draftKey(root, file))

// What to offer on open: the draft when it differs from the file, and whether the file has changed
// on disk since the draft was made from it.
export function offer(draft: Draft | null, disk: Doc, stamp: string | null): { doc: Doc; stamp: string | null; changed: boolean } | null {
  if (!draft || JSON.stringify(draft.doc) === JSON.stringify(disk)) return null
  return { doc: draft.doc, stamp: draft.stamp, changed: draft.stamp !== stamp } // the draft's stamp: saving a restored draft over a changed file must ask
}

// A name typed by a person, as a file in the folder: trimmed, `.vz.json` added. Null when it cannot
// be one (empty, absolute, a dot part, an empty part). The server stays the authority.
export function fileName(input: string): string | null {
  const s = input.trim()
  if (!s || s.startsWith('/') || s.includes('\\')) return null
  const name = s.endsWith('.vz.json') ? s : `${s}.vz.json`
  return name.split('/').some((p) => !p || p.startsWith('.')) ? null : name
}
