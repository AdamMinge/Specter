import { expect, it, vi } from 'vitest'
import * as api from './api'
import { findIn, parts, searchAll } from './search.svelte'

it('finds lines, whatever their capitals, and takes no sign for a rule', () => {
  expect(findIn('a.py', "x = '😀 Here'\nnothing\n  HERE here", 'here').map((f) => [f.line, f.column])).toEqual([[1, 7], [3, 2]])
  expect(findIn('a.py', 'f(x)\nfx', '(x)').map((f) => f.line)).toEqual([1])
  expect(findIn('a.py', 'a-b {c} /', '-b {c} /')).toHaveLength(1)
})

it('prefers what the editor has to what is on the disk', async () => {
  const place = (file: string, line: number) => ({ file, line, column: 0, text: 'here' })
  vi.spyOn(api, 'search').mockResolvedValue({ found: [place('a.py', 1), place('a.py', 4), place('b.py', 2), place('c.py', 3)], more: false })
  const { found } = await searchAll('here', { 'b.py': 'gone', 'c.py': '\n\n\n\nhere', 'd.py': 'here' })
  expect(found.map(({ file, places }) => [file, places.map((p) => p.line)])).toEqual([['a.py', [1, 4]], ['c.py', [5]], ['d.py', [1]]])
})

it('shows the place in its line', () => {
  expect(parts({ file: 'a.py', line: 1, column: 6, text: "    😀 Here, there" }, 'HERE')).toEqual(['😀 ', 'Here', ', there'])
})
