import { useCallback, useEffect, useRef, useState } from 'react'
import { getMeta, getState, RowStream } from './api'
import { Charts } from './Charts.tsx'
import { Controls } from './Controls'
import { Dots } from './Dots'
import { EntityPanel } from './EntityPanel'
import { Floor } from './floor/Floor'
import { Flowchart } from './Flowchart'
import type { Graph, Layout, Pt } from './layout'
import { GLIDE_MS, Player, type Glide } from './player'

interface Meta { graph: Graph; reps: number[]; end: number }

// `at`: where `vz edit` has the blocks of the model that was run; `vz serve` lays them out itself.
export default function App({ at }: { at?: Record<string, Pt> }) {
  const [meta, setMeta] = useState<Meta | null>(null)
  const [loadErr, setLoadErr] = useState<string | null>(null)
  const [rep, setRep] = useState(0)
  const [lay, setLay] = useState<Layout | null>(null)
  const [eid, setEid] = useState<number | null>(null)
  const [flow, setFlow] = useState(false) // a run with a space opens on its floor
  const player = useRef<Player | null>(null)
  const [, setVer] = useState(0) // one bump per frame
  const [view, setView] = useState({ t: 0, state: null as Player['state'] | null, glides: [] as Glide[] })
  const glides = useRef<Glide[]>([])
  const stream = useRef<RowStream | null>(null)

  useEffect(() => {
    getMeta().then((m) => { setMeta({ graph: m.meta.graph, reps: m.reps, end: m.end }); setRep(m.reps[0]) }, (e: Error) => setLoadErr(e.message))
  }, [])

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
  const pickRep = (r: number) => { setEid(null); setRep(r) }

  if (loadErr) return <div className="err">{loadErr}</div>
  if (!meta) return <div className="loading">Loading the run</div>
  return (
    <div className="app">
      <Controls
        playing={p?.playing ?? false} speed={p?.speed ?? 1} t={view.t} end={meta.end} reps={meta.reps} rep={rep}
        onPlay={play} onSpeed={(s) => { if (p) p.speed = s }} onSeek={(t) => void p?.seek(t)} onRep={pickRep}
      />
      {p?.error && <div className="err">{p.error.message}<button onClick={retry}>Retry</button></div>}
      <div className="main">
        <div className="chart">
          {meta.graph.space && (
            <div className="tabs view-switch">
              <button className={flow ? '' : 'on'} onClick={() => setFlow(false)}>Floor</button>
              <button className={flow ? 'on' : ''} onClick={() => setFlow(true)}>Flow</button>
            </div>
          )}
          {view.state && meta.graph.space && !flow && <Floor graph={meta.graph} state={view.state} t={view.t} onClickEntity={onEntity} />}
          {view.state && (!meta.graph.space || flow) && (
            <Flowchart graph={meta.graph} at={at} state={view.state} onReady={setLay}>
              {lay && <Dots positions={lay} state={view.state} glides={view.glides} onClickEntity={onEntity} />}
            </Flowchart>
          )}
        </div>
        <div className="side">
          <Charts rep={rep} end={meta.end} t={view.t} state={view.state} />
          {eid !== null && <EntityPanel rep={rep} eid={eid} onClose={() => setEid(null)} />}
        </div>
      </div>
    </div>
  )
}
