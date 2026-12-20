import { render, screen, waitFor, within } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, type MockInstance, vi } from 'vitest'
import * as api from '../lib/api'
import { debug } from '../lib/debug.svelte'
import { files } from '../lib/files.svelte'
import { live } from '../lib/live.svelte'
import { search } from '../lib/search.svelte'
import { results } from '../lib/results.svelte'
import type { Evaluated, Finding, Outcome, PastRun, Script, Suite } from '../lib/types'
import { ui } from '../lib/ui.svelte'
import DifferenceDialog from './dialogs/DifferenceDialog.svelte'
import SuiteAppDialog from './dialogs/SuiteAppDialog.svelte'
import TestsPanel from './TestsPanel.svelte'

// The parts of the Tests panel: warnings, the debugger, the files.
const suite: Suite = {
  path: '/suite', name: 'suite', tests: ['test_a', 'test_b', 'test_c'],
  files: ['names.py', 'test_a.py', 'test_b.py', 'test_c.py'].map((name) => ({ name, version: '1' })),
  infos: { test_a: { readable: true, tags: ['smoke'], skip: null, problems: [] }, test_b: { readable: true, tags: ['smoke', 'slow'], skip: 'needs a printer', problems: ['TAGS was not read'] } },
  settings: { timeout: 600, retries: 0, keep_runs: 50 },
  app: { path: '/shop', args: '', subprocess: '', folder: '', environment: {}, start_timeout: 30, close_timeout: 5, restart: true }, app_path: '/shop', app_folder: '', problem: '',
}
const script = (more: Partial<Script>) =>
  live.apply({
    type: 'script',
    script: { state: 'idle', name: 'test_a', file: '', line: null, stack: [], reason: '', outcome: '', message: '', problem: '', failures: [], ...more },
  })
const is = (text: string, more: Partial<Evaluated> = {}): Evaluated => ({ ok: true, text, type: 'int', plain: null, ...more })
const pause = (more: Partial<Script> = {}) =>
  script({
    state: 'paused', file: 'test_a.py', line: 2, reason: 'breakpoint',
    stack: [{ file: 'test_a.py', line: 2, function: 'main', variables: [{ name: 'text', type: 'str', value: "'one\\ntw...'" }, { name: '.0', type: 'range', value: 'x' }] }],
    ...more,
  })

let check: MockInstance<typeof api.checkFile>
beforeEach(() => {
  vi.restoreAllMocks()
  for (const name of ['names', 'scriptApi'] as const) vi.spyOn(api, name).mockResolvedValue([])
  vi.spyOn(api, 'readFile').mockImplementation(async (name) => ({ name, text: 'one\ntwo\nthree\n', etag: '1' }))
  check = vi.spyOn(api, 'checkFile').mockResolvedValue([])
  for (const name of files.dirty) files.forget(name) // it would wait for this suite
  live.apply({ type: 'suite', suite: null })
  live.apply({ type: 'breakpoints', breakpoints: {} })
  script({})
  debug.open = false
  debug.clearAnswers()
  for (const watch of debug.watches) debug.unwatch(watch)
  search.open = false
  results.clear()
  ui.question = null
  live.apply({ type: 'suite', suite })
})
async function show() {
  render(TestsPanel)
  await files.open('test_a.py')
}

it('shows a test whose file says the same tag twice', async () => {
  live.apply({ type: 'suite', suite: { ...suite, infos: { test_a: { readable: true, tags: ['smoke', 'smoke'], skip: null, problems: [] } } } })
  render(TestsPanel)
  expect(await screen.findByRole('button', { name: 'test_c.py' })).toBeVisible()
  expect(screen.getAllByRole('button', { name: '#smoke' })).toHaveLength(1)
})

