// The experiment page: a centre tab per experiment of the open model, over its recipe file.
import { useEffect, useState } from 'react'
import { openExperiment, type OpenedExp } from './api'
import { MODES } from './experiments'

interface Props { file: string; name: string }

export function Experiment({ file, name }: Props) {
  const [opened, setOpened] = useState<OpenedExp | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => { openExperiment(file, name).then(setOpened, (e: Error) => setError(e.message)) }, [file, name])
  if (error) return <div className="exp-page"><div className="err">{error}</div></div>
  if (!opened) return <div className="exp-page loading">Loading the experiment</div>
  return (
    <div className="exp-page" aria-label={`Experiment ${name}`}>
      <h2>{name}<span className="muted"> {opened.recipe ? MODES[opened.recipe.mode] ?? opened.recipe.mode : ''}</span></h2>
    </div>
  )
}
