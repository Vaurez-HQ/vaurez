import { expect, test } from 'vitest'
import type { Doc } from './doc'
import {
  addChart, addState, addTransition, chartKey, charts, moveStates, parseChartKey, removeChart, removeStates, removeTransitions,
  renameChart, renameState, setChart, setState, setTransition, setTransitionTrigger, stateKey, transitionKey, transitions,
} from './statecharts'

const base = (): Doc => ({ vz_model: 1, agents: [{ name: 'Person', params: [{ name: 'p', default: 1 }] }] })

test('a new chart has an entry point, one state, and a fresh name; on Main or an agent type', () => {
  let r = addChart(base(), 'Person', 100, 50)
  expect(r.name).toBe('statechart')
  expect(charts(r.doc, 'Person')).toEqual([{ name: 'statechart', initial: 'state', x: 100, y: 50, states: [{ name: 'state', x: 100, y: 90, w: 140, h: 50 }], transitions: [] }])
  r = addChart(r.doc, 'Person', 0, 0)
  expect(r.name).toBe('statechart_2')
  const m = addChart({ vz_model: 1, params: [{ name: 'statechart', default: 0 }] }, null, 0, 0)
  expect(m.name).toBe('statechart_2') // Main's names are shared with its elements
  expect(charts(m.doc, null)).toHaveLength(1)
})

function bass(): Doc {
  let d = addChart(base(), 'Person', 0, 0).doc
  d = renameState(d, 'Person', 'statechart', 'state', 'Potential')
  d = renameChart(d, 'Person', 'statechart', 'adoption')
  d = addState(d, 'Person', 'adoption', 'state', 0, 200).doc
  d = renameState(d, 'Person', 'adoption', 'state', 'Adopter')
  return d
}

test('states: added with fresh names, renamed with every reference, kinds with their sizes', () => {
  let d = bass()
  const ch = charts(d, 'Person')[0]
  expect(ch.initial).toBe('Potential')
  expect(ch.states.map((s: any) => s.name)).toEqual(['Potential', 'Adopter'])
  d = addTransition(d, 'Person', 'adoption', 'Potential', 'Adopter').doc
  d = renameState(d, 'Person', 'adoption', 'Adopter', 'User')
  expect(transitions(charts(d, 'Person')[0])[0]).toMatchObject({ from: 'Potential', to: 'User' })
  const b = addState(d, 'Person', 'adoption', 'branch', 400, 0)
  const f = addState(b.doc, 'Person', 'adoption', 'final', 400, 200)
  expect([b.name, f.name]).toEqual(['branch', 'final'])
  expect(charts(f.doc, 'Person')[0].states.slice(2)).toEqual([{ name: 'branch', kind: 'branch', x: 400, y: 0 }, { name: 'final', kind: 'final', x: 400, y: 200 }])
})

test('a state dropped inside another becomes its child, the first child its initial; out again, it leaves', () => {
  let d = bass()
  d = setState(d, 'Person', 'adoption', 'Adopter', 'w', 400)
  d = setState(d, 'Person', 'adoption', 'Adopter', 'h', 300)
  const r = addState(d, 'Person', 'adoption', 'state', 40, 260) // inside Adopter (0, 200, 400 by 300)
  d = r.doc
  let ch = charts(d, 'Person')[0]
  expect(ch.states.find((s: any) => s.name === r.name)).toMatchObject({ parent: 'Adopter' })
  expect(ch.states.find((s: any) => s.name === 'Adopter').initial).toBe(r.name)
  // moving the composite moves its child with it
  d = moveStates(d, 'Person', { [stateKey('Person', 'adoption', 'Adopter')]: { x: 100, y: 200 } })
  ch = charts(d, 'Person')[0]
  expect(ch.states.find((s: any) => s.name === r.name)).toMatchObject({ x: 140, y: 260, parent: 'Adopter' })
  // dragged out, it has no parent, and Adopter no initial
  d = moveStates(d, 'Person', { [stateKey('Person', 'adoption', r.name)]: { x: 900, y: 900 } })
  ch = charts(d, 'Person')[0]
  expect(ch.states.find((s: any) => s.name === r.name).parent).toBeUndefined()
  expect(ch.states.find((s: any) => s.name === 'Adopter').initial).toBeUndefined()
  // the chart's entry point moves the chart's x and y
  d = moveStates(d, 'Person', { [chartKey('Person', 'adoption')]: { x: -10, y: -20 } })
  expect(charts(d, 'Person')[0]).toMatchObject({ x: -10, y: -20 })
})

