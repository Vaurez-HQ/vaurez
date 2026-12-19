import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { getMeta, getState, RowStream } from './api'
import { Charts } from './Charts.tsx'
import { Controls } from './Controls'
import { Dashboard } from './Dashboard.tsx'
import { Dots } from './Dots'
import { EntityPanel } from './EntityPanel'
import { Floor, type ViewApi } from './floor/Floor'
import { fingerprint } from './floor/expr'
import { hasJs } from './floor/shapes'
import { Flowchart } from './Flowchart'
import type { Graph, Layout, Pt } from './layout'
import { GLIDE_MS, Player, type Glide } from './player'

interface Meta { graph: Graph; reps: number[]; end: number }

// `at`: where `vz edit` has the blocks of the model that was run; `vz serve` lays them out itself.
// `trustKey`: where this tab keeps the answer to "run this file's code?" (`vz edit` shares it with Run).
// With none (`vz serve`, which has a trace and no file), the answer is kept per drawing.
// `onSelect`: `vz edit` shows that block in the Edit tab.
export default function App({ at, trustKey, onSelect, picture }: { at?: Record<string, Pt>; trustKey?: string; onSelect?: (id: string) => void; picture?: (name: string) => string }) {
  const [meta, setMeta] = useState<Meta | null>(null)
  const [loadErr, setLoadErr] = useState<string | null>(null)
  const [rep, setRep] = useState(0)
  const [lay, setLay] = useState<Layout | null>(null)
  const [eid, setEid] = useState<number | null>(null)
  const [pick, setPick] = useState<'floor' | 'flow' | 'dash' | null>(null) // null: the first view there is
  const [trusted, setTrusted] = useState(false)
  const player = useRef<Player | null>(null)
  const [, setVer] = useState(0) // one bump per frame
  const [view, setView] = useState({ t: 0, state: null as Player['state'] | null, glides: [] as Glide[] })
  const glides = useRef<Glide[]>([])
  const stream = useRef<RowStream | null>(null)

  useEffect(() => {
    getMeta().then((m) => { setMeta({ graph: m.meta.graph, reps: m.reps, end: m.end }); setRep(m.reps[0]) }, (e: Error) => setLoadErr(e.message))
  }, [])

  // A drawing's JavaScript runs in this page, so ask first, once per file and tab. Until yes, shapes draw their defaults.
  useEffect(() => {
    const sp = meta?.graph.space
    if (!sp || !hasJs([sp.shapes, sp.looks, sp.places])) return
    let live = true
    // A yes must never carry over to another trace's code: every trace served at this address
    // shares the tab's storage, so the key names the drawing itself.
    const drawing = [sp.shapes, sp.looks, sp.places]
    Promise.resolve(trustKey ?? fingerprint(drawing).then((h) => `vz-trust:serve:${h}`)).then((key) => {
      if (!live) return
      let answer = sessionStorage.getItem(key)
      if (answer === null) {
        answer = confirm("This model's drawing holds JavaScript. Showing it runs that code in this page.\n\nRun it?") ? 'yes' : 'no'
        sessionStorage.setItem(key, answer)
      }
      setTrusted(answer === 'yes')
    }, () => {}) // no fingerprint (an old browser): stay untrusted, shapes draw their defaults
    return () => { live = false }
  }, [meta, trustKey])

  // One player and one rAF loop per rep.
  useEffect(() => {
    if (!meta) return
    stream.current = new RowStream(rep)
    const p = new Player({ state: (t) => getState(rep, t), pull: (a, n) => stream.current!.pull(a, n) }, meta.end)
    player.current = p
    glides.current = []
    let live = true
    let id = 0
    let last = performance.now()
    const frame = (now: number) => {
      if (!live) return
      glides.current = glides.current.concat(p.tick(Math.max(0, now - last) / 1000, now)).filter((g) => now - g.startedWall < GLIDE_MS)
      last = now
      setView({ t: p.t, state: { ...p.state }, glides: glides.current })
      setVer((v) => v + 1)
      id = requestAnimationFrame(frame)
    }
    p.seek(0).then(() => {
      if (!live) return
      last = performance.now()
      id = requestAnimationFrame(frame)
    })
    return () => { live = false; cancelAnimationFrame(id); stream.current?.close() }
  }, [meta, rep])

  const p = player.current
  const play = () => {
    if (!p) return
    if (p.playing) p.playing = false
    else if (p.t >= p.end) p.seek(0).then(() => { if (!p.error) p.playing = true })
    else p.playing = true
  }
  // A closed socket never recovers, so Retry swaps in a fresh stream. Re-seek only if the player is not ready.
  const retry = () => {
    if (!p || !meta) return
    stream.current?.close()
    stream.current = new RowStream(rep)
    p.error = null
    if (!p.isReady) void p.seek(p.t)
  }
  const onEntity = useCallback((e: number) => setEid(e), [])
  const api = useMemo<ViewApi>(() => ({
    open: (e) => { const id = typeof e === 'number' ? e : (e as any)?.id; if (Number.isFinite(id)) setEid(id) },
    chart: (id) => document.querySelector(`[data-chart="${CSS.escape(String(id))}"]`)?.scrollIntoView({ block: 'center' }),
    select: (id) => onSelect?.(String(id)),
    seek: (t) => { if (Number.isFinite(+t)) void player.current?.seek(+t) },
    speed: (x) => { if (player.current && +x > 0) player.current.speed = +x },
    play: () => { if (player.current) player.current.playing = true },
    pause: () => { if (player.current) player.current.playing = false },
  }), [onSelect])
  const pickRep = (r: number) => { setEid(null); setRep(r) }

  if (loadErr) return <div className="err">{loadErr}</div>
  if (!meta) return <div className="loading">Loading the run</div>
  // A model of agents and no blocks has no flowchart: it opens on the floor, with no Flow view. A
  // model with charts has a Dashboard too. A run with a space opens on its floor.
  const agentsOnly = !meta.graph.blocks.length && (meta.graph.populations?.length ?? 0) > 0
  const views = ([['floor', 'Floor', !!meta.graph.space || agentsOnly], ['flow', 'Flow', !agentsOnly],
    ['dash', 'Dashboard', ((meta.graph as any).charts?.length ?? 0) > 0]] as const).filter((v) => v[2])
  const shown = views.some((v) => v[0] === pick) ? pick! : views[0][0]
  return (
    <div className="app">
      <Controls
        playing={p?.playing ?? false} speed={p?.speed ?? 1} t={view.t} end={meta.end} reps={meta.reps} rep={rep}
        onPlay={play} onSpeed={(s) => { if (p) p.speed = s }} onSeek={(t) => void p?.seek(t)} onRep={pickRep}
      />
      {p?.error && <div className="err">{p.error.message}<button onClick={retry}>Retry</button></div>}
      <div className="main">
        <div className="chart">
          {views.length > 1 && (
            <div className="tabs view-switch">
              {views.map(([k, label]) => <button key={k} className={shown === k ? 'on' : ''} onClick={() => setPick(k)}>{label}</button>)}
            </div>
          )}
          {view.state && shown === 'floor' && meta.graph.space && <Floor graph={meta.graph} state={view.state} t={view.t} rep={rep} end={meta.end} trusted={trusted} api={api} picture={picture} onClickEntity={onEntity} />}
          {view.state && shown === 'floor' && !meta.graph.space && <div className="empty">This model's agents have no space to stand in.</div>}
          {view.state && shown === 'flow' && (
            <Flowchart graph={meta.graph} at={at} state={view.state} onReady={setLay}>
              {lay && <Dots positions={lay} state={view.state} glides={view.glides} onClickEntity={onEntity} />}
            </Flowchart>
          )}
          {shown === 'dash' && <Dashboard graph={meta.graph} rep={rep} end={meta.end} t={view.t} state={view.state} />}
        </div>
        <div className="side">
          <Charts rep={rep} end={meta.end} t={view.t} state={view.state} graph={meta.graph} />
          {eid !== null && <EntityPanel rep={rep} eid={eid} t={view.t} onClose={() => setEid(null)} />}
        </div>
      </div>
    </div>
  )
}
