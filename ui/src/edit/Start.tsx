import { Icon } from '../look'
import { openModel, saveModel, type Files } from './api'
import { fileName, load } from './prefs'

export const fileUrl = (file: string) => `?file=${encodeURIComponent(file)}`

// Asks for a file name; null when cancelled or not a name (said so).
export function askName(question: string, start = ''): string | null {
  const typed = prompt(question, start)
  if (typed === null) return null
  const file = fileName(typed)
  if (!file) alert(`"${typed}" cannot be a model file name here: no leading /, no part starting with a dot.`)
  return file
}

// New: asks a name and writes the empty model at once, so a model always has a file. The file's name, or null.
export async function makeNew(): Promise<string | null> {
  const file = askName('New model: file name')
  if (!file) return null
  try {
    const empty = await openModel(file) // a missing file opens as the empty model
    await saveModel(file, empty.doc, null, false, true)
    return file
  } catch (e) {
    alert(`Not made: ${(e as Error).message}`)
    return null
  }
}

const when = (seconds: number) => new Date(seconds * 1000).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

export function Start({ files }: { files: Files }) {
  const known = new Map(files.files.map((f) => [f.file, f]))
  const recent = load().recent.filter((r) => r.root === files.root && known.has(r.file)).map((r) => known.get(r.file)!)
  const folder = files.root.split(/[\\/]/).filter(Boolean).pop() ?? files.root
  const list = (items: Files['files']) => (
    <div className="files">
      {items.map((f) => (
        <a key={f.file} className="file" href={fileUrl(f.file)}>
          <span className="tile f-other"><Icon name="file" /></span>
          <span className="file-name">{f.name}</span>
          <span className="mono">{f.file}</span>
          <span className="when">{when(f.modified)}</span>
        </a>
      ))}
    </div>
  )
  return (
    <main className="start">
      <div className="start-inner">
        <header className="start-head">
          <span className="brand" aria-hidden="true">vz</span>
          <div>
            <h1>{folder}</h1>
            <div className="muted mono" title={files.root}>{files.root}</div>
          </div>
          <button className="primary" onClick={() => makeNew().then((f) => { if (f) location.href = fileUrl(f) })}><Icon name="plus" />New model</button>
        </header>
        {recent.length > 0 && <><h2>Recent</h2>{list(recent)}</>}
        <h2>Files in this folder</h2>
        {files.files.length ? list(files.files) : <div className="start-none">No model files here yet. New model makes the first one.</div>}
      </div>
    </main>
  )
}
