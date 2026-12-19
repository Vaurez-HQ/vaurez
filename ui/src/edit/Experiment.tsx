// The experiment page: a centre tab per experiment of the open model, over its recipe file. Every
// edit is a pure function on the recipe (experiments.ts) and is saved a moment after the last one;
// the server writes nothing when the recipe is as the file holds it.
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { cancelExperiment, getChoices, getExperimentRun, openExperiment, saveExperiment, startExperiment, type ExpStatus, type OpenedExp } from './api'
import type { Problem } from './doc'
import { Results } from './ExperimentResults'
import {
  addInput, addMetric, bindingLabel, progress, caseCount, choiceFor, MODES, parseList, rangeList, removeInput, removeMetric,
  renameInput, renameMetric, setDraws, setMode, setSampler, setSetting, setValues,
  type Choice, type Choices, type Mode, type Recipe, type Sampler, type Scalar,
} from './experiments'

interface Props {
  file: string
  name: string
  onProblems: (problems: Problem[]) => void // the recipe's, for the bottom dock
  onMode: () => void // the mode changed: the tree's glyph follows
  trusted: () => boolean // the model's code may run (asked once per file, as Run asks)
  onRan: () => void // a run kept a result: the tree knows
  flush: { current: (() => Promise<unknown>) | null } // the Editor sends a pending edit through this before it renames, copies, or deletes the file
}

const NAME = /^[A-Za-z_][A-Za-z0-9_]*$/
const show = (v: unknown) => (typeof v === 'number' ? String(v) : JSON.stringify(v))

// A number typed in a box: kept as text while it is not a number yet; each number is committed.
function NumberBox({ label, value, onCommit, int = false }: { label: string; value: number | undefined; onCommit: (v: number) => void; int?: boolean }) {
  const [text, setText] = useState(value === undefined ? '' : String(value))
  useEffect(() => { setText((t) => (Number(t) === value ? t : value === undefined ? '' : String(value))) }, [value])
  return (
    <input aria-label={label} inputMode="decimal" value={text} className={text.trim() && !Number.isFinite(Number(text)) ? 'bad' : ''}
      onChange={(e) => {
        setText(e.target.value)
        const v = Number(e.target.value)
        if (e.target.value.trim() && Number.isFinite(v) && (!int || Number.isInteger(v))) onCommit(v)
      }} />
  )
}

// A text that commits on Enter or leaving the box; `commit` returns an error to show, or null.
function TextBox({ label, value, commit }: { label: string; value: string; commit: (text: string) => string | null }) {
  const [text, setText] = useState(value)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => { setText(value); setError(null) }, [value])
  const done = () => { if (text !== value) setError(commit(text)) }
  return (
    <span className="textbox">
      <input aria-label={label} value={text} className={error ? 'bad' : ''} onChange={(e) => setText(e.target.value)} onBlur={done}
        onKeyDown={(e) => { if (e.key === 'Enter') done(); if (e.key === 'Escape') { setText(value); setError(null) } }} />
      {error && <span className="bad small" role="alert">{error}</span>}
    </span>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return <details className="section" open><summary>{title}</summary>{children}</details>
}

