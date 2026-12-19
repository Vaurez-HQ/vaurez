import { Component, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { ReactFlowProvider, useReactFlow } from '@xyflow/react'
import App from '../App'
import { layout } from '../layout'
import { Icon } from '../look'
import { pictureUrl, cancelRun, checkModel, deleteExperiment, getRun, getStamp, listExperiments, openExperiment, openModel, renameExperiment, renameModel, saveExperiment, saveModel, startRun, type Check, type Opened, type RunStatus } from './api'
import { Experiment } from './Experiment'
import { MODES, newRecipe, type Mode } from './experiments'
import { Canvas, FLOOR, type Previews } from './Canvas'
import { addPlot, CHART_KINDS, nextSpot, duplicatePlot, movePlots, parsePlotKey, plotKey, plotTaken, removePlots, renamePlot, resizePlot } from './analysis'
import { getMeta, getSeries } from '../api'
import { chartData } from '../dashboard.ts'
import { addBlock, addPool, blocks, broken, commit, connect, conns, copyOf, disconnect, find, hasCode, move, paste, pools, redo, remove, rename as renameItem, start, target, undo, type Clip, type Doc, type History, type Problem } from './doc'
import { addAgentType, addElement, AGENT_LISTS, agentTypes, DATA_KINDS, duplicateElement, list, MAIN_LISTS, nameTaken, typeTaken, elementKey, moveElements, parseKey, removeAgentType, removeElement, renameAgentType, renameElement, type List, type Owner } from './elements'
import { chartOrigin, floorBox, originAt } from './onecanvas'
import { addChart, addState, addTransition, box as stateBox, chartKey, charts, moveStates, states, parseChartKey, removeChart, removeStates, removeTransitions, resizeState, stateKey, transitionIndex, transitionKey, transitions } from './statecharts'
import { EXPERIMENTS_ROW, expKey, expName, MAIN_ROW, SPACE_ROW, Tree, type ExpRow } from './Tree'
import { FloorEdit, type Tool } from './FloorEdit'
import { FloorPanel } from './FloorPanel'
import { Menu } from './Menu'
import { Palette, POOL } from './Palette'
import { Panel } from './Panel'
import { Results } from './Results'
import { clearDraft, load as loadPrefs, offer, readDraft, recent, save as savePrefs, writeDraft } from './prefs'
import { setSpace, spaceOf, startSpace, type Sel } from './space'
import { askName, fileUrl, makeNew } from './Start'

// What a new block starts with, so it is valid the moment it lands: the fields its type cannot do without.
const STARTS: Record<string, Record<string, unknown>> = {
  Source: { interarrival: 1 },
  Delay: { delay: 1 },
  SelectOutput: { probs: [0.5, 0.5] },
  Custom: { process: null },
}

// A file with no positions gets the replay's automatic layout; pools go in a row under the blocks.
// `all` (Tidy layout): every block and pool is placed again.
async function placed(doc: Doc, all = false): Promise<Doc> {
  const bs = blocks(doc)
  const loose = (i: { x?: unknown; y?: unknown }) => all || typeof i.x !== 'number' || typeof i.y !== 'number'
  const to: Record<string, { x: number; y: number }> = {}
  let floor = Math.max(0, ...bs.filter((b) => !loose(b)).map((b) => b.y! + 120))
  if (bs.some(loose)) {
    const ids = new Set(bs.map((b) => b.id))
    const l = await layout({ blocks: bs as any, connections: conns(doc).filter((c) => ids.has(c.from) && ids.has(c.to)) })
    for (const n of l.nodes) {
      to[n.id] = { x: n.x, y: n.y }
      floor = Math.max(floor, n.y + 120)
    }
  }
  pools(doc).forEach((p, i) => { if (loose(p)) to[p.id] = { x: i * 190, y: floor } })
  return Object.keys(to).length ? move(doc, to) : doc
}

// What a palette chip of the Agent, Space, and Presentation sections does.
const ELEMENT_OF: Record<string, List> = { Parameter: 'params', Variable: 'vars', Function: 'functions', Event: 'events', Population: 'populations',
  ...Object.fromEntries(Object.keys(DATA_KINDS).map((k) => [k, 'data' as List])) }
const SC_KIND: Record<string, 'state' | 'branch' | 'final'> = { State: 'state', Branch: 'branch', 'Final state': 'final' }
const TOOL_OF: Record<string, Tool> = {
  Point: 'point', Area: 'area', Line: 'line', Spot: 'spot', Path: 'path', Wall: 'wall', Scale: 'scale',
  Rect: 'rect', Oval: 'oval', Text: 'text', Stroke: 'stroke', Chart: 'chart', Image: 'select',
}
const NAME = /^[A-Za-z_][A-Za-z0-9_]*$/

const SHORTCUTS = [
  ['Ctrl+S', 'save'],
  ['Ctrl+Z', 'undo'],
  ['Ctrl+Shift+Z, Ctrl+Y', 'redo'],
  ['Ctrl+A', 'select all'],
  ['Ctrl+C', 'copy the selection'],
  ['Ctrl+X', 'cut the selection'],
  ['Ctrl+V', 'paste'],
  ['Ctrl+D', 'duplicate the selection'],
  ['Delete, Backspace', 'delete the selection'],
  ['Shift+drag', 'select with a box'],
  ['Ctrl+click', 'add to the selection'],
  ['Right click', 'the menu for a block, a connection, or the canvas'],
  ['?', 'this list'],
  ['Escape', 'close a menu or this list'],
]

const count = (n: number, what: string) => `${n} ${what}${n === 1 ? '' : 's'}`

// The document the screen shows now, for the crash screen's download.
let current: { name: string; doc: Doc } | null = null

// Crash (an error inside the editor): say so, offer a reload and the document as it was. The draft
// in local storage already holds the edits.
class Crash extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null }
  static getDerivedStateFromError(error: Error) { return { error } }
  render() {
    if (!this.state.error) return this.props.children
    const download = () => {
      const a = document.createElement('a')
      a.href = URL.createObjectURL(new Blob([JSON.stringify(current!.doc, null, 2)], { type: 'application/json' }))
      a.download = current!.name
      a.click()
    }
    return (
      <div className="err">
        The editor stopped on an error: {this.state.error.message}. Your unsaved edits are kept as a draft in this browser.
        <button onClick={() => location.reload()}>Reload</button>
        {current && <button onClick={download}>Download the document</button>}
      </div>
    )
  }
}

