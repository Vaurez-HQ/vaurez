import { expect, test } from 'vitest'
import fx from '../__fixtures__/space.json'
import { anchor, length, pointAt, routePoints, slotPoint, type PlaceDoc, type Pt, type SpaceDoc } from './geometry'

const space = fx.space as unknown as SpaceDoc
const near = (a: Pt, b: number[]) => { expect(a[0]).toBeCloseTo(b[0], 9); expect(a[1]).toBeCloseTo(b[1], 9) }

test('anchors match Python', () => {
  for (const p of space.places) near(anchor(p), (fx.anchors as Record<string, number[]>)[p.id])
  expect(space.places.length).toBe(Object.keys(fx.anchors).length)
})

test('points along real walks match Python', () => {
  for (const w of fx.walks) {
    const pts = routePoints(space, w.from as any, w.paths, w.to)
    expect(length(pts)).toBeCloseTo(w.length, 9)
    ;[0, 0.25, 0.5, 0.9, 1].forEach((f, i) => near(pointAt(pts, w.length * f), w.at[i]))
  }
  expect(fx.walks.some((w) => typeof w.from !== 'string')).toBe(true)
})

test('a straight walk goes from the point to the anchor', () => {
  expect(routePoints(space, { x: 1, y: 2 }, [], 'door')).toEqual([[1, 2], [2, 20]])
})

test('slots: spots first, then a grid inside the area; a point spirals from its anchor', () => {
  const room: PlaceDoc = { id: 'r', kind: 'area', x: 10, y: 10, w: 4, h: 3, spots: [[11, 11]] }
  expect(slotPoint(room, 0, 1)).toEqual([11, 11])
  const grid = [1, 2, 3, 4, 5, 6, 7].map((i) => slotPoint(room, i, 1))
  expect(grid.slice(0, 4)).toEqual([[12, 11], [13, 11], [11, 12], [12, 12]]) // the cell under the spot is skipped
  for (const [x, y] of grid) expect(x > 10 && x < 14 && y > 10 && y < 13).toBe(true)
  const dot: PlaceDoc = { id: 'd', kind: 'point', x: 5, y: 5 }
  expect(slotPoint(dot, 0, 1)).toEqual([5, 5])
  const a = slotPoint(dot, 1, 1), b = slotPoint(dot, 2, 1)
  expect(Math.hypot(a[0] - b[0], a[1] - b[1])).toBeGreaterThan(0.7)
})
