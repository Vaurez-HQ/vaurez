import { expect, test } from 'vitest'
import type { Doc } from './doc'
import { addPath, addPlace, addShape, addSpot, addWall, fillSpots, movePlace, moveShape, moveSpot, newPathId, newPlaceId, removeFromSpace, removeSpot, renamePlace, setLook, setPath, setPlace, setShape, setSpace, setWall, spaceOf, standing, startSpace } from './space'

const base = (): Doc => ({
  vz_model: 1,
  blocks: [{ id: 'src', type: 'Source', place: 'door' }, { id: 'walk', type: 'Move', to: 'ward' }, { id: 'q', type: 'Queue', place: 'ward', to: 'ward' }, { id: 'sink', type: 'Sink' }],
  pools: [{ id: 'staff', place: 'ward' }],
  connections: [],
  space: {
    unit: 'm', speed: 1,
    places: [{ id: 'door', kind: 'point', x: 0, y: 0 }, { id: 'ward', kind: 'area', x: 10, y: 0, w: 6, h: 4, spots: [[11, 1], [13, 1]], anchor: [10, 2] }, { id: 'line1', kind: 'line', points: [[4, 0], [8, 0]], spacing: 1 }],
    paths: [{ id: 'p1', from: 'door', to: 'ward' }, { id: 'p2', from: 'door', to: 'line1' }],
    walls: [{ points: [[0, 5], [20, 5]] }],
    shapes: [{ kind: 'rect', x: 1, y: 1, w: 2, h: 1 }, { kind: 'text', x: { js: 's.t' }, y: 3, text: 'hi' }],
  },
})
// Each edit gives a new document and leaves the old one as it was.
function edit(f: (d: Doc) => Doc): Doc {
  const before = base()
  const frozen = JSON.stringify(before)
  const after = f(before)
  expect(JSON.stringify(before)).toBe(frozen)
  expect(after).not.toBe(before)
  return after
}

test('a space starts empty, and only once', () => {
  const d = startSpace({ blocks: [] })
  expect(d.space).toEqual({ unit: 'm', speed: 1, places: [] })
  expect(startSpace(d)).toBe(d)
  expect(spaceOf({ space: 5 } as any)).toBeUndefined()
  expect(edit((x) => setSpace(x, { width: 60, height: 40, unit: undefined })).space).toMatchObject({ width: 60, height: 40 })
  expect('unit' in edit((x) => setSpace(x, { unit: undefined })).space).toBe(false)
})

test('new ids skip what is taken, across places and paths', () => {
  expect(newPlaceId(base(), 'line')).toBe('line2')
  expect(newPlaceId(base(), 'point')).toBe('point1')
  expect(newPathId(base())).toBe('p3')
})

test('add, set, and move a place; its spots, points, and anchor go with it', () => {
  expect(edit((d) => addPlace(d, { id: 'x', kind: 'point', x: 1.004, y: 2 })).space.places).toHaveLength(4)
  const set = edit((d) => setPlace(d, 'ward', { w: 8, anchor: undefined, style: { label: 'Ward' } })).space.places[1]
  expect(set).toMatchObject({ w: 8, style: { label: 'Ward' } })
  expect('anchor' in set).toBe(false)
  expect(edit((d) => movePlace(d, 'ward', 1.5, -1)).space.places[1]).toMatchObject({ x: 11.5, y: -1, spots: [[12.5, 0], [14.5, 0]], anchor: [11.5, 1] })
  expect(edit((d) => movePlace(d, 'line1', 0.333, 1)).space.places[2].points).toEqual([[4.33, 1], [8.33, 1]])
})

test('renaming a place follows it into paths, blocks, pools, and Moves', () => {
  const d = edit((x) => renamePlace(x, 'ward', 'room'))
  expect(d.space.places[1].id).toBe('room')
  expect(d.space.paths[0]).toEqual({ id: 'p1', from: 'door', to: 'room' })
  expect(d.blocks!.map((b) => [b.place, b.to])).toEqual([['door', undefined], [undefined, 'room'], ['room', 'ward'], [undefined, undefined]]) // a Queue's `to` is not a place
  expect(d.pools![0].place).toBe('room')
  expect(standing(d, 'room').map((i) => i.id)).toEqual(['q', 'staff'])
  const same = base()
  expect(renamePlace(same, 'ward', 'ward')).toBe(same)
})

