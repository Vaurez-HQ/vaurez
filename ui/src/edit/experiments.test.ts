import { describe, expect, it } from 'vitest'
import kanjurmarg from '../../../examples/dogfood/kanjurmarg_scenarios.vzexp.json'
import sensitivity from '../../../examples/dogfood/hospital_floor_sensitivity.vzexp.json'
import monteCarlo from '../../../examples/dogfood/hospital_floor_monte_carlo.vzexp.json'
import sampled from '../../../examples/dogfood/hospital_floor_monte_carlo_sampled.vzexp.json'
import {
  addInput, addMetric, bindingLabel, lineTicks, progress, resultViews, caseCount, choiceFor, metricName, newRecipe, parseList, rangeList, removeInput,
  removeMetric, renameInput, renameMetric, setDraws, setMode, setSampler, setSetting, setValues, type Choice, type Recipe,
} from './experiments'

const FILES: Record<string, unknown> = {
  'kanjurmarg_scenarios.vzexp.json': kanjurmarg, 'hospital_floor_sensitivity.vzexp.json': sensitivity,
  'hospital_floor_monte_carlo.vzexp.json': monteCarlo, 'hospital_floor_monte_carlo_sampled.vzexp.json': sampled,
}
const dog = (name: string) => JSON.parse(JSON.stringify(FILES[name])) as Recipe
const multiplier: Choice = { name: 'multiplier', binding: { kind: 'param', id: 'multiplier' }, value: 1.0, field: 'param' }
const night: Choice = { name: 'doctors_schedule_0_1', binding: { kind: 'pool', id: 'doctors', path: ['schedule', 0, 1] }, value: 3, field: 'schedule' }
const beds: Choice = { name: 'beds_capacity', binding: { kind: 'pool', id: 'beds', path: ['capacity'] }, value: 8, field: 'number' }

describe('a recipe built from the page', () => {
  it('builds the shipped Kanjurmarg scenarios from nothing, key for key', () => {
    let r = newRecipe('variation', 'kanjurmarg.vz.json', { until: 60, seed: 1001, replications: 30 })
    r = addInput(r, multiplier).recipe
    r = setValues(r, 'multiplier', rangeList(1, 1.2, 0.1))
    for (const [name, id] of [['fob2_crossings', 'fob2'], ['fob3_crossings', 'fob3'], ['direct_pf1', 'direct_pf1'],
      ['fob2_mean_util', 'fob2_mean_util'], ['fob3_mean_util', 'fob3_mean_util']]) r = addMetric(r, 'var', id, 'final', name).recipe
    expect(r).toEqual(dog('kanjurmarg_scenarios.vzexp.json'))
    expect(Object.keys(r)).toEqual(Object.keys(dog('kanjurmarg_scenarios.vzexp.json')))
    expect(caseCount(r, {})).toBe(3)
  })

  it('starts each mode with the keys its file takes', () => {
    expect(Object.keys(newRecipe('variation', 'm.vz.json'))).toEqual(['vz_experiment', 'model', 'mode', 'until', 'seed', 'replications', 'inputs', 'metrics', 'grid'])
    expect(Object.keys(newRecipe('sensitivity', 'm.vz.json')).at(-1)).toBe('axes')
    const mc = newRecipe('monte_carlo', 'm.vz.json')
    expect('grid' in mc || 'axes' in mc || 'sampling' in mc).toBe(false)
    expect(mc.replications).toBeGreaterThanOrEqual(2)
  })

  it('sets warmup after until, and drops it at 0', () => {
    let r = setSetting(newRecipe('variation', 'm.vz.json'), 'warmup', 100)
    expect(Object.keys(r).slice(3, 5)).toEqual(['until', 'warmup'])
    r = setSetting(r, 'warmup', 0)
    expect('warmup' in r).toBe(false)
    expect(setSetting(r, 'seed', 7).seed).toBe(7)
  })
})

