import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { listFiles, openModel } from './edit/api'
import { Editor } from './edit/Editor'
import { load, recent, save } from './edit/prefs'
import { Start } from './edit/Start'

const root = createRoot(document.getElementById('root')!)
const show = (node: React.ReactNode) => root.render(<StrictMode>{node}</StrictMode>)

// One bundle, two servers: `vz edit` answers /api/files and `vz serve` does not. In `vz edit` the
// file in play is in the URL; with none, the start screen. Moving between files is a page load,
// so back, forward, and reload need nothing more.
listFiles().then(
  (files) => {
    const file = new URLSearchParams(location.search).get('file')
    if (!file) {
      document.title = 'vz edit'
      return show(<Start files={files} />)
    }
    openModel(file).then(
      (opened) => {
        save(recent(load(), files.root, opened.file))
        show(<Editor opened={opened} root={files.root} />)
      },
      (e: Error) => show(<div className="err">{file}: {e.message} <a href="/">Open another file</a></div>),
    )
  },
  () => show(<App />),
)
