import { render, screen, waitFor, within } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '../lib/api'
import { live } from '../lib/live.svelte'
import { selection } from '../lib/selection.svelte'
import { steps } from '../lib/steps.svelte'
import type { Item, Json, Property, RecEvent, Recorder, Suite } from '../lib/types'
import { ui } from '../lib/ui.svelte'
import CheckDialog from './dialogs/CheckDialog.svelte'
import PictureCheckDialog from './dialogs/PictureCheckDialog.svelte'
import StepDialog from './dialogs/StepDialog.svelte'
import Menu from './Menu.svelte'
import PropertyPanel from './PropertyPanel.svelte'
import RecorderPanel from './RecorderPanel.svelte'

const step = (seq: number, action: string, args: Record<string, Json> = {}, more: Partial<RecEvent> = {}): RecEvent => ({
  seq, t_ms: seq * 100, action, object: `object${seq}`, query: `{"type":"^QSpinBox$","n":${seq}}`, known: false, args, raw: false, line: `m.${action}(names.object${seq})`, ...more,
})
const STEPS = [step(1, 'setText', { text: 'Alice' }), step(2, 'setValue', { value: 42 }), step(3, 'click'), step(4, 'keyClick', { key: 0x41, modifiers: '', text: 'a' })]
const suite: Suite = {
  path: '/suite', name: 'suite', tests: [], files: [], infos: {}, settings: { timeout: 600, retries: 0, keep_runs: 50 },
  app: { path: '/shop', args: '', subprocess: '', folder: '', environment: {}, start_timeout: 30, close_timeout: 5, restart: true }, app_path: '/shop', app_folder: '', problem: '',
}
function tell(events: RecEvent[] = STEPS, more: Partial<Recorder> = {}) {
  live.apply({ type: 'recorder_events', start: 0, events })
  live.apply({ type: 'recorder', recorder: { state: 'stopped', truncated: false, problem: '', count: events.length, saved: '', held: 0, undo: '', redo: '', replay: null, ...more } })
}
async function choose(type: string, name: string, properties: Property[] = []) {
  vi.spyOn(api, 'select').mockResolvedValue({ id: '9', type, path: '', name, query: `{"type":"^${type}$"}`, exact: '', window: '9', properties })
  await selection.select('9')
}
const property = (name: string, value: Json): Property => ({ name, value, read_only: false })
const option = (n: number) => screen.getAllByRole('option')[n - 1]
const chosen = () => steps.chosen.map((event) => event.seq)

beforeEach(() => {
  vi.restoreAllMocks()
  vi.spyOn(api, 'recordedScript').mockResolvedValue({ script: '', names: '' })
  vi.spyOn(api, 'methods').mockResolvedValue([])
  live.apply({ type: 'connection', connection: { state: 'connected', app: { pid: 7, name: 'shop', path: '/shop', port: 5010, host: '127.0.0.1', launched: true, elsewhere: false }, message: '' } })
  live.apply({ type: 'suite', suite })
  selection.clear()
  steps.choose(null)
  ui.dialog = ui.question = ui.property = ui.next = ui.repair = null
  ui.toasts = []
  tell()
})

