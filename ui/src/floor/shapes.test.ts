import { expect, test } from 'vitest'
import { byZ, drawLook, drawShape, hasJs, value, type Env, type Scope, type Shape } from './shapes'

// A canvas that writes down what was drawn: "fill red rect(0,0,20,10) @10,20".
class Fake {
  log: string[] = []
  fillStyle = ''
  strokeStyle = ''
  lineWidth = 1
  globalAlpha = 1
  font = ''
  textAlign = 'left'
  private path: string[] = []
  private at: [number, number][] = [[0, 0]]
  private alphas: number[] = []
  private get o() { return this.at[this.at.length - 1] }
  save() { this.at.push([...this.o]); this.alphas.push(this.globalAlpha) }
  restore() { this.at.pop(); this.globalAlpha = this.alphas.pop()! }
  translate(x: number, y: number) { this.o[0] += x; this.o[1] += y }
  rotate(a: number) { if (a) this.log.push(`rotate ${+a.toFixed(3)}`) }
  scale() {}
  beginPath() { this.path = [] }
  closePath() { this.path.push('close') }
  rect(...a: number[]) { this.path.push(`rect(${a})`) }
  roundRect(...a: number[]) { this.path.push(`roundRect(${a})`) }
  ellipse(...a: number[]) { this.path.push(`ellipse(${a.slice(0, 4)})`) }
  moveTo(...a: number[]) { this.path.push(`M${a}`) }
  lineTo(...a: number[]) { this.path.push(`L${a}`) }
  fill() { this.log.push(`fill ${this.fillStyle} ${this.path.join(' ')} @${this.o}`) }
  stroke() { this.log.push(`stroke ${this.strokeStyle} ${this.path.join(' ')} @${this.o}`) }
  fillText(t: string) { this.log.push(`text ${this.fillStyle} "${t}" ${this.font.split(' ')[0]} ${this.textAlign} @${this.o}`) }
  strokeText() {}
  measureText(t: string) { return { width: t.length * 5 } }
  getTransform() { return { e: this.o[0], f: this.o[1] } }
}
const env = (trusted = true): Env => ({ k: 10, trusted, font: 'sans', errors: new Map(), hits: [], marks: [], count: 0 })
const s = { t: 30 } as any
const draw = (sh: Shape, e = env(), scope: Scope = { s }) => {
  const c = new Fake()
  drawShape(c as any, sh, scope, e)
  return { log: c.log, e }
}

test('each kind draws, in the space unit times the zoom', () => {
  expect(draw({ kind: 'rect', x: 1, y: 2, w: 2, h: 1, fill: 'red' }).log).toEqual(['fill red rect(0,0,20,10) @10,20'])
  expect(draw({ kind: 'rect', w: 2, h: 1, radius: 0.2, fill: null, stroke: 'blue' }).log).toEqual(['stroke blue roundRect(0,0,20,10,2) @0,0'])
  expect(draw({ kind: 'oval', x: 1, y: 1, w: 2, h: 1, fill: 'red' }).log).toEqual(['fill red ellipse(0,0,10,5) @10,10'])
  expect(draw({ kind: 'line', points: [[0, 0], [1, 1]] }).log).toEqual(['stroke #434b58 M0,0 L10,10 @0,0'])
  expect(draw({ kind: 'polyline', points: [[0, 0], [1, 0], [1, 1]], closed: true, fill: 'tan', stroke: null }).log).toEqual(['fill tan M0,0 L10,0 L10,10 close @0,0'])
  expect(draw({ kind: 'text', x: 1, y: 1, text: 'Triage', size: 1.2, align: 'center' }).log).toEqual(['text #161a21 "Triage" 12px center @10,10'])
  expect(draw({ kind: 'image', file: 'plan.png', w: 3, h: 2 }).log[0]).toBe('stroke #9ca4b0 rect(0,0,30,20) @0,0')
  const charted: any[] = []
  const e = { ...env(), chart: (_c: any, of: any, w: number, h: number) => charted.push([of, w, h]) }
  draw({ kind: 'chart', of: { pool: 'doctors' }, w: 4, h: 2 }, e)
  expect(charted).toEqual([[{ pool: 'doctors' }, 40, 20]])
  const g = draw({ kind: 'group', x: 5, y: 5, shapes: [{ kind: 'rect', x: 1, w: 1, h: 1, z: 2, fill: 'a' }, { kind: 'oval', w: 1, h: 1, fill: 'b' }] })
  expect(g.log).toEqual(['fill b ellipse(0,0,5,5) @50,50', 'fill a rect(0,0,10,10) @60,50']) // z order inside the group
  expect(g.e.count).toBe(3)
})