export function Experiment({ file, name, onProblems, onMode, trusted, onRan, flush }: Props) {
  const [opened, setOpened] = useState<OpenedExp | null>(null)
  const [recipe, setRecipe] = useState<Recipe | null>(null)
  const [choices, setChoices] = useState<Choices | null>(null)
  const [cases, setCases] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState<'saved' | 'saving' | string>('saved')
  const [run, setRun] = useState<ExpStatus | null>(null) // the server's experiment run, while it is this page's concern
  const [refused, setRefused] = useState<string | null>(null)
  const [kept, setKept] = useState(0) // bumped when a run keeps a new result
  const [writes, setWrites] = useState(0) // bumped when a save wrote the file: the result's notice follows
  const mine = useRef(-1) // the id of the run this page started
  const onProblemsRef = useRef(onProblems)
  onProblemsRef.current = onProblems
  const live = useRef(true) // still on the screen: a save that ends after the page is gone tells the dock nothing

  useEffect(() => {
    openExperiment(file, name).then((o) => { setOpened(o); setRecipe(o.recipe); setCases(o.cases); onProblemsRef.current(o.problems) },
      (e: Error) => setError(e.message))
    getChoices(file).then(setChoices, (e: Error) => setError(`the model's choices: ${e.message}`))
  }, [file, name])
  useEffect(() => { live.current = true; return () => { live.current = false; onProblemsRef.current([]) } }, [])
  // A run of this experiment may be going from before the page opened.
  useEffect(() => {
    getExperimentRun().then((s) => { if (s.state === 'running' && s.file === file && s.name === name) { mine.current = s.id; setRun(s) } }, () => {})
  }, [file, name])
  // While it runs, ask how it goes a few times a second; each answer sets up the next ask.
  useEffect(() => {
    if (run?.state !== 'running') return
    const t = setTimeout(() => getExperimentRun().then((s) => {
      if (s.id !== mine.current) return setRun(null)
      setRun(s)
      if (s.state === 'done') { setKept((k) => k + 1); onRan() }
    }, (e: Error) => setRun({ ...run, state: 'failed', error: `lost the server: ${e.message}` })), 250)
    return () => clearTimeout(t)
  }, [run, onRan])

  // Saves go one at a time, the newest recipe each time, a moment after the last edit.
  const queue = useRef<Promise<unknown>>(Promise.resolve())
  const latest = useRef<Recipe | null>(null)
  const sent = useRef<Recipe | null>(null)
  const save = useCallback((): Promise<unknown> => {
    queue.current = queue.current.then(() => {
      const r = latest.current
      if (!r || r === sent.current) return
      sent.current = r
      setSaving('saving')
      return saveExperiment(file, name, r).then(
        (s) => {
          if (!live.current) return
          setCases(s.cases); onProblemsRef.current(s.problems); if (s.written) setWrites((w) => w + 1); if (latest.current === r) setSaving('saved')
        },
        (e: Error) => setSaving(`not saved: ${e.message}`),
      )
    })
    return queue.current
  }, [file, name])
  useEffect(() => {
    if (!recipe || recipe === opened?.recipe) return
    latest.current = recipe
    setSaving('unsaved')
    const t = setTimeout(save, 300)
    return () => clearTimeout(t)
  }, [recipe, opened, save])
  // Leaving the page (another tab, its x, a tree row) does not wait for the timer: the last edit is
  // sent now, to the name it was made under. A rename from the tree sends it first, through `flush`.
  useEffect(() => {
    flush.current = save
    return () => {
      flush.current = null
      if (latest.current && latest.current !== sent.current) void save()
    }
  }, [save, flush])

  const go = async () => {
    setRefused(null)
    if (!trusted()) return
    await save() // the run reads the file: what is on the screen goes in it first
    startExperiment(file, name).then((s) => { mine.current = s.id; setRun(s) }, (e: Error) => setRefused(e.message))
  }
  const cancel = () => cancelExperiment().then(setRun, () => {})

  if (error) return <div className="exp-page"><div className="err">{error}</div></div>
  if (!opened) return <div className="exp-page loading">Loading the experiment</div>
  if (!recipe) {
    return (
      <div className="exp-page" aria-label={`Experiment ${name}`}>
        <h2>{name}</h2>
        <div className="err">This recipe does not read: {opened.problems[0]?.message}. Fix it in a text editor, or delete it from the Model tree.</div>
      </div>
    )
  }
  const edit = (next: Recipe) => setRecipe(next)
  const values: Record<string, Scalar> = {} // each input's value in the model, when the lists offer it
  for (const [n, b] of Object.entries(recipe.inputs ?? {})) {
    const c = choices && choiceFor(choices.inputs, b)
    if (c) values[n] = c.value
  }

  return (
    <div className="exp-page" aria-label={`Experiment ${name}`} data-kept={kept}>
      <div className="exp-head">
        <h2>{name}<span className="muted"> {MODES[recipe.mode] ?? recipe.mode}</span></h2>
        <span className={`state small ${saving === 'saved' ? 'muted' : saving.startsWith('not') ? 'bad' : 'dirty'}`} data-save={saving}>{saving}</span>
        <span className="grow" />
        {run?.state === 'running'
          ? <><span className="running" data-run="running">{progress(run)}</span><button onClick={cancel}>Cancel</button></>
          : <button className="run" onClick={() => void go()}>Run experiment</button>}
      </div>
      {refused && <div className="err" role="alert" data-refused>Run refused: {refused}</div>}
      {run && run.state !== 'running' && (
        <div className={run.state === 'failed' ? 'err' : 'note'} data-run={run.state}>
          {run.state === 'done' ? `The experiment finished in ${Math.round(run.elapsed ?? 0)} s.`
            : run.state === 'cancelled' ? 'The experiment was cancelled; the last kept result stays.'
            : `The experiment failed: ${run.error}`}
          <button onClick={() => setRun(null)}>Dismiss</button>
        </div>
      )}

      <Section title="General">
        <div className="exp-grid">
          <label>Mode
            <select aria-label="mode" value={recipe.mode} onChange={(e) => { edit(setMode(recipe, e.target.value as Mode, values)); setTimeout(onMode, 600) }}>
              {(Object.keys(MODES) as Mode[]).map((m) => <option key={m} value={m}>{MODES[m]}</option>)}
            </select>
          </label>
          <label>Until<NumberBox label="until" value={recipe.until} onCommit={(v) => edit(setSetting(recipe, 'until', v))} /></label>
          <label>Warmup<NumberBox label="warmup" value={recipe.warmup ?? 0} onCommit={(v) => edit(setSetting(recipe, 'warmup', v))} /></label>
          <label>Seed<NumberBox label="seed" int value={recipe.seed} onCommit={(v) => edit(setSetting(recipe, 'seed', v))} /></label>
          <label>Replications<NumberBox label="replications" int value={recipe.replications} onCommit={(v) => edit(setSetting(recipe, 'replications', v))} /></label>
          {recipe.mode === 'monte_carlo' && recipe.sampling && (
            <label>Draws<NumberBox label="draws" int value={recipe.sampling.draws} onCommit={(v) => edit(setDraws(recipe, v))} /></label>
          )}
        </div>
        <div className="muted small" data-cases={cases ?? ''}>
          {recipe.mode === 'monte_carlo'
            ? (recipe.sampling ? `${recipe.sampling.draws} draws of the sampled inputs, ${recipe.replications} replications each` : `over seeds: ${recipe.replications} replications at the model's values`)
            : `${caseCount(recipe, values)} cases, ${recipe.replications} replications each`}
        </div>
      </Section>

      <Section title="Inputs">
        <Inputs recipe={recipe} choices={choices} values={values} onChange={edit} />
      </Section>

      <Section title="Metrics">
        <Metrics recipe={recipe} choices={choices} onChange={edit} />
      </Section>

      <Section title="Results">
        <Results file={file} name={name} refresh={`${kept}:${writes}`} />
      </Section>
    </div>
  )
}

