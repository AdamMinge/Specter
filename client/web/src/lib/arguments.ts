// What a step can be given: for every action its arguments, each with the field that fits. What the actions take is in
// `specter/scripts/actions.py` and `checks.py`.
import { comparisons } from './checks'
import { editable, parse } from './format'
import { QT_KEYS } from './qt-keys'
import type { Json, RecEvent } from './types'

export type Kind =
  | 'text'
  | 'lines'
  | 'number'
  /** A number from 0, without a fraction. */
  | 'whole'
  /** A share from 0 to 1, which is shown as 0 to 100. */
  | 'percent'
  | 'switch'
  | 'choice'
  | 'modifiers'
  /** A row or a column: by its text, or by its number from 0. */
  | 'place'
  | 'table'
  /** Anything; it stays of the type it is of. */
  | 'value'
  | 'fixed'

export interface Field {
  name: string
  label: string
  kind: Kind
  hint?: string
  choices?: [string, string][]
  /** Shown only when the step has it. */
  ifThere?: boolean
  /** Counts only while this other field is empty. */
  without?: string
}
/** What is in a field: a text, whether it is on, where an entry is, or the rows of a table. */
export type Place = { by: 'text' | 'number'; text: string }
export type Entered = string | boolean | Place | string[][]

const field = (kind: Kind) => (name: string, label: string, more: Partial<Field> = {}): Field => ({ name, label, kind, ...more })
const text = field('text')
const lines = field('lines')
const number = field('number')
const whole = field('whole')
const on = field('switch')
const fixed = field('fixed')
const choice = (name: string, label: string, choices: [string, string][], more: Partial<Field> = {}) => field('choice')(name, label, { choices, ...more })

const BUTTONS: [string, string][] = [['left', 'Left'], ['right', 'Right'], ['middle', 'Middle'], ['back', 'Back'], ['forward', 'Forward']]
const MODIFIERS = field('modifiers')('modifiers', 'Keys held down')
const POINT = [number('x', 'From the left'), number('y', 'From the top')]
const MOUSE = [...POINT, choice('button', 'Mouse button', BUTTONS), MODIFIERS]
const ITEM = [
  text('item', 'Entry', { hint: 'Its text. In a tree the way to it: Fruit/Apple.' }),
  whole('row', 'Row', { hint: 'Counted from 0. It counts while no text is given above.', without: 'item' }),
  text('parent', 'Below', { hint: 'The rows that lead to it, as row:column/row:column.', without: 'item', ifThere: true }),
  field('place')('column', 'Column', { ifThere: true }),
]
const SECTION = [
  choice('orientation', 'Header', [['horizontal', 'Of a column'], ['vertical', 'Of a row']]),
  whole('section', 'Which', { hint: 'Counted from 0.' }),
]
const HEADER = [...SECTION, { ...MODIFIERS, ifThere: true }]
const GRAPHICS = [text('type', 'Kind of item'), text('name', 'Name of the item'), whole('index', 'Which of them', { hint: 'Counted from 0.' }), ...MOUSE]
const KEY = [
  choice('key', 'Key', QT_KEYS.map(([name, code]) => [String(code), name])),
  MODIFIERS,
  text('text', 'Text it writes'),
]
const TIMES = whole('times', 'Times', { ifThere: true })
const IN_THE_CELL = [number('x', 'In the cell, from the left', { ifThere: true }), number('y', 'In the cell, from the top', { ifThere: true })]
const WHERE = [number('x', 'Start, from the left', { ifThere: true }), number('y', 'Start, from the top', { ifThere: true })]

