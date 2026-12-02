import type { Doc, Problem } from './doc'

export interface FieldSpec { name: string; kind: string; options: string[]; default: any; required: boolean; shared: boolean }
export interface Catalog { types: Record<string, FieldSpec[]>; dists: Record<string, string[]> }
export interface Ports { inputs: string[]; outputs: string[] }
export interface Check { problems: Problem[]; ports: Record<string, Ports> }
export interface Opened extends Check { path: string; name: string; doc: Doc; stamp: string | null; catalog: Catalog }

async function send<T>(method: string, url: string, body?: unknown): Promise<T> {
  const r = await fetch(url, { method, headers: body === undefined ? undefined : { 'content-type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) })
  if (!r.ok) {
    const detail = await r.json().then((j) => j.detail, () => r.statusText)
    throw Object.assign(new Error(typeof detail === 'string' ? detail : `${url}: ${r.status}`), { status: r.status })
  }
  return r.json()
}

export const openModel = () => send<Opened>('GET', '/api/model')
export const checkModel = (doc: Doc) => send<Check>('POST', '/api/check', doc)
export const saveModel = (doc: Doc, stamp: string | null, force = false) => send<{ stamp: string }>('PUT', '/api/model', { doc, stamp, force })

export type Preview = { bins: number[]; lo: number; hi: number; mean: number; error?: undefined } | { error: string }
export const previewDist = (value: unknown) => send<Preview>('POST', '/api/preview', value)

export interface RunStatus {
  state: 'idle' | 'running' | 'done' | 'failed' | 'cancelled'; id: number
  elapsed?: number; rep?: number; reps?: number; rows?: number; problems?: Problem[]; error?: string; node?: string | null
}
export const startRun = (doc: Doc) => send<RunStatus>('POST', '/api/run', { doc })
export const getRun = () => send<RunStatus>('GET', '/api/run')
export const cancelRun = () => send<RunStatus>('DELETE', '/api/run')
// Is there a finished run to replay?
export const hasReplay = () => fetch('/api/meta').then((r) => r.ok, () => false)