describe('the steps', () => {
  it('are removed together', async () => {
    const remove = vi.spyOn(api, 'removeFromRecording').mockResolvedValue(undefined)
    render(RecorderPanel)
    const user = userEvent.setup()
    await user.click(option(2))
    await user.keyboard('{Shift>}')
    await user.click(option(4))
    await user.keyboard('{/Shift}{Control>}')
    await user.click(option(3))
    await user.keyboard('{/Control}')
    expect(chosen()).toEqual([2, 4])
    expect(screen.getByText(/2 are selected\. What is added comes after the last of them/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Remove 2 steps' }))
    expect(remove).toHaveBeenCalledExactlyOnceWith([2, 4])
  })

  it('are moved with the keys and the menu', async () => {
    const move = vi.spyOn(api, 'moveRecorded').mockImplementation(async (seqs, after) => {
      const left = live.events.filter((e) => !seqs.includes(e.seq))
      left.splice(after === null ? 0 : left.findIndex((e) => e.seq === after) + 1, 0, ...live.events.filter((e) => seqs.includes(e.seq)))
      tell(left)
    })
    render(RecorderPanel)
    await userEvent.click(option(1))
    await userEvent.keyboard('{Alt>}{ArrowDown}{/Alt}')
    await waitFor(() => expect(move).toHaveBeenCalledExactlyOnceWith([1], 2))
    await userEvent.pointer({ keys: '[MouseRight]', target: option(4) })
    const menu = screen.getByRole('menu', { name: 'What to do with the step' })
    expect(within(menu).getByRole('menuitem', { name: /Move down/ })).toBeDisabled()
    await userEvent.click(within(menu).getByRole('menuitem', { name: 'Move to the beginning' }))
    await waitFor(() => expect(move).toHaveBeenLastCalledWith([4], null))
    expect(screen.queryByRole('menu')).toBeNull()
    expect(screen.getByRole('listbox')).toHaveFocus()
  })

  it('open to be changed with Enter and with a double click, but not while one records', async () => {
    render(RecorderPanel)
    await userEvent.click(option(1))
    await userEvent.keyboard('{Enter}')
    expect(ui.dialog).toBe('step')
    ui.dialog = null
    await userEvent.dblClick(option(2))
    expect(ui.dialog).toBe('step')
    expect(chosen()).toEqual([2])
    ui.dialog = null
    tell(STEPS, { state: 'recording' })
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Change the step' })).toBeNull())
    await userEvent.dblClick(option(3))
    expect(ui.dialog).toBeNull()
  })

  it('offer to mend the object a replay did not find', async () => {
    tell(STEPS, { replay: { outcome: 'error', message: 'no', step: 3, failures: [{ seq: 2, text: 'is not 1', detail: '', missing: '' }, { seq: 3, text: 'not there', detail: '', missing: '{"a":1}' }] } })
    render(RecorderPanel)
    await userEvent.click(screen.getByRole('button', { name: 'Fix this object…' })) // only one of them
    expect(ui.repair).toBe('{"a":1}')
  })
})

describe('a context menu', () => {
  it('stays inside the window, also when it is opened again at another place', async () => {
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 200, 300))
    const action = vi.fn()
    document.body.tabIndex = 0
    const { component } = render(Menu, { label: 'More', opener: false, items: [{ label: 'Do it', action }] })
    const top = () => parseFloat(screen.getByRole('menu').style.top)
    component.openAt(10, 20)
    await waitFor(() => expect(top()).toBe(20))
    component.openAt(10, window.innerHeight - 5)
    await waitFor(() => expect(top()).toBe(window.innerHeight - 304))
    expect(screen.getByRole('menuitem')).toHaveFocus()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).toBeNull()
    expect(document.body).toHaveFocus() // where it was before the first time
  })
})

