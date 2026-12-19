import type { Row, State } from './replay'

async function get<T>(url: string): Promise<T> {
  const r = await fetch(url)
  if (!r.ok) throw new Error(`${url}: ${r.status} ${await r.text()}`)
  return r.json()
}

export const getMeta = () => get<{ meta: any; reps: number[]; end: number }>('/api/meta')
export const getState = (rep: number, t: number) =>
  get<{ state: State; rows: Row[] }>(`/api/state?rep=${rep}&t=${t}`)
export const getSeries = (rep: number, t0: number, t1: number, points: number) =>
  get<any>(`/api/series?rep=${rep}&t0=${t0}&t1=${t1}&points=${points}`)
export const getJourney = (rep: number, eid: number) =>
  get<{ journey: any }>(`/api/entity/${eid}?rep=${rep}`).then((r) => r.journey)
// An agent's history: type, population, values at creation, each var change [t, name, value], walks, created, removed.
export interface AgentHistory {
  type: string; population: string; created: number; removed: number | null
  attrs: Record<string, any>; changes: [number, string, any][]; walks: number
  charts?: Record<string, [number, string][]> // each statechart's [t, state] from creation on
}
export const getEntity = (rep: number, eid: number) =>
  get<{ journey: any; agent: AgentHistory | null }>(`/api/entity/${eid}?rep=${rep}`)

type Pull = { rows: Row[]; done: boolean }

// One socket, pulls resolve in send order (the server answers in order).
export class RowStream {
  private ws: WebSocket
  private ready: Promise<void>
  private waiting: { res: (p: Pull) => void; rej: (e: Error) => void }[] = []

  private rep: number

  constructor(rep: number) {
    this.rep = rep
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
    this.ws = new WebSocket(`${proto}//${location.host}/ws/rows`)
    this.ready = new Promise((res, rej) => {
      this.ws.onopen = () => res()
      this.ws.onerror = () => rej(new Error('ws failed'))
    })
    this.ws.onmessage = (ev) => {
      const w = this.waiting.shift()
      if (!w) return
      try {
        const m = JSON.parse(ev.data)
        if (m.error) w.rej(new Error(m.error))
        else w.res(m)
      } catch (e) {
        w.rej(e as Error)
      }
    }
    this.ws.onclose = () => {
      for (const w of this.waiting.splice(0)) w.rej(new Error('ws closed'))
    }
  }

  async pull(afterSeq: number, count: number): Promise<Pull> {
    await this.ready
    if (this.ws.readyState !== WebSocket.OPEN) throw new Error('ws closed')
    return new Promise((res, rej) => {
      this.waiting.push({ res, rej })
      this.ws.send(JSON.stringify({ rep: this.rep, after_seq: afterSeq, count }))
    })
  }

  close() {
    this.ws.close()
  }
}