describe('inputs', () => {
  const hospital = () => dog('hospital_floor_sensitivity.vzexp.json') as Recipe

  it('carries its values through a rename and goes everywhere on a remove', () => {
    let r = hospital()
    r.baseline = { night_doctors: 4 }
    r = renameInput(r, 'night_doctors', 'nd')
    expect(Object.keys(r.inputs!)).toEqual(['nd', 'beds'])
    expect(r.axes).toEqual({ nd: [2, 3, 4, 5, 6], beds: [6, 8, 10] })
    expect(r.baseline).toEqual({ nd: 4 })
    r = removeInput(r, 'nd')
    expect(Object.keys(r.inputs!)).toEqual(['beds'])
    expect(r.axes).toEqual({ beds: [6, 8, 10] })
    expect('baseline' in r).toBe(false)
  })

  it('names an input uniquely and starts it at the model value', () => {
    let r = newRecipe('variation', 'h.vz.json')
    const a = addInput(r, night)
    const b = addInput(a.recipe, night)
    expect([a.name, b.name]).toEqual(['doctors_schedule_0_1', 'doctors_schedule_0_1_2'])
    expect(b.recipe.grid).toEqual({ doctors_schedule_0_1: [3], doctors_schedule_0_1_2: [3] })
    r = addInput(newRecipe('monte_carlo', 'h.vz.json'), night).recipe
    expect('grid' in r || 'sampling' in r).toBe(false) // over seeds until it is given a sampler
  })

  it('counts the cases a grid or the axes make', () => {
    let r = addInput(addInput(newRecipe('variation', 'h.vz.json'), night).recipe, beds).recipe
    r = setValues(setValues(r, night.name, [2, 3, 4]), beds.name, [6, 8])
    expect(caseCount(r, {})).toBe(6)
    expect(caseCount(hospital(), { night_doctors: 3, beds: 8 })).toBe(7) // the baseline, and the points that move off it
    expect(caseCount(dog('hospital_floor_monte_carlo.vzexp.json'), {})).toBe(1)
    expect(caseCount(dog('hospital_floor_monte_carlo_sampled.vzexp.json'), {})).toBe(8)
  })

  it('samples an input in Monte Carlo, and drops sampling with its last input', () => {
    let r = addInput(newRecipe('monte_carlo', 'h.vz.json'), night).recipe
    r = setSampler(r, night.name, { dist: 'tri', args: [2, 3, 4] })
    expect(r.sampling).toEqual({ draws: 10, inputs: { doctors_schedule_0_1: { dist: 'tri', args: [2, 3, 4] } } })
    r = setDraws(r, 8)
    expect(r.sampling!.draws).toBe(8)
    r = setSampler(r, night.name, null)
    expect('sampling' in r).toBe(false)
  })

  it('switches mode keeping what still applies', () => {
    const v = setMode(hospital(), 'variation', {})
    expect(v.mode).toBe('variation')
    expect(v.grid).toEqual({ night_doctors: [2, 3, 4, 5, 6], beds: [6, 8, 10] })
    expect('axes' in v).toBe(false)
    const mc = setMode(v, 'monte_carlo', {})
    expect('grid' in mc || 'axes' in mc).toBe(false)
    expect(mc.inputs).toEqual(v.inputs)
    const back = setMode(mc, 'sensitivity', { night_doctors: 3, beds: 8 })
    expect(back.axes).toEqual({ night_doctors: [3], beds: [8] }) // from the model's values: the lists went with Monte Carlo
    expect(Object.keys(back).indexOf('mode')).toBe(Object.keys(hospital()).indexOf('mode'))
  })
})

describe('values', () => {
  it('turns a range into a list without float noise', () => {
    expect(rangeList(1, 1.2, 0.1)).toEqual([1, 1.1, 1.2])
    expect(rangeList(2, 6, 1)).toEqual([2, 3, 4, 5, 6])
    expect(rangeList(0, 1, 0.3)).toEqual([0, 0.3, 0.6, 0.9])
    expect(rangeList(1, 0, 1)).toEqual([])
    expect(() => rangeList(0, 1, 0)).toThrow()
    expect(() => rangeList(0, 1e6, 1)).toThrow()
  })

  it('reads a typed list of numbers or flags', () => {
    expect(parseList('2, 3 4')).toEqual([2, 3, 4])
    expect(parseList('true,false')).toEqual([true, false])
    expect(() => parseList('2, x')).toThrow(/x/)
    expect(parseList('')).toEqual([])
  })
})

describe('metrics', () => {
  it('adds, renames, and removes keeping the order', () => {
    let r = newRecipe('variation', 'h.vz.json')
    r = addMetric(r, 'block', 'discharged', 'entries').recipe
    r = addMetric(r, 'pool', 'doctors', 'utilization').recipe
    r = addMetric(r, 'population', 'people', 'adoption.Adopter.final').recipe
    expect(Object.keys(r.metrics)).toEqual(['discharged_entries', 'doctors_utilization', 'people_adoption_Adopter_final'])
    r = renameMetric(r, 'discharged_entries', 'discharged')
    expect(Object.keys(r.metrics)).toEqual(['discharged', 'doctors_utilization', 'people_adoption_Adopter_final'])
    expect(r.metrics.discharged).toEqual(['block', 'discharged', 'entries'])
    r = removeMetric(r, 'doctors_utilization')
    expect(Object.keys(r.metrics)).toEqual(['discharged', 'people_adoption_Adopter_final'])
    expect(metricName('system', '', 'throughput')).toBe('throughput')
    expect(addMetric(r, 'block', 'discharged', 'entries', 'discharged').name).toBe('discharged_2')
  })
})