describe('warnings', () => {
  const finding: Finding = { line: 2, column: 0, end_line: 2, end_column: 3, message: 'two is wrong', proposal: '' }

  it('are counted beside the name of the file, and lead to the first', async () => {
    check.mockImplementation(async (file) => (file === 'test_a.py' ? [finding, { ...finding, line: 3, end_line: 3 }] : []))
    await show()
    await userEvent.click(await screen.findByRole('button', { name: '2 warnings in test_a.py' }))
    expect(document.querySelector('.cm-note')).toHaveTextContent('two is wrong')
    expect(document.querySelectorAll('.cm-finding')).toHaveLength(2)
    await files.open('test_c.py')
    await waitFor(() => expect(check).toHaveBeenLastCalledWith('test_c.py', 'one\ntwo\nthree\n', {}))
    await waitFor(() => expect(screen.queryByRole('button', { name: /warning/ })).toBeNull())
  })

  it('are looked for when one has stopped typing, with what is not saved elsewhere', async () => {
    await show()
    await waitFor(() => expect(check).toHaveBeenCalledOnce())
    files.edit('test_a.py', 'o')
    await Promise.resolve()
    files.edit('test_a.py', 'on')
    expect(check).toHaveBeenCalledOnce()
    await waitFor(() => expect(check).toHaveBeenCalledTimes(2))
    expect(check).toHaveBeenLastCalledWith('test_a.py', 'on', {})
    await files.open('names.py')
    await waitFor(() => expect(check).toHaveBeenLastCalledWith('names.py', 'one\ntwo\nthree\n', { 'test_a.py': 'on' }))
  })

  it('say nothing when they cannot be had', async () => {
    check.mockRejectedValue(new api.ApiError(500, 'no'))
    ui.toasts = []
    await show()
    await waitFor(() => expect(check).toHaveBeenCalled())
    expect(ui.toasts).toEqual([])
  })
})

it('a file that was changed by another program says so above its text', async () => {
  await show()
  files.edit('test_a.py', 'mine\nthree\n')
  vi.mocked(api.readFile).mockImplementation(async (name) => ({ name, text: 'theirs\nthree\n', etag: '2' }))
  live.apply({ type: 'suite', suite: { ...suite, files: suite.files.map((file) => ({ ...file, version: '2' })) } })
  expect(await screen.findByRole('alert')).toHaveTextContent('test_a.py was changed by another program')
  expect(screen.getByRole('img', { name: 'Not saved, and changed by another program' })).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Show what differs' }))
  const { unmount } = render(DifferenceDialog, { conflict: ui.conflict! })
  const lines = within(screen.getByRole('group', { name: 'What differs' }))
  expect(lines.getByText('theirs').parentElement).toHaveTextContent('On the disk: theirs')
  expect(lines.getByText('mine').parentElement).toHaveTextContent('In the editor: mine')
  await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Keep mine' }))
  unmount()
  await waitFor(() => expect(screen.queryByText(/was changed by another program/)).toBeNull())
  expect(files.buffer?.text).toBe('mine\nthree\n')
  files.forget('test_a.py')
})