function Inputs({ recipe, choices, values, onChange }: { recipe: Recipe; choices: Choices | null; values: Record<string, Scalar>; onChange: (r: Recipe) => void }) {
  const [pick, setPick] = useState('')
  const inputs = Object.entries(recipe.inputs ?? {})
  const lists = recipe.mode === 'variation' ? recipe.grid : recipe.mode === 'sensitivity' ? recipe.axes : undefined
  const add = () => {
    const c = choices?.inputs[Number(pick)]
    if (c) onChange(addInput(recipe, c).recipe)
  }
  return (
    <>
      <table className="exp-table" aria-label="inputs">
        <thead><tr><th>Name</th><th>Binds</th><th>Model value</th><th>{recipe.mode === 'monte_carlo' ? 'Sampled' : 'Values'}</th><th /></tr></thead>
        <tbody>
          {inputs.map(([n, b]) => {
            const c = choices && choiceFor(choices.inputs, b)
            return (
              <tr key={n} data-input={n}>
                <td><TextBox label={`name of input ${n}`} value={n} commit={(to) => {
                  if (!NAME.test(to)) return 'letters, digits, and _ only, not starting with a digit'
                  if (to in (recipe.inputs ?? {})) return `${to} is taken`
                  onChange(renameInput(recipe, n, to)); return null
                }} /></td>
                {/* A binding the lists do not offer (written by hand) shows as its text, and still runs. */}
                <td className="mono small">{c ? bindingLabel(b) : <span title="not in the model's lists">{JSON.stringify(b)}</span>}</td>
                <td className="mono">{n in values ? show(values[n]) : ''}</td>
                <td>{recipe.mode === 'monte_carlo'
                  ? <SamplerCell name={n} sampler={recipe.sampling?.inputs[n]} onSet={(s) => onChange(setSampler(recipe, n, s))} />
                  : <ValuesCell name={n} list={lists?.[n]} onSet={(l) => onChange(setValues(recipe, n, l))} />}</td>
                <td><button className="ghost" aria-label={`remove input ${n}`} onClick={() => onChange(removeInput(recipe, n))}>Remove</button></td>
              </tr>
            )
          })}
          {!inputs.length && <tr><td colSpan={5} className="muted">No inputs: {recipe.mode === 'monte_carlo' ? 'the cases differ by seed only.' : 'add one from the list below.'}</td></tr>}
        </tbody>
      </table>
      <div className="exp-add">
        <select aria-label="input to add" value={pick} onChange={(e) => setPick(e.target.value)}>
          <option value="">{choices ? 'an input of the model' : 'loading the model'}</option>
          {choices?.inputs.map((c: Choice, i) => <option key={i} value={i}>{c.name}: {bindingLabel(c.binding)} = {show(c.value)}</option>)}
        </select>
        <button onClick={add} disabled={pick === ''}>Add input</button>
      </div>
    </>
  )
}

