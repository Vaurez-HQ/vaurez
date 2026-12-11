import type { Doc, Problem } from './doc'

export interface FieldSpec { name: string; kind: string; options: string[]; default: any; required: boolean; shared: boolean }
export interface Catalog { types: Record<string, FieldSpec[]>; dists: Record<string, string[]>; about: Record<string, { group: string; text: string }> }
export interface Ports { inputs: string[]; outputs: string[] }
export interface Check { problems: Problem[]; ports: Record<string, Ports> }
// `file`: the name relative to the working folder; `path`: the absolute path; `name`: the file name.
export interface Opened extends Check { root: string; path: string; file: string; name: string; doc: Doc; stamp: string | null; catalog: Catalog }
export interface Files { root: string; files: { file: string; name: string; modified: number }[] }

async function send<T>(method: string, url: string, body?: unknown): Promise<T> {
  const r = await fetch(url, { method, headers: body === undefined ? undefined : { 'content-type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) })
  if (!r.ok) {
    const detail = await r.json().then((j) => j.detail, () => r.statusText)
    throw Object.assign(new Error(typeof detail === 'string' ? detail : `${url}: ${r.status}`), { status: r.status })
  }
  return r.json()
}

const q = (file: string) => `?file=${encodeURIComponent(file)}`
export const listFiles = () => send<Files>('GET', '/api/files')
export const openModel = (file: string) => send<Opened>('GET', `/api/model${q(file)}`)
export const getStamp = (file: string) => send<{ stamp: string | null }>('GET', `/api/stamp${q(file)}`)
export const renameModel = (from: string, to: string) => send<{ file: string; stamp: string }>('POST', '/api/rename', { from, to })
export const checkModel = (doc: Doc) => send<Check>('POST', '/api/check', doc)
// create: New and Save as, refused (409) when the file exists
export const saveModel = (file: string, doc: Doc, stamp: string | null, force = false, create = false) =>
  send<{ stamp: string }>('PUT', `/api/model${q(file)}`, { doc, stamp, force, create })

export type Preview = { bins: number[]; lo: number; hi: number; mean: number; error?: undefined } | { error: string }
export const previewDist = (value: unknown) => send<Preview>('POST', '/api/preview', value)

export interface RunStatus {
  state: 'idle' | 'running' | 'done' | 'failed' | 'cancelled'; id: number
  elapsed?: number; rep?: number; reps?: number; rows?: number; problems?: Problem[]; error?: string; node?: string | null
  replay_of?: string | null // the file the kept run came from
}
export const startRun = (doc: Doc, file: string) => send<RunStatus>('POST', '/api/run', { doc, file }) // file: names the trace download
export const getRun = () => send<RunStatus>('GET', '/api/run')
export const cancelRun = () => send<RunStatus>('DELETE', '/api/run')

// A model's pictures (its floor's background, image shapes) live beside the model file.
export const pictureUrl = (file: string, name: string) => `/api/picture${q(file)}&name=${encodeURIComponent(name)}`
export async function uploadPicture(file: string, name: string, data: Blob): Promise<{ name: string }> {
  const r = await fetch(pictureUrl(file, name), { method: 'POST', body: data })
  if (!r.ok) throw new Error(await r.json().then((j) => (typeof j.detail === 'string' ? j.detail : r.statusText), () => r.statusText))
  return r.json()
}