const FIELDS: Record<string, Field[]> = {
  click: [TIMES, { ...MODIFIERS, ifThere: true }],
  trigger: [on('checked', 'Checked', { ifThere: true })],
  setChecked: [on('checked', 'Checked')],
  setCurrentIndex: [whole('index', 'Entry', { hint: 'Its number, counted from 0.' })],
  setValue: [field('value')('value', 'Value')],
  setText: [lines('text', 'Text')],
  typeText: [lines('text', 'Text')],
  setSelection: [whole('start', 'From the character', { hint: 'Counted from 0.' }), whole('length', 'Length', { hint: '0 puts the cursor there.' })],
  setDateTime: [text('value', 'Date and time', { hint: 'Like 2026-12-19, or 2026-12-19T08:30:00.' })],
  selectItem: [
    ...ITEM,
    on('extend', 'Beside what is selected already', { ifThere: true }),
    choice('mode', 'How', [['select', 'Select it alone'], ['toggle', 'Beside what is selected already'], ['range', 'All from the current entry to this one']], { ifThere: true }),
    ...IN_THE_CELL,
  ],
  editItem: [...ITEM, lines('text', 'New text')],
  checkItem: [...ITEM, on('checked', 'Checked')],
  expandItem: ITEM,
  collapseItem: ITEM,
  doubleClickItem: [...ITEM, ...IN_THE_CELL],
  clickHeader: HEADER,
  doubleClickHeader: HEADER,
  resizeSection: [...SECTION, whole('size', 'Size', { hint: 'Width or height in pixels.' })],
  moveSection: [...SECTION, whole('to', 'To the place', { hint: 'Counted from 0.' })],
  clickGraphicsItem: GRAPHICS,
  doubleClickGraphicsItem: GRAPHICS,
  dragGraphicsItem: [...GRAPHICS, number('dx', 'To the right by'), number('dy', 'Down by')],
  closeTab: [whole('index', 'Tab', { hint: 'Its number, counted from 0.' })],
  moveTab: [whole('from', 'Tab', { hint: 'Its number, counted from 0.' }), whole('to', 'To the place')],
  moveSplitter: [whole('index', 'Handle', { hint: 'Counted from 0.' }), whole('position', 'Position')],
  dragDrop: [
    text('item', 'Entry that is dragged'),
    text('target_item', 'Entry it is dropped on'),
    ...WHERE,
    number('target_x', 'End, from the left', { ifThere: true }),
    number('target_y', 'End, from the top', { ifThere: true }),
  ],
  openContextMenu: [
    text('item', 'Entry', { ifThere: true }),
    text('column', 'Column', { ifThere: true }),
    number('x', 'From the left', { ifThere: true }),
    number('y', 'From the top', { ifThere: true }),
  ],
  setWindowState: [choice('state', 'The window becomes', [['normal', 'Normal'], ['minimized', 'Minimized'], ['maximized', 'Maximized'], ['fullscreen', 'Full screen']])],
  mousePress: MOUSE,
  mouseRelease: MOUSE,
  mouseMove: [...POINT, choice('button', 'Mouse button', [['none', 'None'], ...BUTTONS]), MODIFIERS],
  mouseDoubleClick: MOUSE,
  mouseClick: MOUSE,
  drag: [
    number('x1', 'Start, from the left'),
    number('y1', 'Start, from the top'),
    number('x2', 'End, from the left'),
    number('y2', 'End, from the top'),
    choice('button', 'Mouse button', BUTTONS),
    MODIFIERS,
    whole('steps', 'Moves in between', { ifThere: true }),
  ],
  wheel: [...POINT, number('dx', 'Sideways', { hint: '120 is one notch.' }), number('dy', 'Up (below 0: down)', { hint: '120 is one notch.' }), MODIFIERS],
  keyPress: KEY,
  keyRelease: KEY,
  keyClick: [...KEY, TIMES],
  checkCell: [field('place')('row', 'Row'), field('place')('column', 'Column'), field('value')('expected', 'Expected')],
  checkTable: [fixed('columns', 'Columns', { ifThere: true }), field('table')('expected', 'Expected rows')],
  checkPicture: [text('name', 'Picture', { hint: 'Its name in the folder “pictures” of the suite.' }), field('percent')('tolerance', 'May differ, in % of the picture')],
  comment: [text('text', 'Comment')],
  screenshot: [text('title', 'Title')],
  setProperty: [fixed('name', 'Property'), field('value')('value', 'Value')],
  callMethod: [fixed('name', 'Method'), field('value')('arguments', 'Arguments', { hint: 'As a list in JSON: [1, "two"].' })],
}
/** What is written by the recorder itself, and is no step. */
const NOTES = new Set(['error', 'dropped'])
const NO_OBJECT = new Set(['comment', 'screenshot'])

export const canChange = (event: RecEvent) => !NOTES.has(event.action)
export const hasObject = (event: RecEvent) => canChange(event) && !NO_OBJECT.has(event.action)

/** A field for an argument nobody has described, by what it holds. */
function unknown(name: string, value: Json): Field {
  return { name, label: name, kind: typeof value === 'boolean' ? 'switch' : typeof value === 'number' ? 'number' : 'value' }
}

/** The fields for a step, in the order they are shown. */
export function fieldsOf(event: RecEvent): Field[] {
  const { action, args } = event
  let known = FIELDS[action] ?? []
  if (action === 'checkProperty') {
    const wanted = args.expected ?? null
    const ways: [string, string][] = comparisons(wanted)
    const how = String(args.how ?? 'equals')
    if (!ways.some(([way]) => way === how)) ways.push([how, how])
    known = [fixed('name', 'Property'), choice('how', 'It', ways), field('value')('expected', 'Expected')]
  }
  const fields = known.filter((f) => !f.ifThere || f.name in args).map((f) => fitting(f, args[f.name]))
  const others = Object.keys(args).filter((name) => name !== 'masked' && name !== 'target' && !known.some((f) => f.name === name))
  return [...fields, ...others.map((name) => unknown(name, args[name]))]
}

