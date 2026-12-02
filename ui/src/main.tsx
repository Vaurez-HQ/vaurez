import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { openModel } from './edit/api'
import { Editor } from './edit/Editor'

const root = createRoot(document.getElementById('root')!)
// ponytail: one bundle, two servers. `vz edit` answers /api/model and `vz serve` does not, so the
// page asks. One app with an Edit and Replay switch replaces this in 3c.
openModel().then(
  (opened) => root.render(<StrictMode><Editor opened={opened} /></StrictMode>),
  (e: Error & { status?: number }) => root.render(<StrictMode>{e.status === 422 ? <div className="err">{e.message}</div> : <App />}</StrictMode>),
)
