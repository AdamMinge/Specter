import { expect, test } from 'vitest'
import { asLines, fromLines } from './variables'

test('variables and their lines', () => {
  const variables = { PATH: 'C:\\Qt\\bin;${PATH}', EMPTY: '', URL: 'a=b' }
  expect(asLines(variables)).toBe('PATH=C:\\Qt\\bin;${PATH}\nEMPTY=\nURL=a=b')
  expect(fromLines(asLines(variables))).toEqual({ variables, wrong: '' })
  expect(fromLines('\r\n  A=1\r\n\n')).toEqual({ variables: { A: '1' }, wrong: '' })
})

test('a line that says nothing is named', () => {
  expect(fromLines('A=1\nPATH\n=2')).toEqual({ variables: { A: '1' }, wrong: 'PATH' })
})
