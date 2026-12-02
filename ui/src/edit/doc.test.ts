import { expect, test } from 'vitest'
import { addBlock, addPool, broken, codeMentions, commit, connect, copyOf, hasCode, paste, disconnect, move, newId, redo, remove, rename, setField, setTop, start, target, undo, type Doc } from './doc'

const base = (): Doc => ({
  vz_model: 1,
  pools: [{ id: 'staff', capacity: 2 }, { id: 'bays' }],
  blocks: [
    { id: 'arrivals', type: 'Source', interarrival: 1 },
    { id: 'desk', type: 'Service', resources: { staff: 1, bays: 2 }, alternatives: [{ staff: 1 }, 'staff', ['x']], release: ['staff'], on_full: { port: 'spill.inp' } },
    { id: 'gate', type: 'Wait', signal_on: ['staff', 'bays'], resources: 'staff', where: { code: 'lambda u: u.pool is staff' } },
    { id: 'spill', type: 'Sink' },
  ],
  connections: [
    { from: 'arrivals', out: 'out', to: 'desk', in: 'inp' },
    { from: 'desk', out: 'out', to: 'gate', in: 'inp' },
    { from: 'gate', out: 'out', to: 'spill', in: 'inp' },
  ],
})
const frozen = () => {
  const freeze = (v: any): any => { if (v && typeof v === 'object') { Object.values(v).forEach(freeze); Object.freeze(v) } return v }
  return freeze(base()) as Doc // an edit that mutates its input throws
}

test('newId is the type in snake case, numbered when taken', () => {
  expect(newId(base(), 'SelectOutput')).toBe('select_output')
  expect(newId({ blocks: [{ id: 'queue' }], pools: [{ id: 'queue_2' }] }, 'Queue')).toBe('queue_3')
})

test('addBlock and addPool append with a fresh id and a rounded position', () => {
  const d = addBlock(frozen(), 'Sink', 10.4, 19.6, { lost: true })
  expect(d.blocks!.at(-1)).toEqual({ id: 'sink', type: 'Sink', x: 10, y: 20, lost: true })
  expect(addPool(d, 1, 2).pools!.at(-1)).toEqual({ id: 'pool', capacity: 1, x: 1, y: 2 })
  expect(addBlock({ vz_model: 1 }, 'Queue', 0, 0)).toEqual({ vz_model: 1, blocks: [{ id: 'queue', type: 'Queue', x: 0, y: 0 }] })
})

test('remove takes a block with its connections and leaves a pool\'s references', () => {
  const d = remove(frozen(), ['desk', 'staff'])
  expect(d.blocks!.map((b) => b.id)).toEqual(['arrivals', 'gate', 'spill'])
  expect(d.connections).toEqual([{ from: 'gate', out: 'out', to: 'spill', in: 'inp' }])
  expect(d.pools).toEqual([{ id: 'bays' }])
  expect(d.blocks![1].signal_on).toEqual(['staff', 'bays'])
  expect('pools' in remove({ blocks: [{ id: 'a' }] }, ['a'])).toBe(false)
})

test('rename a block follows connections and reroute ports', () => {
  const d = rename(frozen(), 'spill', 'lost')
  expect(d.blocks![3].id).toBe('lost')
  expect(d.connections![2]).toEqual({ from: 'gate', out: 'out', to: 'lost', in: 'inp' })
  expect(d.blocks![1].on_full).toEqual({ port: 'lost.inp' })
  expect(rename(frozen(), 'desk', 'counter').connections!.slice(0, 2)).toEqual([
    { from: 'arrivals', out: 'out', to: 'counter', in: 'inp' },
    { from: 'counter', out: 'out', to: 'gate', in: 'inp' },
  ])
})

test('rename a pool follows every field that holds pool ids, in order, and leaves code', () => {
  const d = rename(frozen(), 'staff', 'crew')
  expect(d.pools![0]).toEqual({ id: 'crew', capacity: 2 })
  expect(Object.entries(d.blocks![1].resources)).toEqual([['crew', 1], ['bays', 2]])
  expect(d.blocks![1].alternatives).toEqual([{ crew: 1 }, 'crew', ['x']])
  expect(d.blocks![1].release).toEqual(['crew'])
  expect(d.blocks![2].signal_on).toEqual(['crew', 'bays'])
  expect(d.blocks![2].resources).toBe('crew')
  expect(d.blocks![2].where).toEqual({ code: 'lambda u: u.pool is staff' })
  expect(d.connections).toEqual(base().connections)
  const same = frozen()
  expect(rename(same, 'staff', 'staff')).toBe(same)
})

test('codeMentions finds an id as a whole word in any code', () => {
  expect(codeMentions(base(), 'staff')).toBe(true)
  expect(codeMentions(base(), 'staf')).toBe(false)
  expect(codeMentions({ ...base(), code: 'q = model.blocks["gate"]' }, 'gate')).toBe(true)
  expect(codeMentions(base(), 'gate')).toBe(false)
})

