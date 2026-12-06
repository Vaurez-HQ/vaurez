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

const when = (seconds: number) => new Date(seconds * 1000).toLocaleString()

export function Start({ files }: { files: Files }) {
  const known = new Map(files.files.map((f) => [f.file, f]))
  const recent = load().recent.filter((r) => r.root === files.root && known.has(r.file)).map((r) => known.get(r.file)!)
  const table = (list: Files['files']) => (
    <table className="files">
      <tbody>
        {list.map((f) => (
          <tr key={f.file}>
            <td><a href={fileUrl(f.file)}>{f.name}</a></td>
            <td className="muted">{f.file}</td>
            <td className="muted">{when(f.modified)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
  return (
    <div className="start">
      <h1>{files.root}</h1>
      <button onClick={() => makeNew().then((f) => { if (f) location.href = fileUrl(f) })}>New model</button>
      {recent.length > 0 && <><h2>Recent</h2>{table(recent)}</>}
      <h2>Files in this folder</h2>
      {files.files.length ? table(files.files) : <p className="muted">No model files here yet.</p>}
    </div>
  )
}