// Variation and Sensitivity: a typed list, or a from, to, step range that becomes one.
function ValuesCell({ name, list, onSet }: { name: string; list: Scalar[] | undefined; onSet: (l: Scalar[]) => void }) {
  const [range, setRange] = useState<{ from: string; to: string; step: string } | null>(null)
  const [error, setError] = useState<string | null>(null)
  return (
    <div className="values-cell">
      <TextBox label={`values of ${name}`} value={(list ?? []).map(show).join(', ')} commit={(t) => {
        try { onSet(parseList(t)); return null } catch (e) { return (e as Error).message }
      }} />
      {range
        ? (
          <span className="range">
            {(['from', 'to', 'step'] as const).map((k) => (
              <input key={k} aria-label={`${k} of ${name}`} placeholder={k} value={range[k]} onChange={(e) => setRange({ ...range, [k]: e.target.value })} />
            ))}
            <button onClick={() => {
              try { onSet(rangeList(Number(range.from), Number(range.to), Number(range.step))); setRange(null); setError(null) } catch (e) { setError((e as Error).message) }
            }}>Set range</button>
            {error && <span className="bad small" role="alert">{error}</span>}
          </span>
        )
        : <button className="ghost small" aria-label={`range of ${name}`} onClick={() => setRange({ from: '', to: '', step: '' })}>Range</button>}
    </div>
  )
}

