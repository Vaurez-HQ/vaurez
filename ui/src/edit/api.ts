import type { Doc, Problem } from './doc'
import type { Choices, Recipe } from './experiments'
import type { ExpRow } from './Tree'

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

// Experiments: the `.vzexp.json` recipes beside the open model (Phase 9).
const qe = (file: string, name: string) => `${q(file)}&name=${encodeURIComponent(name)}`
export interface OpenedExp { name: string; recipe: Recipe | null; problems: Problem[]; cases: number | null; result: boolean }
export interface SavedExp { written: boolean; problems: Problem[]; cases: number | null }
export interface ExpStatus {
  state: 'idle' | 'running' | 'done' | 'failed' | 'cancelled'; id: number; name?: string; file?: string
  cases?: number; reps?: number; done?: number; case?: number; rep?: number; error?: string; elapsed?: number
}
export interface Summary { case: number; seed: string; inputs: Record<string, unknown>; axis?: string; value?: unknown; metric: string; n: number; mean: number | null; half: number | null; lo: number | null; hi: number | null; delta?: number | null }
export interface Dist { of: string; n: number; p05: number | null; median: number | null; p95: number | null; histogram: { lo: number; hi: number; counts: number[] } | null }
export interface Swing { base: number | null; axes: { axis: string; low: number | null; high: number | null; swing: number | null; points: { value: unknown; mean: number | null }[] }[] }
export interface ExpResult {
  settings: { mode: string; until: number; warmup: number; seed: string; replications: number; metrics: Record<string, string[]>; baseline: Record<string, unknown> }
  cases: { case: number; seed: string; inputs: Record<string, unknown>; draw?: number; summary: Record<string, Omit<Summary, 'case' | 'seed' | 'inputs' | 'metric'>> }[]
  summary: Summary[]; distributions: Record<string, Dist> | null; swings: Record<string, Swing> | null
  recipe_changed: boolean; model_changed: boolean
}
export const listExperiments = (file: string) => send<{ experiments: ExpRow[] }>('GET', `/api/experiments${q(file)}`)
export const openExperiment = (file: string, name: string) => send<OpenedExp>('GET', `/api/experiment${qe(file, name)}`)
export const saveExperiment = (file: string, name: string, recipe: Recipe, create = false) =>
  send<SavedExp>('PUT', `/api/experiment${qe(file, name)}`, { recipe, create })
export const renameExperiment = (file: string, from: string, to: string) => send<{ name: string }>('POST', '/api/experiment/rename', { file, from, to })
export const deleteExperiment = (file: string, name: string) => send<{ name: string }>('DELETE', `/api/experiment${qe(file, name)}`)
export const getChoices = (file: string) => send<Choices>('GET', `/api/experiment/choices${q(file)}`)
export const startExperiment = (file: string, name: string) => send<ExpStatus>('POST', `/api/experiment/run${qe(file, name)}`)
export const getExperimentRun = () => send<ExpStatus>('GET', '/api/experiment/run')
export const cancelExperiment = () => send<ExpStatus>('DELETE', '/api/experiment/run')
export const getExperimentResult = (file: string, name: string) => send<ExpResult>('GET', `/api/experiment/result${qe(file, name)}`)
export const csvUrl = (file: string, name: string, table: 'summary' | 'replications') => `/api/experiment/result.csv${qe(file, name)}&table=${table}`
