import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { listFiles, openModel, type Files } from './edit/api'
import { Editor } from './edit/Editor'

const root = createRoot(document.getElementById('root')!)
const show = (node: React.ReactNode) => root.render(<StrictMode>{node}</StrictMode>)

// ponytail: a bare list of the folder's files until the start screen lands (editor basics, task 2)
function FileList({ files }: { files: Files }) {
  return (
    <div>
      <b>{files.root}</b>
      <ul>{files.files.map((f) => <li key={f.file}><a href={`?file=${encodeURIComponent(f.file)}`}>{f.file}</a></li>)}</ul>
    </div>
  )
}

// One bundle, two servers: `vz edit` answers /api/files and `vz serve` does not. In `vz edit` the
// file in play is in the URL; with none, the folder's files.
listFiles().then(
  (files) => {
    const file = new URLSearchParams(location.search).get('file')
    if (!file) return show(<FileList files={files} />)
    openModel(file).then((opened) => show(<Editor opened={opened} />), (e: Error) => show(<div className="err">{e.message}</div>))
  },
  () => show(<App />),
)