test('a property as JavaScript sees s, e, u, and i', () => {
  expect(draw({ kind: 'rect', fill: { js: 's.t > 10 ? "red" : "green"' } }).log[0]).toContain('fill red')
  expect(draw({ kind: 'rect', fill: { js: 'e.acuity < 3 ? "crimson" : "teal"' } }, env(), { s, e: { acuity: 2 } as any }).log[0]).toContain('fill crimson')
  expect(draw({ kind: 'rect', opacity: { js: 'u.failed ? 0.3 : 1' }, fill: 'x' }, env(), { s, u: { failed: true } as any }).log).toHaveLength(1)
  const beds = draw({ kind: 'rect', repeat: 3, x: { js: '2 * i' }, w: 1, h: 1, fill: 'x', visible: { js: 'i < 2' } })
  expect(beds.log).toEqual(['fill x rect(0,0,10,10) @0,0', 'fill x rect(0,0,10,10) @20,0'])
  expect(draw({ kind: 'text', text: { js: '"t = " + s.t' } }).log[0]).toContain('"t = 30"')
  expect(draw({ kind: 'rect', repeat: { js: '2' }, fill: 'x' }).log).toHaveLength(2)
  expect(draw({ kind: 'rect', repeat: 0, fill: 'x' }).log).toEqual([])
})

test('an expression that throws or gives the wrong kind marks its shape and the default is drawn', () => {
  const thrown = draw({ kind: 'rect', id: 'bed', x: 1, fill: { js: 's.block("nope").contents' } }, env(), { s: { block() { throw new Error('no block "nope"') } } as any })
  expect(thrown.log).toEqual(['fill #cbd0d9 rect(0,0,10,10) @10,0'])
  expect(thrown.e.marks).toEqual([{ x: 10, y: 0, message: 'bed: fill: no block "nope"' }])
  const wrong = draw({ kind: 'rect', w: { js: '"wide"' }, fill: 'x' })
  expect(wrong.log).toEqual(['fill x rect(0,0,10,10) @0,0'])
  expect(wrong.e.marks[0].message).toBe('rect: w: gave "wide", not a number')
  expect(draw({ kind: 'rect', fill: { js: '1 +' } }).e.marks[0].message).toMatch(/^rect: fill: /)
  // the next shape is untouched
  const e = env()
  const c = new Fake()
  drawShape(c as any, { kind: 'rect', fill: { js: 'boom()' } }, { s }, e)
  drawShape(c as any, { kind: 'oval', fill: 'ok' }, { s }, e)
  expect(c.log[1]).toContain('fill ok')
  expect(e.marks).toHaveLength(1)
})

test('nothing is evaluated before the trust answer', () => {
  let ran = 0
  const spy = { get t() { ran++; return 1 } } as any
  const got = draw({ kind: 'rect', fill: { js: 's.t ? "red" : "green"' }, repeat: { js: 's.t + 5' }, x: 2 }, env(false), { s: spy })
  expect(got.log).toEqual(['fill #cbd0d9 rect(0,0,10,10) @20,0'])
  expect(ran).toBe(0)
  expect(got.e.marks).toEqual([])
  expect(value({ fill: 'red' }, 'fill', 'colour', null, { s }, env(false))).toBe('red')
})

test('a click region carries the nearest on_click: its own, its group\'s, or its look\'s', () => {
  const e = env()
  const c = new Fake()
  drawShape(c as any, { kind: 'group', on_click: 'view.pause()', shapes: [{ kind: 'rect' }, { kind: 'oval', on_click: 'view.play()' }] }, { s }, e)
  expect(e.hits.map((h) => h.code)).toEqual(['view.pause()', 'view.play()'])
  drawLook(c as any, { shapes: [{ kind: 'oval', fill: 'navy' }], face: true, on_click: 'view.open(e)' }, 100, 50, 1.5, { s, e: { id: 7 } as any }, e)
  expect(e.hits[2]).toMatchObject({ code: 'view.open(e)', scope: { e: { id: 7 } } })
  expect(c.log.slice(-2)).toEqual(['rotate 1.5', 'fill navy ellipse(0,0,5,5) @100,50'])
  const plain = env()
  drawShape(new Fake() as any, { kind: 'rect' }, { s }, plain)
  expect(plain.hits).toEqual([])
})

test('z orders shapes, ties as written; hasJs finds expressions and clicks', () => {
  const shapes = [{ id: 'a' }, { id: 'b', z: -1 }, { id: 'c', z: { js: 's.t' } }, { id: 'd' }]
  expect(byZ(shapes, { s }, env()).map(([sh, z]) => [sh.id, z])).toEqual([['b', -1], ['a', 0], ['d', 0], ['c', 30]])
  expect(hasJs([{ kind: 'rect', fill: 'red' }, { kind: 'group', shapes: [{ kind: 'text', text: 'x' }] }])).toBe(false)
  expect(hasJs({ entities: { Patient: { shapes: [{ kind: 'oval', fill: { js: 'e.c' } }] } } })).toBe(true)
  expect(hasJs([{ kind: 'rect', on_click: 'view.pause()' }])).toBe(true)
})

test('a look drawn with a state fill keeps its shapes and takes the fill where a shape fills', () => {
  const c = new Fake()
  drawLook(c as any, { shapes: [{ kind: 'oval', fill: 'navy' }, { kind: 'line', points: [[0, 0], [1, 0]] }] }, 0, 0, 0, { s }, { ...env(), fill: '#f28b82' })
  expect(c.log.filter((l: string) => l.startsWith('fill'))).toEqual(['fill #f28b82 ellipse(0,0,5,5) @0,0'])
})