// The last run, as the bottom dock's Console shows it: going, done, or what failed and where.
function Console({ run, onShow }: { run: RunStatus; onShow: (node: string) => void }) {
  if (run.state === 'idle') return <div className="muted">No run yet. Run prints here how it went.</div>
  if (run.state === 'running') return <div className="console-line">Running{run.reps ? `: run ${(run.rep ?? 0) + 1} of ${run.reps}` : ''}, {Math.floor(run.elapsed ?? 0)} s</div>
  if (run.state === 'cancelled') return <div className="console-line">The run was cancelled.</div>
  if (run.state === 'done') return <div className="console-line">The run finished{run.rows ? `: ${run.rows.toLocaleString()} trace rows` : ''}. Replay and Results show it.</div>
  return (
    <>
      <div className="console-line bad">The run failed{run.error ? `: ${run.error}` : '.'}</div>
      {run.problems?.map((p, i) => <div key={i} className="console-line bad"><b>{p.where}</b> {p.message}</div>)}
      {run.node && <div className="console-line">It failed in <button className="link" onClick={() => onShow(run.node!)}>{run.node}</button></div>}
    </>
  )
}

export function Editor({ opened, root }: { opened: Opened; root: string }) {
  const why = broken(opened.doc)
  if (why) {
    return (
      <div className="err">
        {opened.name}: {why}. The editor cannot show this file; fix it in a text editor.
        <ul>{opened.problems.map((p, i) => <li key={i}>{p.where}: {p.message}</li>)}</ul>
      </div>
    )
  }
  return <Crash><ReactFlowProvider><Screen opened={opened} root={root} /></ReactFlowProvider></Crash>
}