test('transitions: named, a trigger with its value, internal on one state, from a branch default first then conditions before it', () => {
  let d = bass()
  let r = addTransition(d, 'Person', 'adoption', 'Potential', 'Adopter')
  expect(r.name).toBe('transition')
  d = r.doc
  expect(transitions(charts(d, 'Person')[0])[0]).toEqual({ name: 'transition', from: 'Potential', to: 'Adopter', trigger: 'timeout', timeout: 1 })
  d = setTransitionTrigger(d, 'Person', 'adoption', 0, 'rate')
  d = setTransition(d, 'Person', 'adoption', 0, 'guard', { code: 'True' })
  expect(transitions(charts(d, 'Person')[0])[0]).toEqual({ name: 'transition', from: 'Potential', to: 'Adopter', trigger: 'rate', rate: 1, guard: { code: 'True' } })
  d = setTransitionTrigger(d, 'Person', 'adoption', 0, 'message')
  expect(transitions(charts(d, 'Person')[0])[0]).toMatchObject({ trigger: 'message', message: 'go' })
  expect('rate' in transitions(charts(d, 'Person')[0])[0]).toBe(false)
  d = setTransitionTrigger(d, 'Person', 'adoption', 0, 'arrival')
  expect(transitions(charts(d, 'Person')[0])[0]).toEqual({ name: 'transition', from: 'Potential', to: 'Adopter', trigger: 'arrival', guard: { code: 'True' } })
  r = addTransition(d, 'Person', 'adoption', 'Adopter', 'Adopter')
  expect(transitions(charts(r.doc, 'Person')[0])[1]).toMatchObject({ name: 'transition_2', internal: true, trigger: 'rate', rate: 1 })
  // out of a branch: the first is the default; later ones are conditions, put before the default
  d = addState(r.doc, 'Person', 'adoption', 'branch', 500, 0).doc
  d = addTransition(d, 'Person', 'adoption', 'branch', 'Potential').doc
  d = addTransition(d, 'Person', 'adoption', 'branch', 'Adopter').doc
  const out = transitions(charts(d, 'Person')[0]).filter((t: any) => t.from === 'branch')
  expect(out).toEqual([{ name: 'transition_4', from: 'branch', to: 'Adopter', condition: { code: 'False' } }, { name: 'transition_3', from: 'branch', to: 'Potential', default: true }])
})

test('removing a state takes its children and the transitions that touch them; the initial moves on', () => {
  let d = bass()
  d = addTransition(d, 'Person', 'adoption', 'Potential', 'Adopter').doc
  d = removeStates(d, 'Person', 'adoption', ['Potential'])
  const ch = charts(d, 'Person')[0]
  expect(ch.states.map((s: any) => s.name)).toEqual(['Adopter'])
  expect(ch.transitions).toEqual([])
  expect(ch.initial).toBe('Adopter')
  d = addTransition(bass(), 'Person', 'adoption', 'Potential', 'Adopter').doc
  expect(transitions(charts(removeTransitions(d, 'Person', 'adoption', [0]), 'Person')[0])).toEqual([])
  expect(charts(removeChart(d, 'Person', 'adoption'), 'Person')).toEqual([])
  expect(setChart(d, 'Person', 'adoption', 'initial', 'Adopter').agents[0].statecharts[0].initial).toBe('Adopter')
})

test('keys are the file\'s problem paths, and parse back from a problem with a field', () => {
  expect(chartKey(null, 'phase')).toBe('statecharts.phase')
  expect(stateKey('P', 'c', 'A')).toBe('agents.P.statecharts.c.states.A')
  expect(transitionKey('P', 'c', { name: 'ad' }, 0)).toBe('agents.P.statecharts.c.transitions.ad')
  expect(transitionKey('P', 'c', {}, 3)).toBe('agents.P.statecharts.c.transitions[3]')
  expect(parseChartKey('agents.P.statecharts.c.states.A.on_enter')).toEqual({ owner: 'P', chart: 'c', state: 'A' })
  expect(parseChartKey('statecharts.phase.transitions[2].condition')).toEqual({ owner: null, chart: 'phase', transition: { index: 2 } })
  expect(parseChartKey('agents.P.statecharts.c.transitions.ad.trigger')).toEqual({ owner: 'P', chart: 'c', transition: { name: 'ad' } })
  expect(parseChartKey('agents.P.statecharts.c.initial')).toEqual({ owner: 'P', chart: 'c' })
  expect(parseChartKey('agents.P.params.x')).toBeNull()
})