// Monte Carlo: fixed (the cases differ by seed), or sampled from uniform, tri, or a list of choices.
function SamplerCell({ name, sampler, onSet }: { name: string; sampler: Sampler | undefined; onSet: (s: Sampler | null) => void }) {
  const kind = !sampler ? 'fixed' : 'choices' in sampler ? 'choices' : sampler.dist
  const numbers = !sampler ? [] : 'choices' in sampler ? sampler.choices : sampler.args
  const start: Record<string, Sampler | null> = { fixed: null, uniform: { dist: 'uniform', args: [0, 1] }, tri: { dist: 'tri', args: [0, 0.5, 1] }, choices: { choices: [] } }
  return (
    <div className="values-cell">
      <select aria-label={`sampler of ${name}`} value={kind} onChange={(e) => onSet(start[e.target.value])}>
        <option value="fixed">fixed</option><option value="uniform">uniform</option><option value="tri">triangular</option><option value="choices">choices</option>
      </select>
      {sampler && (
        <TextBox label={`${kind === 'choices' ? 'choices' : 'arguments'} of ${name}`} value={numbers.map(show).join(', ')} commit={(t) => {
          try {
            const l = parseList(t)
            onSet('choices' in sampler ? { choices: l } : { dist: sampler.dist, args: l as number[] })
            return null
          } catch (e) { return (e as Error).message }
        }} />
      )}
    </div>
  )
}

const SCOPES = ['system', 'block', 'pool', 'var', 'population'] as const

function Metrics({ recipe, choices, onChange }: { recipe: Recipe; choices: Choices | null; onChange: (r: Recipe) => void }) {
  const [scope, setScope] = useState<(typeof SCOPES)[number]>('system')
  const [item, setItem] = useState('')
  const [metric, setMetric] = useState('')
  const [label, setLabel] = useState('')
  const m = choices?.metrics
  const items = scope === 'system' || !m ? [] : Object.keys(m[scope])
  const offered = !m ? [] : scope === 'system' ? m.system : m[scope][item] ?? []
  const add = () => {
    if (!metric || (scope !== 'system' && !item)) return
    onChange(addMetric(recipe, scope, item, metric, label.trim() || undefined).recipe)
    setLabel('')
  }
  return (
    <>
      <table className="exp-table" aria-label="metrics">
        <thead><tr><th>Name</th><th>Scope</th><th>Item</th><th>Metric</th><th /></tr></thead>
        <tbody>
          {Object.entries(recipe.metrics).map(([n, [s, id, what]]) => (
            <tr key={n} data-metric={n}>
              <td><TextBox label={`name of metric ${n}`} value={n} commit={(to) => {
                if (!to.trim()) return 'a metric needs a name'
                if (to in recipe.metrics) return `${to} is taken`
                onChange(renameMetric(recipe, n, to)); return null
              }} /></td>
              <td>{s}</td><td className="mono">{id}</td><td className="mono">{what}</td>
              <td><button className="ghost" aria-label={`remove metric ${n}`} onClick={() => onChange(removeMetric(recipe, n))}>Remove</button></td>
            </tr>
          ))}
          {!Object.keys(recipe.metrics).length && <tr><td colSpan={5} className="muted">No metrics yet: an experiment reports at least one.</td></tr>}
        </tbody>
      </table>
      <div className="exp-add">
        <select aria-label="scope" value={scope} onChange={(e) => { setScope(e.target.value as typeof scope); setItem(''); setMetric('') }}>
          {SCOPES.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        {scope !== 'system' && (
          <select aria-label="item" value={item} onChange={(e) => { setItem(e.target.value); setMetric('') }}>
            <option value="">{items.length ? `a ${scope}` : `no ${scope} in the model`}</option>
            {items.map((i) => <option key={i} value={i}>{i}</option>)}
          </select>
        )}
        <select aria-label="metric" value={metric} onChange={(e) => setMetric(e.target.value)}>
          <option value="">a metric</option>
          {offered.map((x) => <option key={x} value={x}>{x}</option>)}
        </select>
        <input aria-label="new metric name" placeholder="name (optional)" value={label} onChange={(e) => setLabel(e.target.value)} />
        <button onClick={add} disabled={!metric || (scope !== 'system' && !item)}>Add metric</button>
      </div>
    </>
  )
}