describe('the debugger', () => {
  const pane = () => screen.getByRole('group', { name: 'Debugger' })

  it('is there while a script is paused, and stays for the moment of a step', async () => {
    const control = vi.spyOn(api, 'control').mockResolvedValue(undefined)
    await show()
    expect(screen.queryByRole('group', { name: 'Debugger' })).toBeNull()
    pause()
    const over = await screen.findByRole('button', { name: 'Step over' })
    const before = pane()
    await userEvent.click(over)
    expect(control).toHaveBeenCalledExactlyOnceWith('next')
    script({ state: 'running' })
    await Promise.resolve()
    expect([pane(), screen.getByRole('button', { name: 'Step over' })]).toEqual([before, over])
    expect(screen.getByText(/is paused at a breakpoint/)).toBeInTheDocument()
    await userEvent.click(over) // it does not listen yet
    expect(control).toHaveBeenCalledOnce()
    await waitFor(() => expect(screen.getByText('test_a is running')).toBeInTheDocument())
    expect(pane()).toBe(before)
    script({ outcome: 'passed' })
    await waitFor(() => expect(screen.queryByRole('group', { name: 'Debugger' })).toBeNull())
  })

  it('says why a condition could not be told', async () => {
    await show()
    pause({ problem: 'The condition nobody cannot be answered here.' })
    expect(await within(await screen.findByRole('group', { name: 'Debugger' })).findByRole('alert')).toHaveTextContent('The condition nobody')
  })

  it('shows a long text as it reads', async () => {
    const evaluate = vi.spyOn(api, 'evaluate').mockResolvedValue(is("'one\\ntwo'", { type: 'str', plain: 'one\ntwo' }))
    await show()
    pause()
    await userEvent.click(await screen.findByRole('button', { name: /^text / }))
    await waitFor(() => expect(pane().querySelector('pre')?.textContent).toBe('one\ntwo'))
    expect(evaluate).toHaveBeenCalledExactlyOnceWith('text', 0)
    await userEvent.click(screen.getByRole('button', { name: /^\.0 / })) // which is no expression
    expect(evaluate).toHaveBeenCalledOnce()
  })

  it('evaluates, and goes back in what was asked', async () => {
    vi.spyOn(api, 'evaluate').mockImplementation(async (expression) => is(`<${expression}>`))
    await show()
    pause()
    const field = await screen.findByRole('textbox', { name: 'Evaluate an expression' })
    await userEvent.type(field, 'first{Enter}second{Enter}half')
    expect(await screen.findByText('<second>')).toBeInTheDocument()
    await userEvent.type(field, '{ArrowUp}{ArrowUp}')
    expect(field).toHaveValue('first')
    await userEvent.type(field, '{ArrowDown}{ArrowDown}')
    expect(field).toHaveValue('half')
    await userEvent.click(screen.getByRole('button', { name: 'Watch first' }))
    expect(debug.watches).toEqual(['first'])
    const watch = within(pane()).getByRole('region', { name: 'Watch' })
    expect(await within(watch).findByText('<first>')).toBeInTheDocument()
    await userEvent.click(within(watch).getByRole('button', { name: 'Watch an expression' }))
    await userEvent.keyboard('len(rows){Enter}')
    expect(debug.watches).toEqual(['first', 'len(rows)'])
  })

  it('keeps what is typed when there is nothing to ask yet', async () => {
    const say = vi.spyOn(ui, 'say')
    await show()
    await userEvent.click(screen.getByRole('button', { name: 'Debugger' }))
    const field = screen.getByRole('textbox', { name: 'Evaluate an expression' })
    await userEvent.type(field, 'len(rows){Enter}')
    expect(field).toHaveValue('len(rows)')
    expect(say).toHaveBeenCalledWith('There are values only while a test is paused.', 'info')
  })

  it('lists the breakpoints, also when nothing runs', async () => {
    const set = vi.spyOn(api, 'setBreakpoints').mockResolvedValue(undefined)
    const point = { line: 2, condition: '', at: 2, error: '' }
    live.apply({ type: 'breakpoints', breakpoints: { 'test_b.py': [point, { line: 9, condition: 'x ==', at: 9, error: 'It is not an expression.' }] } })
    await show()
    await userEvent.click(screen.getByRole('button', { name: 'Debugger' }))
    const list = within(pane()).getByRole('region', { name: /^Breakpoints/ })
    expect(within(list).getAllByRole('listitem').map((item) => item.textContent!.trim().replace(/\s+/g, ' '))).toEqual(['test_b.py:2', 'test_b.py:9 when x == It is not an expression.'])
    await userEvent.click(within(list).getByRole('button', { name: 'Condition of test_b.py:2' }))
    await userEvent.type(screen.getByRole('textbox', { name: /Stop only when/ }), 'i == 3{Enter}')
    expect(set).toHaveBeenLastCalledWith('test_b.py', [{ line: 9, condition: 'x ==' }, { line: 2, condition: 'i == 3' }], undefined)
    await userEvent.click(within(list).getByRole('button', { name: 'Remove test_b.py:9' }))
    expect(set).toHaveBeenLastCalledWith('test_b.py', [{ line: 2, condition: '' }], undefined)
    await userEvent.click(within(list).getByRole('button', { name: /^test_b\.py:2/ }))
    await waitFor(() => expect(files.jump).toMatchObject({ file: 'test_b.py', line: 2 }))
  })
})

describe('an object that was not found', () => {
  it('is mended from the bar and from the line, and the test runs again as it ran', async () => {
    const again = vi.spyOn(api, 'runTest').mockResolvedValue(undefined as never)
    await show()
    script({ outcome: 'error', message: 'not found', failures: [{ file: 'test_a.py', line: 2, text: 'not found', detail: '', missing: '{"type":"^X$"}' }] })
    const buttons = await waitFor(() => {
      const found = screen.getAllByRole('button', { name: 'Fix this object…' })
      expect(found).toHaveLength(2)
      return found
    })
    for (const [i, button] of buttons.entries()) {
      ui.repair = null
      await userEvent.click(button)
      expect(ui.repair).toBe('{"type":"^X$"}')
      ui.repairFor.again!()
      await waitFor(() => expect(again).toHaveBeenCalledTimes(i + 1))
      expect(again).toHaveBeenLastCalledWith('test_a', false)
    }
    ui.repair = null
  })
})

