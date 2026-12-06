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
// The folder is listed only for the start screen: opening a file must not wait on a walk of the folder.
const file = new URLSearchParams(location.search).get('file')
const replay = (e: Error & { status?: number }) => e.status === 404 // `vz serve` has no such route
if (file) {
  openModel(file).then(
    (opened) => {
      save(recent(load(), opened.root, opened.file))
      show(<Editor opened={opened} root={opened.root} />)
    },
    (e: Error & { status?: number }) => show(replay(e) ? <App /> : <div className="err">{file}: {e.message} <a href="/">Open another file</a></div>),
  )
} else {
  listFiles().then(
    (files) => { document.title = 'vz edit'; show(<Start files={files} />) },
    (e: Error & { status?: number }) => show(replay(e) ? <App /> : <div className="err">{e.message}</div>),
  )
}