test('connect replaces what the output was connected to', () => {
  const d = connect(frozen(), 'desk', 'out', 'spill', 'inp')
  expect(d.connections).toEqual([
    { from: 'arrivals', out: 'out', to: 'desk', in: 'inp' },
    { from: 'gate', out: 'out', to: 'spill', in: 'inp' },
    { from: 'desk', out: 'out', to: 'spill', in: 'inp' },
  ])
  expect(connect({}, 'a', 'out', 'b', 'inp').connections).toEqual([{ from: 'a', out: 'out', to: 'b', in: 'inp' }])
  expect(disconnect(frozen(), [0, 2]).connections).toEqual([{ from: 'desk', out: 'out', to: 'gate', in: 'inp' }])
})

test('setField sets and clears on blocks and pools; setTop on the model', () => {
  expect(setField(frozen(), 'staff', 'capacity', 5).pools![0]).toEqual({ id: 'staff', capacity: 5 })
  const d = setField(frozen(), 'arrivals', 'interarrival', undefined)
  expect(d.blocks![0]).toEqual({ id: 'arrivals', type: 'Source' })
  expect(setField(frozen(), 'arrivals', 'limit', null).blocks![0].limit).toBeNull()
  expect(setTop(frozen(), 'seed', 7).seed).toBe(7)
  expect('pools' in setTop(frozen(), 'pools', undefined)).toBe(false)
})

test('move sets rounded positions on the named nodes only', () => {
  const d = move(frozen(), { desk: { x: 1.5, y: -2.2 }, staff: { x: 3, y: 4 } })
  expect(d.blocks![1]).toMatchObject({ id: 'desk', x: 2, y: -2 })
  expect(d.pools![0]).toEqual({ id: 'staff', capacity: 2, x: 3, y: 4 })
  expect('x' in d.blocks![0]).toBe(false)
})

test('target reads where a problem points', () => {
  const d = base()
  expect(target(d, 'desk.resources')).toEqual({ node: 'desk', field: 'resources' })
  expect(target(d, 'desk')).toEqual({ node: 'desk', field: undefined })
  expect(target(d, 'connections[2].out')).toEqual({ edge: 2 })
  expect(target(d, 'blocks[3].id')).toEqual({ node: 'spill' })
  expect(target(d, 'pools[9].id')).toEqual({ node: undefined })
  expect(target(d, 'run.until')).toEqual({})
  expect(target(d, 'code: line 3')).toEqual({})
})

test('broken names what the canvas cannot show', () => {
  expect(broken(base())).toBeNull()
  expect(broken({ vz_model: 1 })).toBeNull()
  expect(broken([])).toMatch(/JSON object/)
  expect(broken({ blocks: {} })).toMatch(/blocks is not a list/)
  expect(broken({ blocks: [{ type: 'Queue' }] })).toMatch(/blocks\[0\] has no id/)
  expect(broken({ blocks: [{ id: 'a' }], pools: [{ id: 'a' }] })).toMatch(/used twice/)
  expect(broken({ connections: [3] })).toMatch(/connections/)
})

test('history: commit, undo, redo; a new edit drops the redo', () => {
  const [a, b, c] = [{ n: 1 }, { n: 2 }, { n: 3 }]
  let h = commit(commit(start(a), b), c)
  expect(commit(h, c)).toBe(h)
  h = undo(h)
  expect([h.doc, h.past, h.future]).toEqual([b, [a], [c]])
  expect(redo(h).doc).toBe(c)
  h = commit(h, { n: 4 })
  expect(h.future).toEqual([])
  expect(undo(undo(undo(h))).doc).toBe(a)
  expect(redo(start(a)).doc).toBe(a)
})

test('copy and paste: fresh ids, the connections between the copies, the same pools', () => {
  const clip = copyOf(frozen(), ['desk', 'gate', 'staff'])
  expect(clip.connections).toEqual([{ from: 'desk', out: 'out', to: 'gate', in: 'inp' }])
  const { doc: d, ids } = paste(frozen(), clip, 30, 30)
  expect(ids).toEqual(['pool', 'service', 'wait'])
  expect(d.pools!.at(-1)).toEqual({ id: 'pool', capacity: 2, x: 30, y: 30 })
  expect(d.blocks!.at(-2)).toMatchObject({ id: 'service', type: 'Service', resources: { staff: 1, bays: 2 }, x: 30, y: 30 })
  expect(d.connections!.at(-1)).toEqual({ from: 'service', out: 'out', to: 'wait', in: 'inp' })
  expect(d.connections).toHaveLength(4)
  expect(d.blocks).toHaveLength(6)
  const twice = paste(d, clip, 60, 60)
  expect(twice.ids).toEqual(['pool_2', 'service_2', 'wait_2'])
  expect(paste(frozen(), copyOf(frozen(), []), 0, 0).ids).toEqual([])
})

test('hasCode: the code block or any field written as code', () => {
  expect(hasCode(base())).toBe(true) // gate.where is code
  expect(hasCode({ blocks: [{ id: 'a', type: 'Queue', timeout: 5 }], pools: [{ id: 'p' }] })).toBe(false)
  expect(hasCode({ code: ['x = 1'] })).toBe(true)
  expect(hasCode({ pools: [{ id: 'p', period: { code: 'DAY' } }] })).toBe(true)
})
