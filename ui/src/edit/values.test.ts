import { expect, test } from 'vitest'
import { asEntities, asNumbers, asPairs, asPoolList, asQuantities, asVars, codeLines, codeText, defaultText, defaultValue, fresh, fromQuantities, inputPorts } from './values'

test('pool lists: one id, a list, nothing; anything else is unknown', () => {
  expect(asPoolList('a')).toEqual(['a'])
  expect(asPoolList(['a', 'b'])).toEqual(['a', 'b'])
  expect(asPoolList(undefined)).toEqual([])
  expect(asPoolList(null)).toEqual([])
  for (const v of [3, { a: 1 }, ['a', 3], { code: 'x' }]) expect(asPoolList(v)).toBeNull()
})

test('quantities: an id is one unit; an object keeps its order; round trip', () => {
  expect(asQuantities('a')).toEqual([['a', 1]])
  expect(asQuantities({ b: 2, a: 1 })).toEqual([['b', 2], ['a', 1]])
  expect(asQuantities(undefined)).toEqual([])
  for (const v of [['a'], { a: 'x' }, { code: 'f()' }, 3, { a: NaN }]) expect(asQuantities(v)).toBeNull()
  expect(Object.entries(fromQuantities([['b', 2], ['a', 1]])!)).toEqual([['b', 2], ['a', 1]])
  expect(fromQuantities([])).toBeUndefined()
})

test('pairs and number lists', () => {
  expect(asPairs([[0, 3], [480, 5]])).toEqual([[0, 3], [480, 5]])
  expect(asPairs(undefined)).toEqual([])
  for (const v of [[[0]], [[0, 'a']], [0, 1], 'x', [[0, 1, 2]]]) expect(asPairs(v)).toBeNull()
  expect(asNumbers([0.5, 0.5])).toEqual([0.5, 0.5])
  for (const v of [[1, 'a'], 3, [Infinity]]) expect(asNumbers(v)).toBeNull()
})

test('inputPorts lists every other block\'s inputs', () => {
  const ports = { a: { inputs: [], outputs: ['out'] }, b: { inputs: ['inp'], outputs: [] }, c: { inputs: ['in0', 'in1'], outputs: [] } }
  expect(inputPorts(ports, 'b')).toEqual(['c.in0', 'c.in1'])
  expect(inputPorts(ports, 'a')).toEqual(['b.inp', 'c.in0', 'c.in1'])
})

test('code is shown as one text and written as lines', () => {
  expect(codeText('a = 1\nb = 2')).toBe('a = 1\nb = 2')
  expect(codeText(['a = 1', 'b = 2'])).toBe('a = 1\nb = 2')
  expect(codeText(undefined)).toBe('')
  expect(codeText(['a', 3])).toBeNull()
  expect(codeText(7)).toBeNull()
  expect(codeLines('a = 1\n\nb = 2\n')).toEqual(['a = 1', '', 'b = 2', ''])
  expect(codeLines('  \n')).toBeUndefined()
  expect(codeText(codeLines('x\ny')!)).toBe('x\ny')
})

test('vars and entity types: the shapes the tables edit', () => {
  expect(asVars([{ name: 'on_hand', initial: 50 }, { name: 'n' }])).toHaveLength(2)
  for (const v of [[{ initial: 1 }], [{ name: 'a', initial: 'x' }], [{ name: 'a', extra: 1 }], {}, [3]]) expect(asVars(v)).toBeNull()
  expect(asEntities([{ name: 'Patient', attrs: { acuity: 3 } }, { name: 'Order' }])).toHaveLength(2)
  for (const v of [[{ name: 'P', attrs: [] }], [{ attrs: {} }], [{ name: 'P', colour: 1 }], 'P']) expect(asEntities(v)).toBeNull()
})

test('attribute defaults: text that reads as JSON is that value, the rest is a string', () => {
  for (const v of [3, true, null, [1, 'a'], 'red', '3', 'true', '', 'two words', '[1]']) expect(defaultValue(defaultText(v))).toEqual(v)
  expect(defaultText('red')).toBe('red')
  expect(defaultText('3')).toBe('"3"')
  expect(defaultValue('3')).toBe(3)
  expect(defaultValue('red')).toBe('red')
})

test('fresh numbers a taken name', () => {
  expect(fresh('var', [])).toBe('var')
  expect(fresh('var', ['var', 'var_2'])).toBe('var_3')
})