test('spots: add, move, remove, and fill in rows', () => {
  expect(edit((d) => addSpot(d, 'ward', [12.126, 3])).space.places[1].spots).toEqual([[11, 1], [13, 1], [12.13, 3]])
  expect(edit((d) => moveSpot(d, 'ward', 0, [15, 3])).space.places[1].spots[0]).toEqual([15, 3])
  expect(edit((d) => removeSpot(d, 'ward', 0)).space.places[1].spots).toEqual([[13, 1]])
  expect('spots' in edit((d) => removeSpot(removeSpot(d, 'ward', 0), 'ward', 0)).space.places[1]).toBe(false)
  expect(edit((d) => fillSpots(d, 'ward', 6, 2)).space.places[1].spots).toEqual([[11, 1], [13, 1], [15, 1], [11, 3], [13, 3], [15, 3]])
  const d = base()
  expect(fillSpots(d, 'door', 6, 2)).toBe(d)
})

test('paths and walls', () => {
  expect(edit((d) => addPath(d, 'ward', 'line1', [[9, 2.006]])).space.paths[2]).toEqual({ id: 'p3', from: 'ward', to: 'line1', points: [[9, 2.01]] })
  const d = base()
  expect(addPath(d, 'ward', 'ward')).toBe(d)
  expect(edit((x) => setPath(x, 'p1', { oneway: true })).space.paths[0].oneway).toBe(true)
  expect(edit((x) => addWall(x, [[0, 0], [0, 9]])).space.walls).toHaveLength(2)
  expect(addWall(d, [[0, 0]])).toBe(d)
  expect(edit((x) => setWall(x, 0, [[1, 5], [20, 5]])).space.walls[0].points[0]).toEqual([1, 5])
})

test('shapes and looks', () => {
  expect(edit((d) => addShape(d, { kind: 'oval', x: 0, y: 0, w: 1, h: 1 })).space.shapes).toHaveLength(3)
  expect(edit((d) => setShape(d, 0, { fill: { js: 's.t > 5 ? "red" : "green"' }, w: undefined })).space.shapes[0]).toEqual({ kind: 'rect', x: 1, y: 1, h: 1, fill: { js: 's.t > 5 ? "red" : "green"' } })
  expect(edit((d) => moveShape(d, 0, 2, 0.5)).space.shapes[0]).toMatchObject({ x: 3, y: 1.5 })
  expect(edit((d) => moveShape(d, 1, 2, 1)).space.shapes[1]).toMatchObject({ x: { js: 's.t' }, y: 4 }) // an expression stays
  const look = { shapes: [{ kind: 'oval', w: 1, h: 1 }], face: true }
  const d = edit((x) => setLook(x, 'entities', 'Patient', look))
  expect(d.space.looks).toEqual({ entities: { Patient: look } })
  expect('looks' in setLook(d, 'entities', 'Patient', undefined).space).toBe(false)
})

test('removing a place takes its paths and clears every mention of it', () => {
  const d = edit((x) => removeFromSpace(x, [{ place: 'ward' }]))
  expect(d.space.places.map((p: any) => p.id)).toEqual(['door', 'line1'])
  expect(d.space.paths).toEqual([{ id: 'p2', from: 'door', to: 'line1' }])
  expect(d.blocks).toEqual([{ id: 'src', type: 'Source', place: 'door' }, { id: 'walk', type: 'Move' }, { id: 'q', type: 'Queue', to: 'ward' }, { id: 'sink', type: 'Sink' }])
  expect(d.pools).toEqual([{ id: 'staff' }])
})

test('removing paths, walls, shapes, and spots; an emptied list leaves no key', () => {
  const d = edit((x) => removeFromSpace(x, [{ path: 'p1' }, { path: 'p2' }, { wall: 0 }, { shape: 1 }, { spot: ['ward', 0] }]))
  expect('paths' in d.space || 'walls' in d.space).toBe(false)
  expect(d.space.shapes).toEqual([{ kind: 'rect', x: 1, y: 1, w: 2, h: 1 }])
  expect(d.space.places[1].spots).toEqual([[13, 1]])
  const same = base()
  expect(removeFromSpace(same, [])).toBe(same)
  expect(removeFromSpace({ blocks: [] }, [{ place: 'x' }])).toEqual({ blocks: [] })
})