describe('the files', () => {
  const row = (name: string) => within(screen.getByRole('list', { name: 'Files of the suite' })).getAllByRole('listitem').find((item) => item.textContent!.includes(name))!

  it('are filtered, and what is shown or chosen can be run', async () => {
    const run = vi.spyOn(api, 'runTests').mockResolvedValue({ id: 'r' })
    await show()
    const filter = screen.getByRole('searchbox', { name: /^Filter/ })
    await userEvent.type(filter, '#smoke')
    await userEvent.click(screen.getByRole('button', { name: 'Run the 2 tests shown' }))
    await waitFor(() => expect(run).toHaveBeenLastCalledWith(['test_a', 'test_b']))
    await userEvent.clear(filter)
    const user = userEvent.setup()
    await user.click(screen.getByRole('checkbox', { name: 'Choose test_a' }))
    await user.keyboard('{Shift>}')
    await user.click(screen.getByRole('checkbox', { name: 'Choose test_c' }))
    await user.keyboard('{/Shift}')
    await user.click(screen.getByRole('checkbox', { name: 'Choose test_b' }))
    await user.click(screen.getByRole('button', { name: 'Run 2 chosen tests' }))
    await waitFor(() => expect(run).toHaveBeenLastCalledWith(['test_a', 'test_c']))
    await user.click(screen.getByRole('button', { name: 'Choose none' }))
    expect(screen.queryByRole('button', { name: /^Run (all|the|\d)/ })).toBeNull() // all of them run from the top of the window
  })

  it('tell how each test ended the last time, whichever run it was in', async () => {
    vi.spyOn(api, 'results').mockResolvedValue([])
    const past = (run: string, outcome: Outcome, message = ''): PastRun => ({ run, started: 5, outcome, duration: 1, attempts: 1, message })
    vi.spyOn(api, 'history').mockResolvedValue({ test_a: [past('r2', 'passed'), past('r1', 'failed')], test_b: [past('r1', 'failed', 'No button')] })
    await results.load()
    await show()
    const file = (name: string) => within(row(name)).getByRole('button', { name })
    expect(file('test_a.py')).toHaveAccessibleDescription(/^test_a\.py\s+Passed, /)
    expect(file('test_b.py')).toHaveAccessibleDescription(/Failed, .*: No button/)
    expect(file('test_c.py')).toHaveAccessibleDescription(/It was not run yet/)
    expect(file('names.py')).not.toHaveAccessibleDescription(/run/)
    live.apply({ type: 'suite', suite: { ...suite, files: suite.files.map((one) => ({ ...one, version: '9000000000' })) } })
    await waitFor(() => expect(file('test_b.py')).toHaveAccessibleDescription(/changed after that/))
    await userEvent.click(within(row('test_b.py')).getByRole('button', { name: 'More for test_b' }))
    await userEvent.click(screen.getByRole('menuitem', { name: 'Show its last result' }))
    expect([ui.panel, results.wanted]).toEqual(['results', { run: 'r1', test: 'test_b' }])
  })

  it('have a button beside every test that runs it, and stops it', async () => {
    const run = vi.spyOn(api, 'runTest').mockResolvedValue(undefined)
    const control = vi.spyOn(api, 'control').mockResolvedValue(undefined)
    const stop = vi.spyOn(api, 'stopTests').mockResolvedValue(undefined)
    await show()
    expect(within(row('names.py')).queryByRole('button', { name: /^Run/ })).toBeNull()
    const go = within(row('test_c.py')).getByRole('button', { name: 'Run test_c.py' })
    await userEvent.click(go)
    expect(run).toHaveBeenCalledExactlyOnceWith('test_c', false)
    expect(files.current).toBe('test_a.py')
    script({ state: 'running', name: 'test_c' })
    await userEvent.click(await within(row('test_c.py')).findByRole('button', { name: 'Stop test_c.py' }))
    expect(control).toHaveBeenCalledExactlyOnceWith('stop')
    expect(within(row('test_a.py')).getByRole('button', { name: 'Run test_a.py' })).toBeDisabled()
    script({ name: 'test_c', outcome: 'passed' })
    live.apply({ type: 'run', run: { id: 'r1', state: 'running', current: 'test_b', started: 1, finished: 0, outcome: '', app: '', trace: false, message: '', tests: [] } })
    await userEvent.click(await within(row('test_b.py')).findByRole('button', { name: 'Stop test_b.py' }))
    expect(stop).toHaveBeenCalledOnce()
    live.apply({ type: 'run', run: null })
  })

  it('say what their tests say about themselves', async () => {
    await show()
    expect(row('test_b.py')).toHaveTextContent(/skipped\s*#smoke\s*#slow/)
    expect(within(row('test_b.py')).getByRole('img', { name: 'TAGS was not read' })).toBeInTheDocument()
    expect(row('test_c.py')).not.toHaveTextContent('skipped')
  })

  it('are renamed and deleted from their menu, or with a key', async () => {
    const rename = vi.spyOn(api, 'renameTest').mockRejectedValueOnce(new api.ApiError(409, 'test_c is already in the suite.', 'exists')).mockResolvedValue({ test: 'test_d' })
    const remove = vi.spyOn(api, 'deleteTest').mockResolvedValue(undefined)
    await show()
    await userEvent.click(within(row('test_a.py')).getByRole('button', { name: 'More for test_a' }))
    await userEvent.click(screen.getByRole('menuitem', { name: /Rename/ }))
    await userEvent.keyboard('{Control>}a{/Control}c{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent('test_c is already in the suite.')
    await userEvent.keyboard('{Control>}a{/Control}d{Enter}')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(rename).toHaveBeenLastCalledWith('test_a', 'test_d')
    expect(files.current).toBe('test_d.py')
    await userEvent.pointer({ keys: '[MouseRight]', target: row('test_b.py') })
    expect(await screen.findByRole('menu', { name: 'More for test_b' })).toBeInTheDocument()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).toBeNull()
    within(row('test_b.py')).getByRole('button', { name: 'test_b.py' }).focus()
    await userEvent.keyboard('{Delete}')
    await waitFor(() => expect(ui.question?.title).toBe('Delete test_b?'))
    ui.question?.answer(true)
    await waitFor(() => expect(remove).toHaveBeenCalledExactlyOnceWith('test_b'))
  })

  it('take a name as one types it, and say at once what it cannot have', async () => {
    const copy = vi.spyOn(api, 'copyTest').mockResolvedValue({ test: 'test_log_in' })
    vi.spyOn(api, 'readFile').mockResolvedValue({ name: 'test_log_in.py', text: 'one', etag: '1' })
    await show()
    await userEvent.click(within(row('test_a.py')).getByRole('button', { name: 'More for test_a' }))
    await userEvent.click(screen.getByRole('menuitem', { name: /Duplicate/ }))
    const name = screen.getByRole('textbox', { name: /^Name/ })
    await userEvent.clear(name)
    await userEvent.type(name, 'log: in')
    expect(name).toBeInvalid()
    expect(name).toHaveAccessibleDescription(/cannot have “:”/)
    expect(screen.getByRole('button', { name: 'Duplicate' })).toBeDisabled()
    await userEvent.clear(name)
    await userEvent.type(name, 'log in{Enter}')
    expect(copy).toHaveBeenCalledExactlyOnceWith('test_a', 'test_log_in')
  })

  it('give their place to a search in all of them', async () => {
    vi.spyOn(api, 'search').mockResolvedValue({ found: [{ file: 'test_b.py', line: 2, column: 0, text: 'two' }], more: false })
    await show()
    await userEvent.click(screen.getByRole('button', { name: 'Find in all files' }))
    await waitFor(() => expect(screen.getByRole('searchbox', { name: 'Text to find in all files' })).toHaveFocus())
    await userEvent.keyboard('two')
    expect(await screen.findByText('1 line in 1 file')).toBeInTheDocument()
    await userEvent.keyboard('{ArrowDown}{Enter}')
    await waitFor(() => expect(files.jump).toMatchObject({ file: 'test_b.py', line: 2, word: { column: 0, length: 3 } }))
    await userEvent.click(screen.getByRole('button', { name: 'Back to the files' }))
    expect(screen.getByRole('list', { name: 'Files of the suite' })).toBeVisible()
  })
})

describe('the settings of the suite', () => {
  it('are saved together, and a field without a number stays as it was', async () => {
    const runs = vi.spyOn(api, 'saveRunSettings').mockResolvedValue(undefined)
    const app = vi.spyOn(api, 'setSuiteApp').mockResolvedValue(undefined)
    ui.dialog = 'app'
    render(SuiteAppDialog)
    const field = (name: RegExp) => screen.getByRole('spinbutton', { name })
    await userEvent.clear(field(/Time for one test/))
    await userEvent.clear(field(/Try again/))
    await userEvent.type(field(/Try again/), '2{Enter}')
    await waitFor(() => expect(ui.dialog).toBeNull())
    expect(runs).toHaveBeenCalledExactlyOnceWith({ timeout: 600, retries: 2, keep_runs: 50 })
    expect(app).toHaveBeenCalledExactlyOnceWith(suite.app)
  })
})
