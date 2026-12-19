import { expect, test } from 'vitest'
import { addPlot, addSeries, CHART_KINDS, nextSpot, movePlots, moveSeries, plotKey, parsePlotKey, plots, removePlots, removeSeries, renamePlot, resizePlot, setPlot, setSeries, sources } from './analysis'

const doc = {
  vz_model: 1,
  vars: [{ name: 'n', initial: 0 }, { name: 'memo', initial: null, traced: false }],
  pools: [{ id: 'staff', capacity: 2 }],
  blocks: [{ id: 'q', type: 'Queue' }],
  data: [{ name: 'pts', kind: 'dataset' }, { name: 'h', kind: 'histogram' }, { name: 'o', kind: 'output', value: 1 }],
  agents: [{ name: 'P', data: [{ name: 's', kind: 'statistics' }], statecharts: [{ name: 'mood', initial: 'A', states: [{ name: 'A' }, { name: 'Up' }, { name: 'B', parent: 'Up' }, { name: 'C', kind: 'branch' }] }] },
    { name: 'Unused', data: [{ name: 'z', kind: 'statistics' }] }],
  populations: [{ name: 'ps', agent: 'P' }],
}

test('sources: what the model has that each kind can draw, as the model file checks it', () => {
  const all = (k: string) => sources(doc, k).map((s) => s.source.join(' '))
  expect(all('time_plot')).toEqual(['var n', 'population ps size', 'population ps mood.A', 'population ps mood.B',
    'pool staff in_use', 'pool staff utilization', 'block q contents', 'data pts'])
  expect(all('plot')).toEqual(['data pts'])
  expect(all('histogram')).toEqual(['data h', 'data s'])
  expect(all('pie')).toEqual([...all('time_plot'), 'data h', 'data o', 'data s'])
  expect(sources(doc, 'bar').find((s) => s.source[0] === 'data' && s.source[1] === 'h')!.label).toBe('h (Histogram Data)')
})

test('a new chart is named by its kind, starts with the first source it can draw, and stands where it is put', () => {
  expect(CHART_KINDS['Time Plot']).toBe('time_plot')
  const a = addPlot(doc, 'histogram', 10.4, 20.6)
  expect(a.name).toBe('histogram')
  expect(plots(a.doc)).toEqual([{ name: 'histogram', kind: 'histogram', x: 10, y: 21, w: 480, h: 260, series: [{ source: ['data', 'h'] }] }])
  expect(addPlot(a.doc, 'histogram', 0, 0).name).toBe('histogram_2')
  expect(addPlot({ vz_model: 1 }, 'plot', 0, 0).doc.charts[0].series).toEqual([]) // nothing to draw yet: a problem says so
  expect(doc).not.toHaveProperty('charts') // pure
})

test('set, rename, move, resize, remove; and a series added, set, moved, removed', () => {
  let d = addPlot(doc, 'time_plot', 0, 0).doc
  d = setPlot(d, 'time_plot', 'title', 'Count')
  d = setPlot(d, 'time_plot', 'window', 5)
  d = setPlot(d, 'time_plot', 'window', undefined)
  d = renamePlot(d, 'time_plot', 'counts')
  d = movePlots(d, { [plotKey('counts')]: { x: 5.2, y: 6.7 } })
  d = resizePlot(d, 'counts', { x: 1, y: 2, w: 300.4, h: 199.6 })
  d = addSeries(d, 'counts', ['data', 'pts'])
  d = setSeries(d, 'counts', 1, 'title', 'points')
  d = setSeries(d, 'counts', 1, 'color', '#ff0000')
  d = moveSeries(d, 'counts', 1, -1)
  expect(plots(d)[0]).toEqual({ name: 'counts', kind: 'time_plot', x: 1, y: 2, w: 300, h: 200, title: 'Count',
    series: [{ source: ['data', 'pts'], title: 'points', color: '#ff0000' }, { source: ['var', 'n'] }] })
  d = moveSeries(d, 'counts', 0, -1) // the first cannot go up: nothing changes
  d = setSeries(d, 'counts', 0, 'title', undefined)
  d = removeSeries(d, 'counts', 1)
  expect(plots(d)[0].series).toEqual([{ source: ['data', 'pts'], color: '#ff0000' }])
  expect(plots(removePlots(d, ['counts']))).toEqual([])
  expect(parsePlotKey('charts.counts.series[0].source')).toEqual({ name: 'counts', series: 0 })
  expect(parsePlotKey('charts.counts')).toEqual({ name: 'counts' })
  expect(parsePlotKey('data.counts')).toBeNull()
})

import { chartOrigin } from './onecanvas'

test('charts stand below everything else on Main\'s canvas, from the left of it', () => {
  expect(chartOrigin({ vz_model: 1 })).toEqual({ x: 0, y: 0 })
  const d = { vz_model: 1, blocks: [{ id: 'a', type: 'Sink', x: 40, y: 100 }], params: [{ name: 'k', default: 1, x: -20, y: 300 }] }
  expect(chartOrigin(d)).toEqual({ x: -20, y: 440 })
  expect(chartOrigin({ ...d, charts: [{ name: 'c', kind: 'bar', series: [], x: 0, y: 9999 }] })).toEqual({ x: -20, y: 440 }) // charts do not move it
})

test('a chart clicked in takes the next free Dashboard spot, two to a row', () => {
  expect(nextSpot({ vz_model: 1 })).toEqual({ x: 0, y: 0 })
  const d = addPlot(addPlot({ vz_model: 1 }, 'bar', 0, 0).doc, 'pie', 500, 0).doc
  expect(nextSpot(d)).toEqual({ x: 0, y: 280 })
})