/** Another kind of field, when the value is not one that the usual field could show. */
function fitting(f: Field, value: Json | undefined): Field {
  if (value === undefined || value === null) return f
  if (f.kind === 'choice' && !f.choices!.some(([choice]) => choice === String(value)))
    return { ...f, choices: [...f.choices!, [String(value), f.name === 'key' ? `Key ${value}` : String(value)]] }
  if (f.kind === 'table' && !isTable(value)) return { ...f, kind: 'value' } // the name of a file, or rows with names
  if (f.kind === 'value' && typeof value === 'boolean') return { ...f, kind: 'switch' }
  if ((f.kind === 'value' || f.kind === 'text') && typeof value === 'string' && value.includes('\n')) return { ...f, kind: 'lines' }
  if ((f.kind === 'text' || f.kind === 'lines') && typeof value !== 'string') return { ...f, kind: 'value' }
  return f
}
const isTable = (value: Json): value is Json[][] =>
  Array.isArray(value) && value.every((row) => Array.isArray(row) && row.every((cell) => cell === null || typeof cell !== 'object'))

/** What a field begins with. */
export function entered(f: Field, value: Json | undefined): Entered {
  if (f.kind === 'switch') return value === true
  if (f.kind === 'place') return { by: typeof value === 'number' ? 'number' : 'text', text: value === undefined ? '' : String(value) }
  if (f.kind === 'table') return ((value ?? []) as Json[][]).map((row) => row.map((cell) => (cell === null ? '' : String(cell))))
  if (f.kind === 'choice') return value === undefined || value === null ? f.choices![0][0] : String(value)
  if (value === undefined || value === null) return ''
  if (f.kind === 'percent') return String(Number((Number(value) * 100).toFixed(6)))
  if (f.kind === 'fixed' && Array.isArray(value)) return value.join(', ')
  return editable(value)
}

/** The argument that was entered; undefined: none. Throws when it does not fit. */
export function argument(f: Field, value: Entered, before: Json | undefined): Json | undefined {
  if (f.kind === 'fixed') return before
  if (f.kind === 'switch') return value as boolean
  if (f.kind === 'table') return asBefore(value as string[][], before)
  if (f.kind === 'place') {
    const place = value as Place
    if (place.by === 'text') return place.text
    return wholeNumber(place.text)
  }
  const typed = value as string
  if (typed === '' && before === undefined && f.kind !== 'lines') return undefined
  if (f.kind === 'whole') return wholeNumber(typed)
  if (f.kind === 'number') return parse(typed, 0)
  if (f.kind === 'percent') {
    const percent = typed.trim() === '' ? 0 : Number(typed)
    if (!(percent >= 0 && percent <= 100)) throw new Error('This has to be a number from 0 to 100.')
    return Number((percent / 100).toFixed(8))
  }
  if (f.name === 'key') return Number(typed)
  if (f.kind === 'value' && before !== undefined) return parse(typed, before)
  return typed
}
function wholeNumber(typed: string): number {
  if (!/^\s*\d+\s*$/.test(typed)) throw new Error('This has to be a whole number, counted from 0.')
  return Number(typed)
}
/** The cells, where nobody changed them with the type they had: 42 stays a number. */
function asBefore(rows: string[][], before: Json | undefined): Json {
  const were = isTable(before ?? null) ? (before as Json[][]) : []
  return rows.map((row, y) =>
    row.map((cell, x) => {
      const was = were[y]?.[x]
      return was !== undefined && (was === null ? '' : String(was)) === cell ? was : cell
    }),
  )
}

/** Whether a field counts, with what is in the others. */
export const counts = (f: Field, values: Record<string, Entered>) => f.without === undefined || values[f.without] === ''

/** All arguments of the step, with what was entered; `problems` says which fields do not fit. */
export function changedArgs(event: RecEvent, fields: Field[], values: Record<string, Entered>): { args: Record<string, Json>; problems: Record<string, string> } {
  const args = { ...event.args }
  const problems: Record<string, string> = {}
  for (const f of fields) {
    if (!counts(f, values)) continue
    const before = event.args[f.name]
    if (before === undefined && same(values[f.name], entered(f, undefined))) {
      // Nobody touched it, so the step goes on without it; only a number that nothing stands in for is missed.
      if (f.kind === 'whole') problems[f.name] = 'This has to be a whole number, counted from 0.'
      continue
    }
    try {
      const value = argument(f, values[f.name], before)
      if (value !== undefined) args[f.name] = value
    } catch (error) {
      problems[f.name] = (error as Error).message
    }
  }
  return { args, problems }
}
const same = (a: Entered, b: Entered) => JSON.stringify(a) === JSON.stringify(b)
