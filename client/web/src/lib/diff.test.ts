import { expect, it } from 'vitest'
import { compare, shorten } from './diff'

const MARKS = { same: ' ', first: '-', second: '+' }
const shown = (first: string, second: string) => compare(first, second).map((line) => `${MARKS[line.kind]}${line.text}${line.at}`)

it.each([
  ['nothing', 'a\nb', 'a\nb', [' a1', ' b2']],
  ['a line that is new', 'a\nc', 'a\nb\nc', [' a1', '+b2', ' c3']],
  ['a line that is gone', 'a\nb\nc', 'a\nc', [' a1', '-b2', ' c2']],
  ['a line that is another one', 'a\nb\nc', 'a\nx\nc', [' a1', '-b2', '+x2', ' c3']],
  ['the same line twice', 'a\na', 'a\na\na', [' a1', ' a2', '+a3']],
  ['two places', 'a\nb\nc\nd', 'x\nb\nc\ny', ['-a1', '+x1', ' b2', ' c3', '-d4', '+y4']],
  ['everything', 'a', 'b', ['-a1', '+b1']],
])('finds %s', (_, first, second, lines) => expect(shown(first, second)).toEqual(lines))

it('takes two large texts without a line in common as one block each', () => {
  const many = (letter: string) => Array.from({ length: 3000 }, (_, i) => `${letter}${i}`).join('\n')
  const lines = compare(many('a'), many('b'))
  expect([lines.length, lines[0].kind, lines[2999].kind, lines[3000].kind]).toEqual([6000, 'first', 'first', 'second'])
})

it('leaves out what is far from any difference', () => {
  const text = Array.from({ length: 20 }, (_, i) => `l${i + 1}`)
  const other = text.with(9, 'x')
  expect(shorten(compare(text.join('\n'), other.join('\n')), 1).map((line) => line?.text ?? null)).toEqual([null, 'l9', 'l10', 'x', 'l11', null])
  expect(shorten(compare('a', 'a'))).toEqual([null])
})