describe('changing a step', () => {
  it('gives it other arguments and another object in one change', async () => {
    const change = vi.spyOn(api, 'changeRecorded').mockResolvedValue(undefined)
    await choose('QPushButton', 'addButton')
    steps.choose(2)
    render(StepDialog)
    const field = screen.getByRole('textbox', { name: 'Value' })
    expect(field).toHaveFocus()
    await userEvent.clear(field)
    await userEvent.type(field, 'x{Enter}')
    expect(screen.getByRole('alert')).toHaveTextContent('This has to be a number.')
    expect(change).not.toHaveBeenCalled()
    await userEvent.clear(field)
    await userEvent.type(field, '43')
    await userEvent.click(screen.getByRole('radio', { name: /The selected object: addButton/ }))
    expect(screen.getByRole('status')).toHaveTextContent('The step is about a QSpinBox. It may not work with a QPushButton.')
    await userEvent.click(screen.getByRole('button', { name: 'Change' }))
    expect(change).toHaveBeenCalledExactlyOnceWith(2, { args: { value: 43 }, object: '9' })
    expect(ui.dialog).toBeNull()
  })

  it('does nothing when nothing was changed', async () => {
    const change = vi.spyOn(api, 'changeRecorded').mockResolvedValue(undefined)
    steps.choose(1)
    ui.dialog = 'step'
    render(StepDialog)
    expect(screen.getByRole('radio', { name: /select one in the tree first/ })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Change' }))
    expect(change).not.toHaveBeenCalled()
    expect(ui.dialog).toBeNull()
  })

  it('has the known keys, and the text that goes with them', async () => {
    const change = vi.spyOn(api, 'changeRecorded').mockResolvedValue(undefined)
    steps.choose(4)
    render(StepDialog)
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Key' }), 'B')
    await userEvent.click(screen.getByRole('checkbox', { name: 'Shift' }))
    expect(screen.getByRole('textbox', { name: 'Text it writes' })).toHaveValue('B')
    await userEvent.click(screen.getByRole('button', { name: 'Change' }))
    expect(change).toHaveBeenCalledExactlyOnceWith(4, { args: { key: 0x42, modifiers: 'shift', text: 'B' } })
  })

  it('has the rows of a table', async () => {
    const change = vi.spyOn(api, 'changeRecorded').mockResolvedValue(undefined)
    tell([step(5, 'checkTable', { expected: [['Alice', '42'], ['Bob', '7']], columns: ['Name', 'Age'] })])
    steps.choose(5)
    render(StepDialog)
    await userEvent.type(screen.getByRole('textbox', { name: 'Row 0, Age' }), '0')
    await userEvent.click(screen.getByRole('button', { name: 'Take out row 1' }))
    await userEvent.click(screen.getByRole('button', { name: 'Add a row' }))
    await userEvent.type(screen.getByRole('textbox', { name: 'Row 1, Name' }), 'Eve')
    await userEvent.click(screen.getByRole('button', { name: 'Change' }))
    expect(change).toHaveBeenCalledExactlyOnceWith(5, { args: { expected: [['Alice', '420'], ['Eve', '']], columns: ['Name', 'Age'] } })
  })
})

describe('choosing a check', () => {
  const PROPERTIES = [property('enabled', true), property('text', 'v1.0'), property('width', 80)]

  it('adds several at once, each compared in its own way', async () => {
    const add = vi.spyOn(api, 'addToRecording').mockResolvedValue({ seqs: [10, 11] })
    await choose('QLabel', 'title', PROPERTIES)
    steps.choose(1)
    steps.choose(2, 'range')
    ui.property = 'text'
    render(CheckDialog)
    const text = screen.getByRole('textbox', { name: 'text: expected' })
    expect(text).toHaveValue('v1.0')
    expect(text).toHaveFocus()
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'text: how it is compared' }), 'matches the pattern')
    expect(text).toHaveValue('^v1\\.0$')
    await userEvent.click(screen.getByRole('checkbox', { name: 'width' }))
    const width = screen.getByRole('textbox', { name: 'width: expected' })
    await userEvent.clear(width)
    await userEvent.type(width, 'wide')
    await userEvent.click(screen.getByRole('button', { name: 'Add 2 checks' }))
    expect(screen.getByRole('alert')).toHaveTextContent('number')
    await userEvent.clear(width)
    await userEvent.type(width, '90')
    await userEvent.click(screen.getByRole('button', { name: 'Add 2 checks' }))
    expect(add).toHaveBeenCalledExactlyOnceWith(
      [
        { action: 'checkProperty', args: { name: 'text', expected: '^v1\\.0$', how: 'matches' } },
        { action: 'checkProperty', args: { name: 'width', expected: 90 } },
      ],
      '9',
      2,
    )
    expect(ui.step).toBe(11)
    expect(ui.toasts[0].text).toBe('The recording checks 2 properties.')
  })

  it('says what is wrong and stays open', async () => {
    vi.spyOn(api, 'addToRecording').mockRejectedValue(new api.ApiError(400, 'This is not a regular expression.'))
    await choose('QLabel', 'title', PROPERTIES)
    ui.dialog = 'check'
    render(CheckDialog)
    expect(screen.getByRole('button', { name: 'Add the check' })).toBeDisabled()
    await userEvent.type(screen.getByRole('searchbox'), 'ena')
    expect(screen.getAllByRole('checkbox')).toHaveLength(1)
    await userEvent.click(screen.getByRole('checkbox', { name: 'enabled' }))
    await userEvent.click(screen.getByRole('button', { name: 'Add the check' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('not a regular expression')
    expect(ui.dialog).toBe('check')
  })

  it('is offered for the object, and for every property', async () => {
    const add = vi.spyOn(api, 'addToRecording').mockResolvedValue({ seqs: [10] })
    await choose('QLabel', 'title', PROPERTIES)
    render(PropertyPanel)
    const more = screen.getByRole('button', { name: 'Other checks of this object' })
    await userEvent.click(more)
    await userEvent.click(screen.getByRole('menuitem', { name: /It does not exist/ }))
    expect(add).toHaveBeenLastCalledWith([{ action: 'checkMissing' }], '9', null)
    await userEvent.click(screen.getByRole('button', { name: 'Compare width in another way…' }))
    expect([ui.dialog, ui.property]).toEqual(['check', 'width'])
    await userEvent.click(more)
    await userEvent.click(screen.getByRole('menuitem', { name: /Its properties/ }))
    expect([ui.dialog, ui.property]).toEqual(['check', null])
    live.apply({ type: 'suite', suite: null })
    await userEvent.click(more)
    await userEvent.click(screen.getByRole('menuitem', { name: /It looks like this/ }))
    expect([ui.dialog, ui.next]).toEqual(['suite', 'checkpicture'])
  })

  it('asks before a picture is replaced', async () => {
    const add = vi.spyOn(api, 'addToRecording').mockRejectedValueOnce(new api.ApiError(409, 'There is one.', 'exists')).mockResolvedValue({ seqs: [10] })
    await choose('QLabel', 'title')
    ui.dialog = 'checkpicture'
    render(PictureCheckDialog)
    expect(screen.getByRole('textbox', { name: /Name of the picture/ })).toHaveValue('title')
    const percent = screen.getByRole('textbox', { name: /May differ/ })
    await userEvent.clear(percent)
    await userEvent.type(percent, '101')
    expect(screen.getByRole('button', { name: 'Add the check' })).toBeDisabled()
    await userEvent.clear(percent)
    await userEvent.type(percent, '1.5{Enter}')
    await waitFor(() => expect(ui.question?.title).toBe('Replace the picture “title”?'))
    expect(ui.dialog).toBe('checkpicture')
    ui.question!.answer(true)
    await waitFor(() => expect(ui.dialog).toBeNull())
    expect(add.mock.calls.map(([additions]) => (additions[0].args as { overwrite: boolean }).overwrite)).toEqual([false, true])
    expect(add).toHaveBeenLastCalledWith([{ action: 'checkPicture', args: { name: 'title', tolerance: 0.015, overwrite: true } }], '9', null)
  })
})

describe('the entries of a table', () => {
  const COLUMNS = ['Name', 'Age']
  const PEOPLE = [['Alice', '42'], ['Bob', '7']]
  const cells = (): Item[] =>
    PEOPLE.flatMap((texts, row) =>
      texts.map((text, column) => ({ text, row, column, parent: '', below: `${row}:0`, path: texts[0], checked: null, selected: false, enabled: true, children: 0, value: null })),
    )
  async function show() {
    const items = vi.spyOn(api, 'items').mockImplementation(async () => ({ row_count: PEOPLE.length, column_count: 2, columns: COLUMNS, items: cells() }))
    const add = vi.spyOn(api, 'addToRecording').mockResolvedValue({ seqs: [10] })
    await choose('QTableWidget', 'peopleTable', [property('rowCount', 2)])
    render(PropertyPanel)
    await userEvent.click(screen.getByRole('tab', { name: 'Entries' }))
    await screen.findByRole('gridcell', { name: 'Bob' })
    return { items, add }
  }

  it('are checked one by one, as a whole, and by columns', async () => {
    const { add } = await show()
    expect(screen.getByRole('button', { name: 'Check cell' })).toBeDisabled()
    await userEvent.click(screen.getByRole('gridcell', { name: 'Alice' }))
    await userEvent.keyboard('{ArrowDown}{ArrowRight}{F7}')
    expect(add).toHaveBeenLastCalledWith([{ action: 'checkCell', args: { row: 'Bob', column: 'Age', expected: '7', number: 1 } }], '9', null)
    await userEvent.click(screen.getByRole('button', { name: 'Check table' }))
    expect(add).toHaveBeenLastCalledWith([{ action: 'checkTable', args: {} }], '9', null)
    await userEvent.click(screen.getByRole('button', { name: 'Age' }))
    await userEvent.click(screen.getByRole('button', { name: 'Check 1 column' }))
    expect(add).toHaveBeenLastCalledWith([{ action: 'checkTable', args: { columns: ['Age'] } }], '9', null)
  })

  it('are read again on request only', async () => {
    const { items } = await show()
    expect(items).toHaveBeenCalledOnce()
    PEOPLE.push(['Eve', '30'])
    await userEvent.click(screen.getByRole('button', { name: 'Read the entries again' }))
    expect(await screen.findByRole('gridcell', { name: 'Eve' })).toBeInTheDocument()
    PEOPLE.pop()
    await userEvent.click(screen.getByRole('checkbox', { name: 'Follow' }))
    await waitFor(() => expect(screen.queryByRole('gridcell', { name: 'Eve' })).toBeNull())
  })

  it('are only where there can be some, and say why there are none', async () => {
    await choose('QLabel', 'title')
    render(PropertyPanel)
    expect(screen.queryByRole('tab', { name: 'Entries' })).toBeNull()
    vi.spyOn(api, 'items').mockRejectedValue(new api.ApiError(404, 'This object has no entries.'))
    await choose('QComboBox', 'roleCombo')
    await userEvent.click(await screen.findByRole('tab', { name: 'Entries' }))
    expect(await screen.findByText('This object has no entries.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Check all' })).toBeDisabled()
  })
})
