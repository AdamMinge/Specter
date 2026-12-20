import { describe, expect, it } from 'vitest'
import { attemptsOf, casesOf, isStep, picturesOf } from './reported'
import type { Entry } from './types'

const entry = (kind: string, text = '', more: Partial<Entry> = {}): Entry => ({
  kind, text, detail: '', file: '', line: 0, t: 0, image: null, case: '', expected: null, difference: null, picture_name: '', missing: '', attempt: 1, ...more,
})
const placed = (...entries: Entry[]) => attemptsOf(entries)[0].entries

describe('attempts', () => {
  it('keep the places of their entries', () => {
    const found = attemptsOf([
      entry('step'), entry('fail'),
      entry('section', 'Attempt 2 of 2', { attempt: 2 }), entry('step', '', { attempt: 2 }), entry('pass', '', { attempt: 2 }),
    ])
    expect(found.map((one) => [one.number, one.problems, one.entries.map(({ at }) => at)])).toEqual([[1, 1, [0, 1]], [2, 0, [3, 4]]])
  })
  it('are none without entries', () => expect(attemptsOf([])).toEqual([]))
})

describe('cases', () => {
  it('are told apart, also when two have the same name', () => {
    const found = casesOf(placed(
      entry('section', 'Add people'),
      entry('section', 'Alice', { case: 'Alice' }), entry('step', 'a', { case: 'Alice' }),
      entry('section', 'Alice', { case: 'Alice' }), entry('fail', 'b', { case: 'Alice' }),
      entry('log', 'done'),
    ))
    expect(found.map((one) => [one.name, one.problems, one.entries.map((e) => e.entry.text)])).toEqual([
      ['', 0, ['Add people']], ['Alice', 0, ['a']], ['Alice', 1, ['b']], ['', 0, ['done']],
    ])
  })
})

describe('the pictures around an entry', () => {
  it('are those of the steps and failures', () => {
    const found = picturesOf(placed(
      entry('section'), entry('step', '', { image: '1' }), entry('pass'), entry('step', '', { image: '2' }), entry('fail', '', { image: '3' }),
    ))
    expect(found.map((one) => [one.before, one.after])).toEqual([[null, null], [null, '1'], ['1', '1'], ['1', '2'], ['2', '3']])
  })
  it('are not those of one object', () => {
    const found = picturesOf(placed(
      entry('step', '', { image: '1' }), entry('fail', '', { image: 'button', picture_name: 'the button' }), entry('screenshot', '', { image: 'field' }), entry('pass'),
    ))
    expect(found.map((one) => [one.before, one.after])).toEqual([[null, '1'], ['1', '1'], ['1', 'field'], ['1', '1']])
  })
  it('end at a step without one', () => {
    const found = picturesOf(placed(entry('fail', '', { image: '1' }), entry('step'), entry('pass')))
    expect(found.map((one) => [one.before, one.after])).toEqual([[null, '1'], ['1', null], [null, null]])
  })
})

it('counts what the application says for its makers as a step', () => {
  expect(isStep(entry('app', '', { detail: 'debug, qt.network' }))).toBe(true)
  expect(isStep(entry('app', '', { detail: 'warning' }))).toBe(false)
  expect(isStep(entry('app', '', { detail: 'application' }))).toBe(false)
})