function Screen({ opened, root }: { opened: Opened; root: string }) {
  const flow = useReactFlow()
  const [h, setH] = useState<History | null>(null)
  const [saved, setSaved] = useState<Doc | null>(null) // the document as it is on disk
  const [stamp, setStamp] = useState(opened.stamp)
  const [check, setCheck] = useState<Check>({ problems: opened.problems, ports: opened.ports })
  const [picked, setPicked] = useState<string[]>([]) // the nodes selected on the canvas
  const selected = picked.length === 1 ? picked[0] : null // the one the panel shows
  const pick = useCallback((ids: string[]) => setPicked((cur) => (cur.length === ids.length && cur.every((id) => ids.includes(id)) ? cur : ids)), [])
  const setSelected = useCallback((id: string | null) => pick(id === null ? [] : [id]), [pick])
  // ponytail: copies live in this tab only; the system clipboard is the upgrade for pasting between windows
  const clip = useRef<{ clip: Clip; times: number } | null>(null)
  const [notice, setNotice] = useState<{ text: string; stale?: boolean } | null>(null)
  const canvas = useRef<HTMLDivElement>(null)
  const [tab, setTab] = useState<'edit' | 'replay' | 'results'>('edit')
  const [run, setRun] = useState<RunStatus>({ state: 'idle', id: 0 })
  const [shown, setShown] = useState<number | null>(null) // the finished run that Replay and Results show
  const [previews, setPreviews] = useState<Previews | null>(null) // the last run's charts, drawn on their canvas nodes
  useEffect(() => {
    if (shown === null) return setPreviews(null)
    let live = true
    getMeta().then(async (m) => {
      if (!m.meta.graph.charts?.length) return live && setPreviews(null)
      const s = await getSeries(m.reps[0] ?? 0, 0, m.end, 200)
      if (live) setPreviews({ drawn: Object.fromEntries(chartData(m.meta.graph, s, m.end).map((d) => [d.name, d])), end: m.end })
    }).catch(() => live && setPreviews(null))
    return () => { live = false }
  }, [shown])
  const [ranDoc, setRanDoc] = useState<Doc | null>(null) // the document that run was made from
  // where that document has its blocks: the Replay tab puts them there
  const ranAt = useMemo(() => ranDoc ? Object.fromEntries(blocks(ranDoc).filter((b) => typeof b.x === 'number' && typeof b.y === 'number').map((b) => [b.id, { x: b.x!, y: b.y! }])) : undefined, [ranDoc])
  const started = useRef<Doc | null>(null) // the document of the run now going
  const [hidden, setHidden] = useState(0) // the failed run whose message was dismissed
  const [restore, setRestore] = useState<{ doc: Doc; stamp: string | null; changed: boolean } | null>(null) // a draft from before, on offer
  const [auto, setAuto] = useState(() => loadPrefs().autosave)
  const leaving = useRef(false) // asked already: no second warning from the browser
  const menu = useRef<HTMLDetailsElement>(null)
  // the right-click menu; `paste`: whether there was a copy when it opened
  const [context, setContext] = useState<{ x: number; y: number; node?: string; edge?: number; paste?: boolean; tree?: { key: string; owner: Owner } } | null>(null)
  const closeContext = useCallback(() => setContext(null), [])
  const [help, setHelp] = useState(false) // the shortcut list
  const [floor, setFloor] = useState(false) // the floor editor is open in place of the canvas
  const [floorTool, setFloorTool] = useState<{ tool: Tool; n: number }>({ tool: 'select', n: 0 }) // the tool it opens with
  const [owner, setOwner] = useState<Owner>(null) // whose canvas shows: Main (null) or an agent type
  const [dock, setDock] = useState<'model' | 'palette'>('palette') // the left dock's tab
  const [bottom, setBottom] = useState<'problems' | 'console'>('problems') // the bottom dock's tab
  const [floorSel, setFloorSel] = useState<Sel[]>([]) // what is picked on the floor
  const [exps, setExps] = useState<ExpRow[] | undefined>(undefined) // the model's experiments, once listed
  const [expTabs, setExpTabs] = useState<string[]>([]) // the experiment pages open as centre tabs
  const [exp, setExp] = useState<string | null>(null) // the one showing, in place of the canvas
  const [expProblems, setExpProblems] = useState<Problem[]>([]) // its recipe's, listed in the bottom dock
  const expFlush = useRef<(() => Promise<unknown>) | null>(null) // the open page's pending edit, sent now
  const flushExp = (name: string) => (exp === name && expFlush.current ? expFlush.current() : Promise.resolve())
  const refreshExps = useCallback(() => listExperiments(opened.file).then((r) => setExps(r.experiments), () => {}), [opened.file])
  useEffect(() => { refreshExps() }, [refreshExps])
  const openExp = (name: string) => { setExpTabs((t) => (t.includes(name) ? t : [...t, name])); setExp(name); setFloor(false) }
  const closeExp = (name: string) => { setExpTabs((t) => t.filter((x) => x !== name)); setExp((cur) => (cur === name ? null : cur)) }

  const load = useCallback((o: Opened, text?: string) => {
    placed(o.doc).catch(() => o.doc).then((doc) => {
      setH(start(doc)); setSaved(doc); setStamp(o.stamp); setSelected(null); setNotice(text ? { text } : null)
      setRestore(offer(readDraft(root, o.file), doc, o.stamp))
    })
  }, [root])
  useEffect(() => load(opened), [opened, load])

  const doc = h?.doc
  const dirty = doc !== saved
  const change = useCallback((next: Doc) => setH((cur) => cur && commit(cur, next)), [])
  useEffect(() => { if (doc) current = { name: opened.name, doc } }, [doc, opened.name])
  useEffect(() => { document.title = `${dirty ? '*' : ''}${opened.name}` }, [dirty, opened.name])

  // Drafts: unsaved edits go to local storage on every edit; saved (or undone back to saved) clears
  // it. A draft on offer is left alone until Restore or Discard.
  // ponytail: written on every edit; a timer if writing a big model makes typing slow
  // Editing past the offer replaces the old draft: the newest edits are the ones a crash must keep.
  const undrafted = useRef(false) // told once that the browser would not keep a draft
  useEffect(() => {
    if (!doc || (restore && !dirty)) return
    if (!dirty) return clearDraft(root, opened.file)
    if (writeDraft(root, opened.file, doc, stamp) || undrafted.current) return
    undrafted.current = true
    setNotice({ text: 'This browser would not keep a draft (its storage is full or off). Save to keep your edits.' })
  }, [doc, dirty, stamp, restore, root, opened.file])

  // Check after every edit, a moment after the last one. An answer to an older document is dropped.
  useEffect(() => {
    if (!doc) return
    let live = true
    const timer = setTimeout(() => checkModel(doc).then((c) => { if (live) setCheck(c) }, () => {}), 150)
    return () => { live = false; clearTimeout(timer) }
  }, [doc])

  // A failed save always sets `stale` (true or false): auto save waits while that notice shows.
  // Saves go one at a time, each with the stamp the one before it got back: two at once would
  // send the same stamp, and the second would look like a file changed on disk.
  const live = useRef({ doc, stamp, dirty })
  useEffect(() => { live.current = { doc, stamp, dirty } })
  const queue = useRef<Promise<unknown>>(Promise.resolve())
  const save = useCallback((force = false): Promise<boolean> => {
    const next = queue.current.then(() => {
      const { doc, stamp, dirty } = live.current
      if (!doc) return false
      if (!dirty && stamp !== null && !force) return true // nothing changed: the file stays byte for byte as it is
      return saveModel(opened.file, doc, stamp, force).then(
        (r) => { live.current.stamp = r.stamp; setSaved(doc); setStamp(r.stamp); setNotice(null); return true },
        (e: Error & { status?: number }) => { setNotice({ text: `Not saved: ${e.message}`, stale: e.status === 409 }); return false },
      )
    })
    queue.current = next
    return next
  }, [opened.file])
  const reload = () => {
    if (dirty && !confirm('Drop your unsaved edits and load the file from disk?')) return
    clearDraft(root, opened.file)
    openModel(opened.file).then((o) => load(o), (e: Error) => setNotice({ text: e.message }))
  }

  // Auto save: 1 s after the last edit; stops at a failed save (a stale file shows Overwrite or Load).
  useEffect(() => {
    if (!auto || !dirty || notice?.stale !== undefined) return
    const timer = setTimeout(() => save(), 1000)
    return () => clearTimeout(timer)
  }, [auto, dirty, notice, save])

  // Changed on disk: asked when the window comes back into view.
  // ponytail: no file watcher; a watcher if someone edits the JSON side by side with the editor
  useEffect(() => {
    const look = () => {
      if (document.visibilityState !== 'visible') return
      // after any save now going, and against the stamp and edits of the moment the answer comes
      queue.current.then(() => getStamp(opened.file)).then(({ stamp: now }) => {
        const { stamp, dirty } = live.current
        if (now === stamp) return
        if (now === null) setNotice({ text: `${opened.name} is not on disk any more. Overwrite writes it again.`, stale: true })
        else if (dirty) setNotice({ text: `${opened.name} changed on disk.`, stale: true })
        else openModel(opened.file).then((o) => load(o, `${opened.name} changed on disk; loaded it again.`), () => {})
      }, () => {})
    }
    window.addEventListener('focus', look)
    document.addEventListener('visibilitychange', look)
    return () => { window.removeEventListener('focus', look); document.removeEventListener('visibilitychange', look) }
  }, [opened.file, opened.name, load])

  // Moving to another file is a page load (the file is in the URL). Asked first when there are
  // unsaved edits; they stay as a draft either way.
  const navigate = (url: string) => { leaving.current = true; location.href = url }
  const mayLeave = () => !dirty || confirm(`${opened.name} has unsaved edits. Leave it? They stay as a draft you can restore when you open it again.`)
  const fileNew = () => { if (mayLeave()) makeNew().then((f) => { if (f) navigate(fileUrl(f)) }) }
  const saveAs = () => {
    const to = askName('Save as: file name', opened.file)
    if (!to || !doc) return
    saveModel(to, doc, null, false, true).then(
      () => { if (!restore) clearDraft(root, opened.file); navigate(fileUrl(to)) }, // a draft still on offer is not this document
      (e: Error) => alert(`Not saved: ${e.message}`),
    )
  }
  const rename = async () => {
    const to = askName('Rename to', opened.file)
    if (!to || to === opened.file) return
    // the file moves on disk, so the edits go into it first
    if ((dirty || stamp === null) && !(confirm('Rename saves your edits first. Go on?') && await save())) return
    renameModel(opened.file, to).then(
      (r) => {
        const draft = readDraft(root, opened.file)
        if (draft) { writeDraft(root, r.file, draft.doc, draft.stamp); clearDraft(root, opened.file) }
        const p = loadPrefs()
        savePrefs(recent({ ...p, recent: p.recent.filter((x) => x.root !== root || x.file !== opened.file) }, root, r.file))
        navigate(fileUrl(r.file))
      },
      (e: Error) => alert(`Not renamed: ${e.message}`),
    )
  }
  // A click outside the File menu closes it.
  useEffect(() => {
    const close = (e: PointerEvent) => { if (menu.current && !menu.current.contains(e.target as Node)) menu.current.open = false }
    window.addEventListener('pointerdown', close)
    return () => window.removeEventListener('pointerdown', close)
  }, [])

  // What the keys and the right-click menu do to the canvas.
  const copy = (ids: string[]) => { if (doc && ids.length) clip.current = { clip: copyOf(doc, ids), times: 0 } }
  // Pastes the copy a step further each time, so copies do not stack; or with its corner at `at`.
  const pasteClip = (at?: { x: number; y: number }) => {
    if (!doc || !clip.current) return
    const c = clip.current.clip
    const items = [...c.blocks, ...c.pools]
    const step = 30 * ++clip.current.times
    const [dx, dy] = at ? [at.x - Math.min(...items.map((i) => i.x ?? 0)), at.y - Math.min(...items.map((i) => i.y ?? 0))] : [step, step]
    const pasted = paste(doc, c, dx, dy)
    change(pasted.doc)
    pick(pasted.ids)
  }
  const cut = (ids: string[]) => { if (doc && ids.length) { copy(ids); change(remove(doc, ids)); pick([]) } }
  const selectAll = () => { if (doc) pick([...blocks(doc), ...pools(doc)].map((i) => i.id)) }
  const tidy = () => {
    if (!doc) return
    placed(doc, true).then((next) => {
      change(next)
      setTimeout(() => void flow.fitView({ maxZoom: 1, padding: '8%' }), 50) // once React Flow has the new places
    }, (e: Error) => setNotice({ text: `Tidy layout failed: ${e.message}` }))
  }

  // Registered again on every render, so it always sees the document and selection on the screen.
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const mod = e.metaKey || e.ctrlKey
      const k = e.key.toLowerCase()
      if (mod && k === 's') { e.preventDefault(); save() }
      if (k === 'escape') setHelp(false)
      // in a text box, keys belong to the text being typed; on another tab, there is no canvas
      if ((e.target as HTMLElement).closest?.('input, textarea, select') || tab !== 'edit') return
      if (!mod) { if (e.key === '?') setHelp(true); return }
      if (k === 'z') { e.preventDefault(); setH((cur) => cur && (e.shiftKey ? redo(cur) : undo(cur))) }
      if (k === 'y') { e.preventDefault(); setH((cur) => cur && redo(cur)) }
      if (floor) return // the keys below act on the flowchart's selection
      if (k === 'a') { e.preventDefault(); selectAll() }
      if (k === 'x') { e.preventDefault(); cut(picked) }
      if (k === 'c' || k === 'd') copy(picked)
      if ((k === 'v' || k === 'd') && clip.current) {
        e.preventDefault() // also keeps Ctrl+D from bookmarking the page
        pasteClip()
      }
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  })
  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => { if (!leaving.current) e.preventDefault() }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  // A run may be going, or finished, from before this page loaded.
  useEffect(() => {
    // The kept run is this file's or it is not shown: a run belongs to the file it came from.
    getRun().then((r) => { setRun(r); if (r.replay_of === opened.file) setShown((cur) => cur ?? 0) }, () => {})
  }, [opened.file])
  // While a run is on, ask how it is going a few times a second. Each answer is a new object,
  // which sets up the next ask; any other state ends the chain.
  useEffect(() => {
    if (run.state !== 'running') return
    const timer = setTimeout(() => getRun().then(
      (next) => {
        setRun(next)
        if (next.state === 'done' && started.current) { setShown(next.id); setRanDoc(started.current); setTab('replay') } // not another file's run
      },
      (e: Error) => setRun({ state: 'failed', id: run.id, error: `lost the server: ${e.message}` }),
    ), 300)
    return () => clearTimeout(timer)
  }, [run])

  if (!h || !doc) return <div className="loading">Loading the model</div>
  // A tab whose agent type is gone (renamed, deleted, undone) shows Main.
  if (owner !== null && !agentTypes(doc).some((a) => a.name === owner)) setTimeout(() => setOwner(null))
  // A pick made outside the canvas (the panel, after a rename) also shows the tab it is on.
  const selectKey = (k: string | null) => {
    const sc = k ? parseChartKey(k) : null
    const el = k && !sc ? parseKey(k) : null
    if (sc) setOwner(sc.owner)
    if (el) setOwner('agent' in el ? el.agent : el.owner)
    if (k && parsePlotKey(k)) setOwner(null)
    setSelected(k)
  }
  const problemCount = check.problems.filter((p) => !p.warning).length // warnings are listed, but do not stop a run
  const shownExpProblems = exp !== null ? expProblems : [] // the open experiment's recipe: listed, not counted against Run

  // Running a model runs its Python, and so does an experiment of it. Asked once per file in this tab.
  const trusted = () => {
    const key = `vz-trust:${opened.path}`
    if (hasCode(doc) && sessionStorage.getItem(key) !== 'yes') {
      if (!confirm('This model holds Python code. Running the model runs that code on this computer.\n\nRun it?')) return false
      sessionStorage.setItem(key, 'yes')
    }
    return true
  }
  const go = () => {
    if (!trusted()) return
    startRun(doc, opened.file).then((status) => { started.current = doc; setRun(status) }, (e: Error) => setNotice({ text: `Could not run: ${e.message}` }))
  }
  const failed = run.state === 'failed' && hidden !== run.id
  const stale = tab !== 'edit' && ranDoc !== null && ranDoc !== doc

  const openFloor = (tool: Tool = 'select') => {
    setOwner(null)
    setFloorTool((f) => ({ tool, n: f.n + 1 }))
    setFloor(true)
  }
  const add = (type: string, x: number, y: number) => {
    if (type in ELEMENT_OF) {
      if (owner !== null && type === 'Population') return // a population belongs to Main
      const l = ELEMENT_OF[type]
      const r = addElement(doc, owner, l, x, y, DATA_KINDS[type])
      change(r.doc)
      setSelected(elementKey(owner, l, r.name))
      return
    }
    if (type === 'Agent type') {
      const r = addAgentType(doc)
      change(r.doc)
      setFloor(false)
      setOwner(r.name)
      setSelected(`agents.${r.name}`)
      return
    }
    if (type in TOOL_OF) return openFloor(TOOL_OF[type])
    if (type in SC_KIND || type === 'Statechart' || type === 'Transition') return addToChart(type, x, y)
    if (owner !== null) return // blocks, pools, and charts live on Main's canvas
    if (type in CHART_KINDS) {
      const o = chartOrigin(doc)
      const r = addPlot(doc, CHART_KINDS[type], x - o.x, y - o.y)
      change(r.doc)
      return setSelected(plotKey(r.name))
    }
    const next = type === POOL ? addPool(doc, x, y) : addBlock(doc, type, x, y, STARTS[type])
    change(next)
    setSelected((type === POOL ? pools(next) : blocks(next)).at(-1)!.id)
  }
  // The Statechart section: a new chart at the drop; a state, branch, or final state in the chart of
  // what is picked (else the first chart; with none, a new chart first); a transition on a picked
  // state is a loop inside it (between two states, it is drawn from one to the other).
  const pickedChart = () => {
    const ref = selected ? parseChartKey(selected) : null
    return ref && ref.owner === owner && charts(doc, owner).some((c) => c.name === ref.chart) ? ref.chart : charts(doc, owner)[0]?.name
  }
  const addToChart = (type: string, x: number, y: number) => {
    if (type === 'Statechart') {
      const r = addChart(doc, owner, x, y)
      change(r.doc)
      return setSelected(chartKey(owner, r.name))
    }
    if (type === 'Transition') {
      const ref = selected ? parseChartKey(selected) : null
      if (!ref?.state) return setNotice({ text: 'Pick a state for a loop inside it, or drag from one state\'s edge to another to join them.' })
      const r = addTransition(doc, ref.owner, ref.chart, ref.state, ref.state)
      change(r.doc)
      return setSelected(transitionKey(ref.owner, ref.chart, { name: r.name }, 0))
    }
    let d = doc, chart = pickedChart()
    if (!chart) {
      const r = addChart(d, owner, x, y - 60)
      d = r.doc
      chart = r.name
      if (type === 'State') { change(d); return setSelected(stateKey(owner, chart, 'state')) }
    }
    const r = addState(d, owner, chart, SC_KIND[type], x, y)
    change(r.doc)
    setSelected(stateKey(owner, chart, r.name))
  }
  const addAtMiddle = (type: string) => {
    if (type in TOOL_OF) return openFloor(TOOL_OF[type])
    if (floor) setFloor(false) // the canvas must be there to put it on
    const box = canvas.current!.getBoundingClientRect()
    const at = flow.screenToFlowPosition({ x: box.left + box.width / 2, y: box.top + box.height / 2 })
    const chart = type in SC_KIND ? charts(doc, owner).find((c) => c.name === pickedChart()) : undefined
    if (chart && states(chart).length) { // a click puts a state clear of the others, under the lowest: only a drop puts one inside another
      const bs = states(chart).map(stateBox)
      return add(type, Math.min(...bs.map((b) => b.x)), Math.max(...bs.map((b) => b.y + b.h)) + 80)
    }
    if (type in CHART_KINDS && owner === null) { // a chart clicked in takes the next free spot on the Dashboard
      const o = chartOrigin(doc), p = nextSpot(doc)
      return add(type, o.x + p.x, o.y + p.y)
    }
    if (type in ELEMENT_OF) { // elements go in rows of six round the middle of the view, so clicks do not stack
      const n = (owner === null ? MAIN_LISTS : AGENT_LISTS).reduce((sum, l) => sum + list(doc, owner, l).length, 0)
      return add(type, at.x - 500 + (n % 6) * 170, at.y - 120 + Math.floor(n / 6) * 56)
    }
    const n = blocks(doc).length + pools(doc).length // a small step each time, so clicks do not stack
    add(type, at.x - 80 + (n % 5) * 24, at.y - 28 + (n % 5) * 24)
  }
  const goTo = (where: string) => {
    // a block or pool named `space` owns the problems that start with its id
    const first = where.split('.')[0]
    if (first === 'space' && find(doc, first)) { setFloor(false); setOwner(null); return setSelected(first) }
    // a problem about a place or a path shows it on the floor
    const id = /^space\.([A-Za-z_][A-Za-z0-9_]*)/.exec(where)?.[1]
    const sp = spaceOf(doc)
    if (id && sp?.places.some((p) => p.id === id)) { setFloor(true); return setFloorSel([{ place: id }]) }
    if (id && sp?.paths?.some((p) => p.id === id)) { setFloor(true); return setFloorSel([{ path: id }]) }
    if (where.startsWith('space')) return openFloor()
    setFloor(false)
    const pl = parsePlotKey(where) // a chart's problem: select the chart
    if (pl) { setOwner(null); return setSelected(plotKey(pl.name)) }
    const sc = parseChartKey(where) // a statechart's problem: select its state, transition, or chart
    if (sc) {
      setOwner(sc.owner)
      const c = charts(doc, sc.owner).find((x) => x.name === sc.chart)
      const i = c && sc.transition ? transitionIndex(c, sc.transition) : -1
      return setSelected(c && i >= 0 ? transitionKey(sc.owner, sc.chart, transitions(c)[i], i) : sc.state ? stateKey(sc.owner, sc.chart, sc.state) : chartKey(sc.owner, sc.chart))
    }
    const el = parseKey(where)
    if (el) {
      if ('agent' in el) { setOwner(el.agent); return setSelected(`agents.${el.agent}`) }
      setOwner(el.owner)
      return setSelected(elementKey(el.owner, el.list, el.name))
    }
    setOwner(null)
    const t = target(doc, where)
    const c = t.edge !== undefined ? conns(doc)[t.edge] : undefined
    setSelected(t.node ?? (typeof c?.from === 'string' ? c.from : null))
  }

  // Experiments live in their own files beside the model: these act on disk at once, not through undo.
  const expTaken = (n: string) => (exps ?? []).some((x) => x.name === n)
  const freeName = (base: string) => { let n = base, i = 1; while (expTaken(n)) n = `${base}_${++i}`; return n }
  const askExp = (title: string, start: string) => {
    const to = prompt(title, start)?.trim()
    if (!to) return null
    if (/[/\\]/.test(to) || to.startsWith('.')) { alert(`${to}: no slash, and not starting with a dot`); return null }
    if (expTaken(to)) { alert(`${to} is taken`); return null }
    return to
  }
  const expFailed = (what: string) => (e: Error) => setNotice({ text: `${what}: ${e.message}` })
  const newExp = async (mode: Mode) => {
    const name = askExp(`New ${MODES[mode]}: name`, freeName(mode))
    if (!name) return
    const run = (doc?.run ?? {}) as { until?: number; replications?: number }
    const recipe = newRecipe(mode, opened.name, { until: run.until, replications: run.replications, seed: typeof doc?.seed === 'number' ? doc.seed : undefined })
    await saveExperiment(opened.file, name, recipe, true).then(() => refreshExps().then(() => openExp(name)), expFailed('Not made'))
  }
  const renameExp = async (from: string) => {
    const to = askExp(`Rename ${from} to`, from)
    if (!to || to === from) return
    await flushExp(from) // its last edit goes into the file before the file moves
    await renameExperiment(opened.file, from, to).then(() => {
      setExpTabs((t) => t.map((x) => (x === from ? to : x)))
      setExp((cur) => (cur === from ? to : cur))
      return refreshExps()
    }, expFailed('Not renamed'))
  }
  const duplicateExp = async (from: string) => {
    const to = freeName(`${from}_copy`)
    await flushExp(from)
    await openExperiment(opened.file, from).then((o) => {
      if (!o.recipe) throw new Error(`${from} does not read: ${o.problems[0]?.message ?? ''}`)
      return saveExperiment(opened.file, to, o.recipe, true)
    }).then(() => refreshExps().then(() => openExp(to)), expFailed('Not duplicated'))
  }
  const deleteExp = async (name: string) => {
    if (!confirm(`Delete experiment ${name}? This removes the file ${name}.vzexp.json and its kept result.`)) return
    await flushExp(name) // so no save after the delete makes the file again
    await deleteExperiment(opened.file, name).then(() => { closeExp(name); return refreshExps() }, expFailed('Not deleted'))
  }
  const fromTree = (key: string, to: Owner) => {
    const e = expName(key)
    if (e !== null) return openExp(e)
    if (key === EXPERIMENTS_ROW) return
    setExp(null)
    if (key === SPACE_ROW) return openFloor()
    setFloor(false)
    setOwner(to)
    setSelected(key === MAIN_ROW ? null : key)
  }
  // Rename, duplicate, and delete from the tree, for a block or pool, an element, or an agent type.
  const treeItems = ({ key, owner: o }: { key: string; owner: Owner }): [string, (() => void) | null][] => {
    if (key === EXPERIMENTS_ROW) return (Object.keys(MODES) as Mode[]).map((m) => [`New ${MODES[m]}`, () => void newExp(m)])
    const e = expName(key)
    if (e !== null) return [['Rename', () => void renameExp(e)], ['Duplicate', () => void duplicateExp(e)], ['Delete', () => void deleteExp(e)]]
    if (parseChartKey(key)) return [['Delete', () => { change(removeChartKeys(doc, [key])); setSelected(null) }]] // renamed in its panel
    const pl = parsePlotKey(key)
    if (pl) {
      return [
        ['Rename', () => { const to = prompt(`Rename ${pl.name} to`, pl.name)?.trim(); if (!to || to === pl.name) return
          if (!NAME.test(to)) return alert(`${to}: letters, digits, and _ only, not starting with a digit`)
          if (plotTaken(doc, to)) return alert(`${to} is taken`)
          change(renamePlot(doc, pl.name, to)); setSelected(plotKey(to)) }],
        ['Duplicate', () => { const r = duplicatePlot(doc, pl.name); change(r.doc); setSelected(plotKey(r.name)) }],
        ['Delete', () => { change(removePlots(doc, [pl.name])); setSelected(null) }],
      ]
    }
    const el = parseKey(key)
    // `taken`: whether a name is already used where this one lives; a rename to it is refused
    const ask = (old: string, taken: (name: string) => boolean) => {
      const to = prompt(`Rename ${old} to`, old)?.trim()
      if (!to || to === old) return null
      if (!NAME.test(to)) { alert(`${to}: letters, digits, and _ only, not starting with a digit`); return null }
      if (taken(to)) { alert(`${to} is taken`); return null }
      return to
    }
    if (el && 'agent' in el) {
      return [
        ['Rename', () => { const to = ask(el.agent, (n) => typeTaken(doc, n)); if (to) { change(renameAgentType(doc, el.agent, to)); setOwner(to); setSelected(`agents.${to}`) } }],
        ['Delete', () => { change(removeAgentType(doc, el.agent)); setOwner(null); setSelected(null) }],
      ]
    }
    if (el) {
      return [
        ['Rename', () => { const to = ask(el.name, (n) => nameTaken(doc, el.owner, n)); if (to) { change(renameElement(doc, el.owner, el.list, el.name, to)); setSelected(elementKey(el.owner, el.list, to)) } }],
        ['Duplicate', () => { const r = duplicateElement(doc, el.owner, el.list, el.name); change(r.doc); setSelected(elementKey(el.owner, el.list, r.name)) }],
        ['Delete', () => { change(removeElement(doc, el.owner, el.list, el.name)); setSelected(null) }],
      ]
    }
    if (o === null && find(doc, key)) {
      return [
        ['Rename', () => { const to = ask(key, (n) => nameTaken(doc, null, n)); if (to) { change(renameItem(doc, key, to)); setSelected(to) } }],
        ['Duplicate', () => { copy([key]); pasteClip() }],
        ['Delete', () => { change(remove(doc, [key])); setSelected(null) }],
      ]
    }
    return [['Edit the floor', key === SPACE_ROW ? () => openFloor() : null]]
  }
  // What the canvas's moves and deletes do: blocks and pools, elements, and the floor apart.
  const moveOnCanvas = (to: Record<string, { x: number; y: number }>) => {
    let next = doc
    const items = Object.fromEntries(Object.entries(to).filter(([k]) => find(doc, k)))
    if (Object.keys(items).length) next = move(next, items)
    next = moveElements(next, owner, to)
    next = moveStates(next, owner, to)
    const o = chartOrigin(doc) // a chart's x and y are its Dashboard place: the canvas shows it from this origin
    next = movePlots(next, Object.fromEntries(Object.entries(to).filter(([k]) => parsePlotKey(k)).map(([k, p]) => [k, { x: p.x - o.x, y: p.y - o.y }])))
    const box = floorBox(doc)
    if (to[FLOOR] && box) next = setSpace(next, { origin: originAt(box, to[FLOOR]) })
    change(next)
  }
  const removeOnCanvas = (nodes: string[], edges: number[], trans: string[] = []) => {
    let next = disconnect(doc, edges)
    for (const k of nodes) {
      const el = parseKey(k)
      if (el && 'list' in el) next = removeElement(next, el.owner, el.list, el.name)
    }
    next = removePlots(next, nodes.map(parsePlotKey).filter((r) => r !== null).map((r) => r!.name))
    next = removeChartKeys(next, [...trans, ...nodes])
    change(remove(next, nodes.filter((k) => find(doc, k))))
  }
  // Statechart keys: transitions first (by index, highest first), then states, then whole charts.
  const removeChartKeys = (d: Doc, keys: string[]): Doc => {
    const refs = keys.map(parseChartKey).filter((r): r is NonNullable<typeof r> => r !== null)
    const byChart = new Map<string, { owner: Owner; chart: string; ts: number[]; ss: string[]; all: boolean }>()
    for (const r of refs) {
      const k = `${r.owner}|${r.chart}`
      const e = byChart.get(k) ?? { owner: r.owner, chart: r.chart, ts: [], ss: [], all: false }
      const c = charts(d, r.owner).find((x) => x.name === r.chart)
      if (r.transition && c) { const i = transitionIndex(c, r.transition); if (i >= 0) e.ts.push(i) }
      else if (r.state) e.ss.push(r.state)
      else e.all = true
      byChart.set(k, e)
    }
    for (const e of byChart.values()) {
      if (e.all) { d = removeChart(d, e.owner, e.chart); continue }
      if (e.ts.length) d = removeTransitions(d, e.owner, e.chart, e.ts)
      if (e.ss.length) d = removeStates(d, e.owner, e.chart, e.ss)
    }
    return d
  }
  // A transition drawn from one state to another (or to itself: a loop inside it).
  const transitionOnCanvas = (from: string, to: string) => {
    const a = parseChartKey(from), b = parseChartKey(to)
    if (!a?.state || !b?.state || a.owner !== b.owner || a.chart !== b.chart) return setNotice({ text: 'A transition joins two states of one statechart.' })
    const r = addTransition(doc, a.owner, a.chart, a.state, b.state)
    change(r.doc)
    setSelected(transitionKey(a.owner, a.chart, { name: r.name }, 0))
  }
  const resizeOnCanvas = (key: string, b: { x: number; y: number; w: number; h: number }) => {
    const pl = parsePlotKey(key)
    if (pl) return change(resizePlot(doc, pl.name, b))
    const r = parseChartKey(key)
    if (!r?.state) return
    change(resizeState(doc, r.owner, r.chart, r.state, b))
  }

  const contextItems = (c: NonNullable<typeof context>): [string, (() => void) | null][] => {
    if (c.tree) return treeItems(c.tree)
    if (c.edge !== undefined) return [['Delete', () => change(disconnect(doc, [c.edge!]))]]
    if (c.node === FLOOR) return [['Edit the floor', () => openFloor()]]
    if (c.node !== undefined && (parseKey(c.node) || parseChartKey(c.node) || parsePlotKey(c.node))) return treeItems({ key: c.node, owner })
    if (c.node !== undefined) {
      const ids = picked.includes(c.node) ? picked : [c.node]
      return [
        ['Duplicate', () => { copy(ids); pasteClip() }],
        ['Copy', () => copy(ids)],
        ['Cut', () => cut(ids)],
        ['Delete', () => { change(remove(doc, ids)); pick([]) }],
      ]
    }
    return [
      ['Paste here', c.paste ? () => pasteClip(flow.screenToFlowPosition({ x: c.x, y: c.y })) : null],
      ['Select all', selectAll],
      ['Tidy layout', tidy],
    ]
  }
  const onMenu = (c: NonNullable<typeof context>) => {
    if (c.node !== undefined && !picked.includes(c.node)) pick([c.node]) // the menu acts on what it shows picked
    setContext({ ...c, paste: clip.current !== null })
  }

  return (
    <div className="app">
      <header className="bar">
        <span className="brand" aria-hidden="true">vz</span>
        <details className="menu" ref={menu} onClick={(e) => { if ((e.target as HTMLElement).closest('.items')) menu.current!.open = false }}>
          <summary>File</summary>
          <div className="items">
            <button onClick={fileNew}>New</button>
            <button onClick={() => { if (mayLeave()) navigate('/') }}>Open</button>
            <button onClick={() => save()}>Save</button>
            <button onClick={saveAs}>Save as</button>
            <button onClick={rename}>Rename</button>
            {shown === null
              ? <><span className="muted">Download trace</span><span className="muted">Download report</span></>
              : <><a href="/api/run/trace" download>Download trace</a><a href={`/api/run/report?run=${shown}`} download={`${opened.name.replace(/\.vz\.json$/, '')}-report.html`}>Download report</a></>}
          </div>
        </details>
        <span className="doc">
          <span className="doc-name" title={opened.path}>{opened.name}</span>
          {tab === 'edit' && <span className={`state ${dirty ? 'dirty' : 'muted'}`}>{dirty ? 'unsaved edits' : 'saved'}</span>}
        </span>
        <span className="sep" />
        <span className="tabs">
          <button className={tab === 'edit' ? 'on' : ''} onClick={() => setTab('edit')}>Edit</button>
          <button className={tab === 'replay' ? 'on' : ''} disabled={shown === null} title={shown === null ? 'run the model first' : undefined} onClick={() => setTab('replay')}>Replay</button>
          <button className={tab === 'results' ? 'on' : ''} disabled={shown === null} title={shown === null ? 'run the model first' : undefined} onClick={() => setTab('results')}>Results</button>
        </span>
        {stale && <span className="dirty small">the model has changed since this run</span>}
        {tab === 'results' && <a href="/api/run/trace">Download the trace</a>}
        <span className="grow" />
        {tab === 'edit' && (
          <>
            <button className="icon ghost" aria-label="Undo" title="Undo (Ctrl+Z)" onClick={() => setH(undo(h))} disabled={!h.past.length}><Icon name="undo" /></button>
            <button className="icon ghost" aria-label="Redo" title="Redo (Ctrl+Shift+Z)" onClick={() => setH(redo(h))} disabled={!h.future.length}><Icon name="redo" /></button>
            <label className="switch" title="save 1 s after each edit"><input type="checkbox" checked={auto}
              onChange={(e) => { const on = e.target.checked; savePrefs({ ...loadPrefs(), autosave: on }); setAuto(on) }} /> Auto save</label>
            <button title="Save (Ctrl+S)" onClick={() => save()} disabled={!dirty && stamp !== null}>Save</button>
            <span className="sep" />
          </>
        )}
        <button className="icon ghost" title="keyboard shortcuts (?)" onClick={() => setHelp(true)}>?</button>
        {run.state === 'running'
          ? (
            <>
              <span className="running">Running{run.reps ? `: run ${(run.rep ?? 0) + 1} of ${run.reps}` : ''}, {Math.floor(run.elapsed ?? 0)} s</span>
              <button onClick={() => cancelRun().then(setRun, () => {})}>Cancel</button>
            </>
          )
          : <button className="run" onClick={go} disabled={problemCount > 0} title={problemCount ? 'fix the problems first' : 'run the model on the screen'}><Icon name="play" />Run</button>}
      </header>
      {notice && (
        <div className="err">
          {notice.text}
          {notice.stale && <><button onClick={() => save(true)}>Overwrite</button><button onClick={reload}>Load the file from disk</button></>}
          <button onClick={() => setNotice(null)}>Dismiss</button>
        </div>
      )}
      {restore && (
        <div className="note">
          This file has unsaved edits from before{restore.changed ? ', and the file has changed on disk since they were made' : ''}.
          <button onClick={() => { change(restore.doc); if (restore.changed) setStamp(restore.stamp); setRestore(null) }}>Restore</button>
          <button onClick={() => { clearDraft(root, opened.file); setRestore(null) }}>Discard</button>
        </div>
      )}
      {failed && (
        <div className="err">
          <div>
            The run failed{run.error ? `: ${run.error}` : '.'}
            {run.problems && <ul>{run.problems.map((p, i) => <li key={i}><b>{p.where}</b> {p.message}</li>)}</ul>}
          </div>
          {run.node && <button onClick={() => { setTab('edit'); setSelected(run.node!) }}>Show {run.node}</button>}
          <button onClick={() => setHidden(run.id)}>Dismiss</button>
        </div>
      )}
      <div className="main" style={{ display: tab === 'edit' ? undefined : 'none' }}>
        <aside className="dock left">
          <div className="tabs dock-tabs" role="tablist" aria-label="Left dock">
            <button role="tab" aria-selected={dock === 'model'} className={dock === 'model' ? 'on' : ''} onClick={() => setDock('model')}>Model</button>
            <button role="tab" aria-selected={dock === 'palette'} className={dock === 'palette' ? 'on' : ''} onClick={() => setDock('palette')}>Palette</button>
          </div>
          {dock === 'model'
            ? <Tree doc={doc} exps={exps} selected={exp !== null ? expKey(exp) : floor ? SPACE_ROW : selected ?? (owner === null ? MAIN_ROW : `agents.${owner}`)} onSelect={fromTree} onMenu={(m) => setContext({ x: m.x, y: m.y, tree: { key: m.key, owner: m.owner } })} />
            : <Palette types={Object.keys(opened.catalog.types)} about={opened.catalog.about} onAdd={addAtMiddle} agentTab={owner !== null} />}
        </aside>
        <div className="centre">
          <div className="tabs type-tabs" role="tablist" aria-label="Agent types">
            <button role="tab" aria-selected={owner === null && !floor && exp === null} className={owner === null && exp === null ? 'on' : ''} onClick={() => { setExp(null); setFloor(false); setOwner(null); setSelected(null) }}>Main</button>
            {agentTypes(doc).map((a) => (
              <button key={a.name} role="tab" aria-selected={owner === a.name && exp === null} className={owner === a.name && exp === null ? 'on' : ''} onClick={() => { setExp(null); setFloor(false); setOwner(a.name); setSelected(null) }}>{a.name}</button>
            ))}
            {expTabs.map((n) => (
              <span key={`exp:${n}`} className={`exp-tab${exp === n ? ' on' : ''}`}>
                <button role="tab" aria-selected={exp === n} className={exp === n ? 'on' : ''} onClick={() => openExp(n)}>{n}</button>
                <button className="ghost close" aria-label={`close ${n}`} title="close" onClick={() => closeExp(n)}>x</button>
              </span>
            ))}
            {floor && <span className="crumb">Main / Floor<button onClick={() => setFloor(false)}>Back to the canvas</button></span>}
          </div>
          <div className="chart" ref={canvas}>
            {exp !== null ? <Experiment key={exp} file={opened.file} name={exp} onProblems={setExpProblems} onMode={refreshExps} trusted={trusted} onRan={refreshExps} flush={expFlush} /> : floor ? <FloorEdit key={floorTool.n} start={floorTool.tool} doc={doc} file={opened.file} moves={picked} sel={floorSel} onSel={setFloorSel} onChange={(d) => change(startSpace(d))} onNotice={(text) => setNotice({ text })} /> : <Canvas
              key={owner ?? ''} doc={doc} check={check} owner={owner} onOpenFloor={() => openFloor()} picked={picked} onPick={pick} onAdd={add}
              onMove={moveOnCanvas}
              onConnect={(from, out, to, inp) => change(connect(doc, from, out, to, inp))}
              onTransition={transitionOnCanvas}
              onResize={resizeOnCanvas}
              onRemove={removeOnCanvas}
              onMenu={onMenu}
              previews={previews}
            />}
          </div>
          <div className="bottom-dock">
            <div className="tabs dock-tabs" role="tablist" aria-label="Bottom dock">
              <button role="tab" aria-selected={bottom === 'problems'} className={bottom === 'problems' ? 'on' : ''} onClick={() => setBottom('problems')}>Problems{problemCount + shownExpProblems.length ? ` (${problemCount + shownExpProblems.length})` : ''}</button>
              <button role="tab" aria-selected={bottom === 'console'} className={bottom === 'console' ? 'on' : ''} onClick={() => setBottom('console')}>Console</button>
            </div>
            <div className="dock-body" role="tabpanel" aria-label={bottom === 'problems' ? 'Problems' : 'Console'}>
              {bottom === 'problems'
                ? (check.problems.length || shownExpProblems.length
                  ? <>
                    {check.problems.map((p, i) => <div key={i} className={`problem-line${p.warning ? ' warning' : ''}`} onClick={() => goTo(p.where)}>{p.warning && <span className="tag">warning</span>}<b>{p.where}</b> {p.message}</div>)}
                    {shownExpProblems.map((p, i) => <div key={`e${i}`} className="problem-line" data-experiment={exp}><span className="tag">{exp}</span><b>{p.where}</b> {p.message}</div>)}
                  </>
                  : <div className="muted">Nothing to fix.</div>)
                : <Console run={run} onShow={(node) => { setSelected(node) }} />}
            </div>
          </div>
        </div>
        {exp !== null ? null : floor
          ? <FloorPanel doc={doc} check={check} sel={floorSel} onChange={change} onSel={setFloorSel} />
          : <Panel doc={doc} check={check} catalog={opened.catalog} selected={selected} owner={owner} onChange={change} onSelect={selectKey} />}
      </div>
      {tab === 'edit' && (
        <footer className="status">
          <span className={problemCount ? 'bad' : 'ok'}><Icon name={problemCount ? 'alert' : 'check'} />{problemCount ? count(problemCount, 'problem') : 'no problems'}</span>
          <span>{count(blocks(doc).length, 'block')}</span>
          <span>{count(pools(doc).length, 'pool')}</span>
          <span>{count(conns(doc).length, 'connection')}</span>
          <span className="grow" />
          <span className="path mono" title={opened.path}>{opened.path}</span>
        </footer>
      )}
      {/* Keyed by the run, so a new run starts the replay and the report afresh. The replay gets its
          own React Flow store: inside the editor's it would share nodes with the canvas. */}
      {tab === 'replay' && shown !== null && <div className="tab"><ReactFlowProvider><App key={shown} at={ranAt} picture={(name) => pictureUrl(opened.file, name)} trustKey={`vz-trust:${opened.path}`} onSelect={(id) => { setTab('edit'); setSelected(id) }} /></ReactFlowProvider></div>}
      {tab === 'results' && shown !== null && <Results key={shown} run={shown} />}
      {context && <Menu x={context.x} y={context.y} items={contextItems(context)} onClose={closeContext} />}
      {help && (
        <div className="help" onClick={() => setHelp(false)}>
          <div role="dialog" aria-label="Keyboard shortcuts" onClick={(e) => e.stopPropagation()}>
            <h3>Keyboard shortcuts</h3>
            <table>
              <tbody>
                {SHORTCUTS.map(([keys, what]) => <tr key={keys}><td>{keys.split(', ').map((k) => <kbd key={k}>{k}</kbd>)}</td><td>{what}</td></tr>)}
              </tbody>
            </table>
            <p className="muted">Ctrl is Cmd on a Mac. Only Ctrl+S works while typing in a box.</p>
            <button className="primary" onClick={() => setHelp(false)}>Close</button>
          </div>
        </div>
      )}
    </div>
  )
}
