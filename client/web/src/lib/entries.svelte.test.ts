import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from './api'
import { Entries, hasEntries, isRow, type Row } from './entries.svelte'
import type { Item, Items, Selected } from './types'

type Branch = { texts: string[]; below?: Branch[] }
/** What the server answers for a tree like this. */
function serve(tree: { top: Branch[] }, columns: string[] = []) {
  return vi.spyOn(api, 'items').mockImplementation(async (_id, parent = '', first = 0, rows = 200): Promise<Items> => {
    let level = tree.top
    let path = ''
    for (const part of parent.split('/').filter(Boolean)) {
      const branch = level[parseInt(part)]
      path += `${branch.texts[0]}/`
      level = branch.below ?? []
    }
    const width = Math.max(1, columns.length)
    const items = level.slice(first, first + rows).flatMap((branch, i) =>
      branch.texts.map((text, column): Item => ({
        text, row: first + i, column, parent, below: `${parent ? `${parent}/` : ''}${first + i}:0`, path: path + branch.texts[0],
        checked: null, selected: false, enabled: true, children: branch.below?.length ?? 0, value: null,
      })),
    )
    return { row_count: level.length, column_count: width, columns, items }
  })
}
const texts = (entries: Entries) => entries.lines.map((line) => (isRow(line) ? `${' '.repeat(line.depth)}${line.cells[0].text}` : `${line.shown} of ${line.of}`))
const row = (entries: Entries, text: string) => entries.lines.find((line): line is Row => isRow(line) && line.cells[0].text === text)!

beforeEach(() => vi.restoreAllMocks())

describe('Entries', () => {
  it('has the rows page by page', async () => {
    const asked = serve({ top: Array.from({ length: 450 }, (_, i) => ({ texts: [`${i}`] })) })
    const entries = new Entries('1')
    await entries.more()
    expect(entries.lines).toHaveLength(201)
    expect(texts(entries).at(-1)).toBe('200 of 450')
    await entries.more()
    await entries.more()
    expect(entries.lines).toHaveLength(450)
    expect(asked.mock.calls.map((call) => call[2])).toEqual([0, 200, 400])
    asked.mockClear()
    await entries.refresh()
    expect(asked.mock.calls).toEqual([['1', '', 0, 450]])
  })

  it('opens a tree level by level, and keeps it open', async () => {
    const tree = { top: [{ texts: ['Fruit'], below: [{ texts: ['Apple'] }, { texts: ['Pear'], below: [{ texts: ['Green'] }] }] }, { texts: ['Bread'] }] }
    const asked = serve(tree)
    const entries = new Entries('1')
    await entries.more()
    expect([row(entries, 'Fruit').open, row(entries, 'Bread').open]).toEqual([false, null])
    await entries.toggle(row(entries, 'Fruit'))
    await entries.toggle(row(entries, 'Pear'))
    expect(texts(entries)).toEqual(['Fruit', ' Apple', ' Pear', '  Green', 'Bread'])
    expect(asked).toHaveBeenLastCalledWith('1', '0:0/1:0', 0, 200)
    tree.top[0].below![0].texts = ['Cherry']
    await entries.refresh()
    expect(texts(entries)).toEqual(['Fruit', ' Cherry', ' Pear', '  Green', 'Bread'])
    await entries.toggle(row(entries, 'Fruit'))
    expect(texts(entries)).toEqual(['Fruit', 'Bread'])
  })

  it('does not touch what has stayed as it was', async () => {
    serve({ top: [{ texts: ['a'] }] })
    const entries = new Entries('1')
    await entries.more()
    const before = entries.lines[0]
    await entries.refresh()
    expect(entries.lines[0]).toBe(before)
  })

  it('says why there are none', async () => {
    vi.spyOn(api, 'items').mockRejectedValue(new api.ApiError(404, 'This object has no entries.'))
    const entries = new Entries('1')
    await entries.more()
    expect(entries.problem).toBe('This object has no entries.')
  })

  it('names a cell so that a check finds it', async () => {
    serve({ top: [{ texts: ['Alice', '42', 'x'] }, { texts: ['', '7', 'y'] }] }, ['Name', 'Age', 'Age'])
    const entries = new Entries('1')
    await entries.more()
    const [alice, nobody] = entries.lines as Row[]
    expect(entries.cell(alice.cells[0])).toEqual({ row: 'Alice', column: 'Name', expected: 'Alice', number: 0 })
    expect(entries.cell(nobody.cells[1])).toEqual({ row: 1, column: 1, expected: '7', number: 1 })
  })
})

it('knows what can have entries', () => {
  const object = (type: string, ...names: string[]): Selected => ({
    id: '1', type, path: '', name: '', query: '', exact: '', window: '', properties: names.map((name) => ({ name, value: 0, read_only: false })),
  })
  expect(['QTableWidget', 'QTreeView', 'QListWidget', 'QComboBox', 'QTabBar'].every((type) => hasEntries(object(type)))).toBe(true)
  expect(['QPushButton', 'QTabWidget', 'QMenu'].some((type) => hasEntries(object(type)))).toBe(false)
  expect(hasEntries(object('PeopleTable', 'objectName', 'selectionBehavior'))).toBe(true)
})
