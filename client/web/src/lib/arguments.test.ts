import { describe, expect, it } from 'vitest'
import { canChange, changedArgs, counts, entered, type Entered, fieldsOf, hasObject } from './arguments'
import { comparisons, expected, proposal } from './checks'
import { textOfKey } from './qt-keys'
import type { Json, RecEvent } from './types'

const step = (action: string, args: Record<string, Json> = {}): RecEvent => ({
  seq: 1, t_ms: 0, action, object: 'a', query: '{}', known: false, args, raw: false, line: '',
})
/** The step after these fields were given something else. */
function change(event: RecEvent, typed: Record<string, Entered>) {
  const fields = fieldsOf(event)
  const values = Object.fromEntries(fields.map((f) => [f.name, entered(f, event.args[f.name])]))
  for (const name of Object.keys(typed)) expect(values, name).toHaveProperty(name)
  return changedArgs(event, fields, { ...values, ...typed })
}
const kinds = (event: RecEvent) => Object.fromEntries(fieldsOf(event).map((f) => [f.name, f.kind]))

describe('the fields of a step', () => {
  it('fit the action', () => {
    expect(kinds(step('click'))).toEqual({})
    expect(kinds(step('setText', { text: 'a' }))).toEqual({ text: 'lines' })
    expect(kinds(step('setChecked', { checked: true }))).toEqual({ checked: 'switch' })
    expect(kinds(step('mouseClick', { x: 1, y: 2, button: 'left', modifiers: '' }))).toEqual({ x: 'number', y: 'number', button: 'choice', modifiers: 'modifiers' })
    expect(kinds(step('checkCell', { row: 'Alice', column: 1, expected: '42' }))).toEqual({ row: 'place', column: 'place', expected: 'value' })
    expect(kinds(step('checkTable', { expected: [['a']], columns: ['Name'] }))).toEqual({ columns: 'fixed', expected: 'table' })
    expect(kinds(step('checkTable', { expected: 'people.csv' }))).toEqual({ expected: 'value' })
    expect(kinds(step('checkProperty', { name: 'enabled', expected: true }))).toEqual({ name: 'fixed', how: 'choice', expected: 'switch' })
  })
  it('are there for what nobody has described', () => {
    expect(kinds(step('setText', { text: 'a', timeout: 20, odd: { a: 1 } }))).toEqual({ text: 'lines', timeout: 'number', odd: 'value' })
  })
  it('know what is no step, and what has no object', () => {
    expect(canChange(step('dropped'))).toBe(false)
    expect([hasObject(step('comment')), hasObject(step('click')), hasObject(step('error'))]).toEqual([false, true, false])
  })
  it('offer a key that is not in the list', () => {
    const key = fieldsOf(step('keyClick', { key: 16777399 }))[0]
    expect(key.choices!.at(-1)).toEqual(['16777399', 'Key 16777399'])
  })
})

describe('changing arguments', () => {
  it('leaves alone what nobody touched', () => {
    for (const event of [
      step('setValue', { value: 1.5 }),
      step('selectItem', { item: 'Alice', row: 3, column: 0, parent: '', extend: false }),
      step('selectItem', { row: 3, column: 0, parent: '', extend: false }),
      step('keyClick', { key: 0x41, modifiers: 'ctrl+shift', text: '' }),
      step('checkProperty', { name: 'geometry', expected: { type: 'QRect', x: 1, y: 2, width: 3, height: 4 } }),
      step('checkTable', { expected: [['Alice', 42, null, true]] }),
      step('checkPicture', { name: 'form', tolerance: 0.015 }),
      step('checkPicture', { name: 'form' }),
      step('callMethod', { name: 'resize', arguments: [1, 'a'] }),
      step('setText', { text: 'a\nb', masked: false }),
    ])
      expect(change(event, {}), event.action).toEqual({ args: event.args, problems: {} })
  })
  it('keeps the types', () => {
    expect(change(step('setValue', { value: 42 }), { value: '43' }).args).toEqual({ value: 43 })
    expect(change(step('checkCell', { row: 'Alice', column: 'Age', expected: '42' }), { row: { by: 'number', text: '2' }, expected: '43' }).args).toEqual({ row: 2, column: 'Age', expected: '43' })
    expect(change(step('checkTable', { expected: [['Alice', 42], ['Bob', 7]] }), { expected: [['Alice', '42'], ['Bob', '8'], ['Eve', '1']] }).args).toEqual({ expected: [['Alice', 42], ['Bob', '8'], ['Eve', '1']] })
    expect(change(step('checkPicture', { name: 'form' }), { tolerance: '1.5' }).args).toEqual({ name: 'form', tolerance: 0.015 })
    expect(change(step('checkProperty', { name: 'text', expected: 'Alice' }), { how: 'contains', expected: 'Al' }).args).toEqual({ name: 'text', how: 'contains', expected: 'Al' })
  })
  it('says which field does not fit', () => {
    expect(change(step('setValue', { value: 42 }), { value: 'x' }).problems).toEqual({ value: 'This has to be a number.' })
    expect(change(step('closeTab', { index: 1 }), { index: '-1' }).problems).toHaveProperty('index')
    expect(change(step('checkPicture', { name: 'a' }), { tolerance: '101' }).problems).toHaveProperty('tolerance')
    expect(change(step('checkCell', { row: 1, column: 1, expected: '' }), { row: { by: 'number', text: 'Alice' } }).problems).toHaveProperty('row')
  })
  it('asks for a row only while there is no text', () => {
    const event = step('selectItem', { item: 'Alice' })
    const row = fieldsOf(event).find((f) => f.name === 'row')!
    expect(counts(row, { item: 'Alice' })).toBe(false)
    expect(counts(row, { item: '' })).toBe(true)
    expect(change(event, { item: 'Bob' })).toEqual({ args: { item: 'Bob' }, problems: {} })
    expect(change(event, { item: '' }).problems).toHaveProperty('row')
    expect(change(event, { item: '', row: '2' }).args).toEqual({ item: '', row: 2 })
  })
})

describe('a check of a property', () => {
  it('can be compared in the ways that make sense for the value', () => {
    const ways = (value: Json) => comparisons(value).map(([way]) => way)
    expect(ways('a')).toEqual(['equals', 'differs', 'contains', 'matches'])
    expect(ways([1])).toEqual(['equals', 'differs', 'contains'])
    expect(ways(true)).toEqual(['equals', 'differs'])
  })
  it('proposes the value of now', () => {
    expect(proposal('1.0 (new)', 'matches')).toBe('^1\\.0 \\(new\\)$')
    expect(proposal('1.0 (new)', 'contains')).toBe('1.0 (new)')
    expect(proposal(['a', 'b'], 'contains')).toBe('a')
    expect(expected('b', ['a', 'b'], 'contains')).toBe('b')
    expect(expected('7', 42, 'differs')).toBe(7)
  })
})

it('knows what a key writes', () => {
  expect([textOfKey(0x41, ''), textOfKey(0x41, 'shift'), textOfKey(0x41, 'ctrl'), textOfKey(0x01000007, '')]).toEqual(['a', 'A', '', ''])
})
