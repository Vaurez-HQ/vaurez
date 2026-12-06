import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { clearDraft, draftKey, fileName, load, offer, readDraft, recent, save, writeDraft } from './prefs'

// A stand-in for the browser's local storage; `full` makes every write throw, as a full quota does.
function fake() {
  const m = new Map<string, string>()
  const s = {
    full: false,
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => { if (s.full) throw new Error('QuotaExceededError'); m.set(k, v) },
    removeItem: (k: string) => { m.delete(k) },
  }
  return s
}
let store: ReturnType<typeof fake>
beforeEach(() => { store = fake(); vi.stubGlobal('localStorage', store) })
afterEach(() => vi.unstubAllGlobals())

const doc = (n: number) => ({ vz_model: 1, name: 'm', blocks: [{ id: `b${n}`, type: 'Sink' }], connections: [] }) as any

test('prefs: defaults when missing, corrupt, of the wrong shape, or storage is gone', () => {
  const plain = { autosave: false, recent: [], closed: [] }
  expect(load()).toEqual(plain)
  store.setItem('vz-prefs', '{not json')
  expect(load()).toEqual(plain)
  store.setItem('vz-prefs', JSON.stringify({ autosave: 'yes', recent: [3, { root: 'r', file: 'a.vz.json' }], closed: 'x' }))
  expect(load()).toEqual({ autosave: false, recent: [{ root: 'r', file: 'a.vz.json' }], closed: [] })
  vi.stubGlobal('localStorage', undefined)
  expect(load()).toEqual(plain)
  expect(save({ ...plain, autosave: true })).toBe(false)
})

test('prefs: save then load; a full storage says no and does not throw', () => {
  save({ autosave: true, recent: [], closed: ['Flow'] })
  expect(load()).toEqual({ autosave: true, recent: [], closed: ['Flow'] })
  store.full = true
  expect(save({ autosave: false, recent: [], closed: [] })).toBe(false)
  expect(load().autosave).toBe(true)
})

test('recent: newest first, no repeats, at most 8 per folder, other folders kept', () => {
  let p = load()
  p = recent(p, '/other', 'x.vz.json')
  for (let i = 0; i < 10; i++) p = recent(p, '/r', `f${i}.vz.json`)
  p = recent(p, '/r', 'f5.vz.json')
  const mine = p.recent.filter((r) => r.root === '/r').map((r) => r.file)
  expect(mine).toEqual(['f5', 'f9', 'f8', 'f7', 'f6', 'f4', 'f3', 'f2'].map((f) => `${f}.vz.json`))
  expect(p.recent).toContainEqual({ root: '/other', file: 'x.vz.json' })
})

test('drafts: keyed by folder and file; write, read, clear', () => {
  expect(draftKey('/r', 'a.vz.json')).toBe('vz-draft:/r:a.vz.json')
  expect(readDraft('/r', 'a.vz.json')).toBeNull()
  expect(writeDraft('/r', 'a.vz.json', doc(1), '5')).toBe(true)
  expect(readDraft('/r', 'a.vz.json')).toEqual({ doc: doc(1), stamp: '5' })
  expect(readDraft('/r', 'b.vz.json')).toBeNull()
  clearDraft('/r', 'a.vz.json')
  expect(readDraft('/r', 'a.vz.json')).toBeNull()
})

test('drafts: not JSON, or not a document the editor can show, is dropped; a full storage says no', () => {
  store.setItem(draftKey('/r', 'a.vz.json'), '{"doc": ')
  expect(readDraft('/r', 'a.vz.json')).toBeNull()
  expect(store.getItem(draftKey('/r', 'a.vz.json'))).toBeNull()
  for (const bad of [[1], { blocks: 'x' }, { blocks: [{ id: 'a' }, { id: 'a' }] }]) {
    store.setItem(draftKey('/r', 'a.vz.json'), JSON.stringify({ doc: bad, stamp: '5' }))
    expect(readDraft('/r', 'a.vz.json')).toBeNull()
  }
  store.full = true
  expect(writeDraft('/r', 'a.vz.json', doc(1), null)).toBe(false)
})

test('offer: nothing when no draft or it matches the file; says when the file changed since', () => {
  expect(offer(null, doc(1), '5')).toBeNull()
  expect(offer({ doc: doc(1), stamp: '5' }, doc(1), '5')).toBeNull()
  expect(offer({ doc: doc(2), stamp: '5' }, doc(1), '5')).toEqual({ doc: doc(2), stamp: '5', changed: false })
  expect(offer({ doc: doc(2), stamp: '4' }, doc(1), '5')).toEqual({ doc: doc(2), stamp: '4', changed: true })
})

test('fileName: trims, adds the suffix, refuses what cannot be a name here', () => {
  expect(fileName(' shop ')).toBe('shop.vz.json')
  expect(fileName('sub/shop.vz.json')).toBe('sub/shop.vz.json')
  expect(fileName('shop.json')).toBe('shop.json.vz.json')
  for (const bad of ['', '   ', '..', '../x', 'a/../x', '/abs/x', '.hidden', 'a/.git/x', 'a//b', 'a\\b', 'a/']) expect(fileName(bad), bad).toBeNull()
})