describe('bindings', () => {
  it('labels a binding and finds its choice', () => {
    expect(bindingLabel(night.binding)).toBe('pool doctors schedule[0][1]')
    expect(bindingLabel(multiplier.binding)).toBe('param multiplier')
    expect(bindingLabel({ kind: 'space', path: ['speed'] })).toBe('space speed')
    expect(choiceFor([multiplier, night], { path: ['schedule', 0, 1], id: 'doctors', kind: 'pool' })).toBe(night)
    expect(choiceFor([multiplier], { kind: 'block', id: 'x', path: ['y'] })).toBeUndefined()
  })
})

describe('progress', () => {
  it('says which case and replication', () => {
    expect(progress({})).toBe('starting')
    expect(progress({ cases: 5, reps: 30, done: 2, case: 2, rep: 11 } as never)).toBe('case 3 of 5, replication 12 of 30')
    expect(progress({ cases: 5, reps: 30 })).toBe('case 1 of 5, replication 1 of 30')
  })
})

describe('result views', () => {
  const s = (mean: number | null, lo: number | null = null, hi: number | null = null) => ({ n: 2, mean, half: null, lo, hi })
  const base = { recipe_changed: false, model_changed: false, distributions: null, swings: null, summary: [] }

  it('Variation over one numeric input is a line sorted by the input; otherwise bars per case', () => {
    const r = { ...base, settings: { mode: 'variation' } as never, cases: [
      { case: 0, seed: '1', inputs: { m: 1.2 }, summary: { x: s(30, 28, 32) } },
      { case: 1, seed: '1', inputs: { m: 1 }, summary: { x: s(10, 9, 11) } },
      { case: 2, seed: '1', inputs: { m: 1.1 }, summary: { x: s(20, 19, 21) } },
    ] }
    expect(resultViews(r as never).x).toEqual({ kind: 'line', input: 'm', x: [1, 1.1, 1.2], mean: [10, 20, 30], lo: [9, 19, 28], hi: [11, 21, 32] })
    const two = { ...r, cases: [
      { case: 0, seed: '1', inputs: { a: 1, b: true }, summary: { x: s(5) } },
      { case: 1, seed: '1', inputs: { a: 2, b: true }, summary: { x: s(6) } },
      { case: 2, seed: '1', inputs: { a: 1, b: false }, summary: { x: s(7) } },
    ] }
    const v = resultViews(two as never).x
    expect(v).toEqual({ kind: 'bars', labels: ['a=1 b=true', 'a=2 b=true', 'a=1 b=false'], mean: [5, 6, 7], lo: [null, null, null], hi: [null, null, null] })
  })

  it('Monte Carlo is a histogram with its mean and 5 and 95 percent marks', () => {
    const hist = { lo: 0, hi: 10, counts: [1, 3, 1] }
    const fixed = { ...base, settings: { mode: 'monte_carlo' } as never, cases: [{ case: 0, seed: '1', inputs: {}, summary: { x: s(4.5) } }],
      distributions: { x: { of: 'replications', n: 5, p05: 1, median: 4, p95: 9, histogram: hist } } }
    expect(resultViews(fixed as never).x).toEqual({ kind: 'histogram', lo: 0, hi: 10, counts: [1, 3, 1], mean: 4.5, p05: 1, p95: 9 })
    const sampled = { ...fixed, cases: [{ case: 0, seed: '1', inputs: {}, summary: { x: s(2) } }, { case: 1, seed: '2', inputs: {}, summary: { x: s(4) } },
      { case: 2, seed: '3', inputs: {}, summary: { x: s(null) } }], distributions: { x: { ...fixed.distributions.x, of: 'case_means' } } }
    expect((resultViews(sampled as never).x as { mean: number }).mean).toBe(3) // the mean of the case means that have one
  })

  it('Sensitivity is a tornado, widest swing first', () => {
    const r = { ...base, settings: { mode: 'sensitivity' } as never, cases: [],
      swings: { x: { base: 5, axes: [{ axis: 'b', low: 1, high: 9, swing: 8, points: [] }, { axis: 'a', low: 4, high: 6, swing: 2, points: [] }, { axis: 'c', low: null, high: null, swing: null, points: [] }] } } }
    expect(resultViews(r as never).x).toEqual({ kind: 'tornado', base: 5, bars: [{ axis: 'b', low: 1, high: 9 }, { axis: 'a', low: 4, high: 6 }] })
  })
})

describe('line ticks', () => {
  it('ticks at the tested values when there are 12 or fewer, else leaves it to the chart', () => {
    expect(lineTicks([1, 1.1, 1.2])).toEqual([1, 1.1, 1.2])
    expect(lineTicks(Array.from({ length: 12 }, (_, i) => i))).toHaveLength(12)
    expect(lineTicks(Array.from({ length: 13 }, (_, i) => i))).toBeNull()
  })
})
