// The entries of a table, a list, a tree, a combo box or a tab bar, as far as one has looked at them: rows come in
// pages, and what is below a row of a tree when it is opened.
import * as api from './api'
import type { Item, Items, Selected } from './types'
import { messageOf } from './ui.svelte'

const PAGE = 200
const AT_ONCE = 1000 // what the server gives in one answer

/** Qt's own classes that have entries, and properties by which classes made from them are known. */
const TYPES = /^Q(Table|List|Tree|Column|Undo)(View|Widget)$|^Q(Font)?ComboBox$|^QTabBar$/
const MARKS = ['selectionBehavior', 'maxVisibleItems', 'drawBase']
export const hasEntries = (object: Selected) =>
  TYPES.test(object.type) || object.properties.some((property) => MARKS.includes(property.name))

/** One row of what is shown. */
export interface Row {
  /** Where it is, for what is below it; it is the row's alone. */
  key: string
  row: number
  depth: number
  cells: Item[]
  /** Open or closed; null: nothing is below it. */
  open: boolean | null
}
/** Stands for the rows of a level that were not asked for yet. */
export interface More {
  key: string
  parent: string
  depth: number
  shown: number
  of: number
}
export type Line = Row | More
export const isRow = (line: Line): line is Row => 'cells' in line

interface Level {
  rows: Item[][]
  /** How many there are, and the first one that was not asked for. */
  count: number
  next: number
}

export class Entries {
  readonly object: string
  columns = $state.raw<string[]>([])
  width = $state(0)
  problem = $state('')
  /** Something has arrived. */
  ready = $state(false)
  #levels = $state.raw<ReadonlyMap<string, Level>>(new Map())
  #open = $state.raw<ReadonlySet<string>>(new Set())
  #asking = new Set<string>()
  #refreshing = false

  constructor(object: string) {
    this.object = object
  }

  /** How many rows are on top, also those that were not asked for. */
  get count(): number {
    return this.#levels.get('')?.count ?? 0
  }
  readonly lines: Line[] = $derived.by(() => {
    const lines: Line[] = []
    const add = (parent: string, depth: number) => {
      const level = this.#levels.get(parent)
      if (!level) return
      for (const cells of level.rows) {
        const key = cells[0].below
        const open = cells[0].children > 0 ? this.#open.has(key) : null
        lines.push({ key, row: cells[0].row, depth, cells, open })
        if (open) add(key, depth + 1)
      }
      if (level.next < level.count) lines.push({ key: `more ${parent}`, parent, depth, shown: level.next, of: level.count })
    }
    add('', 0)
    return lines
  })

  /** The next rows of a level. */
  async more(parent = ''): Promise<void> {
    if (this.#asking.has(parent)) return
    this.#asking.add(parent)
    try {
      const before = this.#levels.get(parent)
      const page = await api.items(this.object, parent, before?.next ?? 0, PAGE)
      this.#take(page)
      this.#set(parent, added(before, page, PAGE))
    } catch (error) {
      this.problem = messageOf(error)
    } finally {
      this.#asking.delete(parent)
    }
  }

  async toggle(row: Row, open = !row.open): Promise<void> {
    if (row.open === null) return
    const all = new Set(this.#open)
    if (open) all.add(row.key)
    else all.delete(row.key)
    this.#open = all
    if (open && !this.#levels.has(row.key)) await this.more(row.key)
  }

  /** Ask again for all that is shown. What has stayed as it was is not touched, so nothing moves without a reason. */
  async refresh(): Promise<void> {
    if (this.#refreshing) return
    this.#refreshing = true
    try {
      const levels = new Map<string, Level>()
      const wanted = ['']
      for (const parent of wanted) {
        let level: Level | undefined
        const upTo = this.#levels.get(parent)?.next ?? PAGE
        do {
          const rows = Math.min(AT_ONCE, upTo - (level?.next ?? 0))
          const page = await api.items(this.object, parent, level?.next ?? 0, rows)
          this.#take(page)
          level = added(level, page, rows)
        } while (level.next < Math.min(upTo, level.count))
        levels.set(parent, level)
        for (const [first] of level.rows) if (first.children > 0 && this.#open.has(first.below)) wanted.push(first.below)
      }
      if (JSON.stringify([...levels]) !== JSON.stringify([...this.#levels])) this.#levels = levels
    } catch (error) {
      this.problem = messageOf(error)
    } finally {
      this.#refreshing = false
    }
  }

  #take(page: Items): void {
    this.problem = ''
    this.ready = true
    if (page.columns.join('\n') !== this.columns.join('\n')) this.columns = page.columns
    this.width = Math.max(1, page.column_count)
  }
  #set(parent: string, level: Level): void {
    this.#levels = new Map(this.#levels).set(parent, level)
  }

  // -- what a check is told ------------------------------------------------------------

  /** A column by the text of its header, or by its number when that does not tell it. */
  column(index: number): string | number {
    const name = this.columns[index]
    return name && this.columns.filter((other) => other === name).length === 1 ? name : index
  }
  /** The arguments of `checkCell` for a cell. The server takes the number when the text is not that of one row alone. */
  cell(item: Item): { row: string | number; column: string | number; expected: string; number?: number } {
    const row = item.path || item.row
    return { row, column: this.column(item.column), expected: item.text, ...(item.parent === '' ? { number: item.row } : {}) }
  }
}

/** A level with one more page. Rows that are hidden in the application are missing in it. */
function added(before: Level | undefined, page: Items, asked: number): Level {
  const rows = new Map<number, Item[]>()
  for (const item of page.items) rows.set(item.row, [...(rows.get(item.row) ?? []), item])
  const last = Math.max(-1, ...rows.keys())
  const from = before?.next ?? 0
  return {
    rows: [...(before?.rows ?? []), ...[...rows].toSorted(([a], [b]) => a - b).map(([, cells]) => cells)],
    count: page.row_count,
    next: last >= 0 ? last + 1 : from + asked,
  }
}
