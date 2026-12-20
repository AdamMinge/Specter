import { render, screen, waitFor, within } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '../lib/api'
import { files } from '../lib/files.svelte'
import { live } from '../lib/live.svelte'
import { nameChanges } from '../lib/nameChanges.svelte'
import { selection } from '../lib/selection.svelte'
import type { Entry, NameEntry, NamesSearch, Outcome, RecEvent, Recorder, Run, RunDetail, Script, Suite } from '../lib/types'
import { ui } from '../lib/ui.svelte'
import NamesPanel from './NamesPanel.svelte'
import RecorderPanel from './RecorderPanel.svelte'
import ResultsPanel from './ResultsPanel.svelte'
import TestsPanel from './TestsPanel.svelte'

const suite: Suite = {
  path: '/suite', name: 'suite', tests: ['test_a', 'test_b', 'test_c'],
  files: ['names.py', 'test_a.py', 'test_b.py', 'test_c.py'].map((name) => ({ name, version: '1' })),
  infos: {}, settings: { timeout: 600, retries: 0, keep_runs: 50 },
  app: { path: '/shop', args: '', subprocess: '', folder: '', environment: {}, start_timeout: 30, close_timeout: 5, restart: true }, app_path: '/shop', app_folder: '', problem: '',
}
const connect = (on = true) =>
  live.apply({
    type: 'connection',
    connection: on
      ? { state: 'connected', app: { pid: 7, name: 'shop', path: '/shop', port: 5010, host: '127.0.0.1', launched: true, elsewhere: false }, message: '' }
      : { state: 'idle', app: null, message: '' },
  })
const script = (more: Partial<Script>) =>
  live.apply({
    type: 'script',
    script: { state: 'idle', name: '', file: '', line: null, stack: [], reason: '', outcome: '', message: '', problem: '', failures: [], ...more },
  })

beforeEach(() => {
  vi.restoreAllMocks()
  for (const name of ['names', 'scriptApi', 'results'] as const) vi.spyOn(api, name).mockResolvedValue([])
  vi.spyOn(api, 'history').mockResolvedValue({})
  vi.spyOn(api, 'recordedScript').mockResolvedValue({ script: '', names: '' })
  connect(false)
  live.apply({ type: 'suite', suite: null })
  live.apply({ type: 'run', run: null })
  script({})
  selection.clear()
  ui.dialog = ui.question = null
  ui.toasts = []
})

describe('RecorderPanel', () => {
  const step = (seq: number, line: string): RecEvent => ({
    seq, t_ms: seq * 100, action: 'click', object: 'a', query: '{}', known: true, args: {}, raw: false, line,
  })
  const IDLE: Recorder = { state: 'stopped', truncated: false, problem: '', count: 3, saved: '', held: 0, undo: '', redo: '', replay: null }
  function show(more: Partial<Recorder> = {}) {
    live.apply({ type: 'recorder_events', start: 0, events: [step(4, 'm.click(names.a)'), step(5, 'm.checkExists(names.b)'), step(9, 'm.click(names.c)')] })
    live.apply({ type: 'recorder', recorder: { ...IDLE, ...more } })
    connect()
    render(RecorderPanel)
  }

  it('says that a replay passed', () => {
    show({ replay: { outcome: 'passed', message: '', step: 9, failures: [] } })
    expect(screen.getByRole('status')).toHaveTextContent('The replay passed')
    expect(screen.queryByRole('option', { name: /failed/i })).toBeNull()
  })

  it('names the steps at which a replay failed, with what was expected', async () => {
    show({
      replay: {
        outcome: 'failed', message: '2 checks failed', step: 9,
        failures: [
          { seq: 5, text: 'b does not exist', detail: '', missing: '' },
          { seq: 9, text: 'c.text is not 1', detail: 'expected: 1\nactual:   2', missing: '' },
        ],
      },
    })
    const said = screen.getByRole('alert')
    expect(said).toHaveTextContent('The replay failed at 2 steps')
    expect(said).toHaveTextContent('actual: 2')
    expect(screen.getAllByRole('option', { name: /failed/i })).toHaveLength(2)
    await userEvent.click(within(said).getByRole('button', { name: /Step 3/ }))
    expect(ui.step).toBe(9)
    await userEvent.click(within(said).getByRole('button', { name: 'Dismiss' }))
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getAllByRole('option', { name: /failed/i })).toHaveLength(2)
  })

  it('shows how far a replay is, and can stop it', async () => {
    const control = vi.spyOn(api, 'control').mockResolvedValue(undefined)
    script({ state: 'running', name: 'Recording', file: '<recording>' })
    show({ replay: { outcome: '', message: '', step: 5, failures: [] } })
    expect(screen.getByRole('status')).toHaveTextContent('step 2 of 3')
    await userEvent.click(screen.getByRole('button', { name: 'Stop' }))
    expect(control).toHaveBeenCalledWith('stop')
  })

  it('offers to undo what was done, in words', async () => {
    const undo = vi.spyOn(api, 'undoRecording').mockResolvedValue(undefined)
    const redo = vi.spyOn(api, 'redoRecording').mockResolvedValue(undefined)
    show({ undo: 'remove the step' })
    await userEvent.click(screen.getByRole('button', { name: 'Undo: remove the step' }))
    expect(undo).toHaveBeenCalledOnce()
    expect(screen.getByRole('button', { name: 'Redo' })).toBeDisabled()
    live.apply({ type: 'recorder', recorder: { ...IDLE, redo: 'rename a' } })
    await userEvent.click(await screen.findByRole('button', { name: 'Redo: rename a' }))
    expect(redo).toHaveBeenCalledOnce()
  })

  it('removes one step for every press of the key, however fast', async () => {
    const remove = vi.spyOn(api, 'removeFromRecording').mockReturnValue(new Promise(() => {})) // not answered yet
    show()
    ui.step = 4
    screen.getByRole('listbox').focus()
    await userEvent.keyboard('{Delete}{Delete}')
    expect(remove.mock.calls).toEqual([[[4]], [[5]]])
  })

  it('goes on to save after a suite was made for it', async () => {
    show()
    await userEvent.click(screen.getByRole('button', { name: 'Save as test…' }))
    expect(ui.dialog).toBe('suite')
    expect(ui.next).toBe('save')
  })
})

describe('ResultsPanel', () => {
  const entry = (kind: string, text: string, detail = ''): Entry => ({
    kind, text, detail, file: '', line: 0, t: 0, image: null, case: '', expected: null, difference: null, picture_name: '', missing: '', attempt: 1,
  })
  const trace = `Traceback (most recent call last):
  File "/suite/test_a.py", line 7, in main
    m.click(names.a)
  File "/opt/specter/module.py", line 388, in _action
    self.perform()
TimeoutError: no`

  async function show(outcomes: Record<string, Outcome>) {
    const test = (name: string, outcome: Outcome) => ({ name, outcome, message: '', file: '', line: 0, started: 1, duration: 1, attempts: 1, notes: [] })
    const tests = Object.entries(outcomes).map(([name, outcome]) => test(name, outcome))
    const run: Run = { id: 'r1', state: 'finished', current: null, started: 1, finished: 2, outcome: 'failed', app: 'shop', trace: false, message: '', tests }
    const detail: RunDetail = {
      ...run, counts: { passed: 0, failed: 0, error: 0, stopped: 0, skipped: 0 }, entries: [],
      tests: tests.map((t) => ({ ...t, tags: [], output: '', entries: [entry(t.outcome === 'passed' ? 'pass' : 'error', `${t.name} says`, t.outcome === 'passed' ? '' : trace)] })),
    }
    vi.spyOn(api, 'result').mockResolvedValue(detail)
    live.apply({ type: 'suite', suite })
    live.apply({ type: 'run', run })
    render(ResultsPanel)
    await waitFor(() => expect(api.result).toHaveBeenCalled())
  }
  const shown = () => screen.queryAllByRole('article').map((article) => article.querySelector('.mono')!.textContent)

  it('shows what failed first, and passed tests closed', async () => {
    await show({ test_a: 'failed', test_b: 'passed', test_c: 'error' })
    expect(shown()).toEqual(['test_a', 'test_c'])
    expect(screen.getByRole('radio', { name: 'Failed 2' })).toBeChecked()
    expect(await screen.findByText('test_a says')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('radio', { name: 'Passed 1' }))
    expect(shown()).toEqual(['test_b'])
    expect(screen.queryByText('test_b says')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'test_b' }))
    expect(screen.getByText('test_b says')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('radio', { name: 'All 3' }))
    expect(shown()).toEqual(['test_a', 'test_b', 'test_c'])
  })

  it('shows all of a run in which nothing failed', async () => {
    await show({ test_a: 'passed', test_b: 'passed' })
    expect(shown()).toEqual(['test_a', 'test_b'])
    expect(screen.getByRole('radio', { name: 'All 2' })).toBeChecked()
  })

  it('shows the lines of the suite, and the others on request', async () => {
    await show({ test_a: 'error' })
    const article = await screen.findByRole('article')
    await within(article).findByText(/test_a\.py/)
    expect(article).not.toHaveTextContent('module.py')
    await userEvent.click(within(article).getByRole('button', { name: 'Show the whole traceback' }))
    expect(article).toHaveTextContent('module.py')
  })
})

describe('NamesPanel', () => {
  const names: NameEntry[] = [
    { symbol: 'addButton', query: '{"type":"^QPushButton$"}', line: 1, uses: 2 },
    { symbol: 'nameEdit', query: '{"type":"^QLineEdit$","properties":{"objectName":"nameEdit"}}', line: 2, uses: 1 },
  ]
  async function choose(type: string, name: string) {
    vi.spyOn(api, 'select').mockResolvedValue({ id: '1', type, path: '', name, query: `{"type":"^${type}$"}`, exact: `{"type":"^${type}$"}`, window: '1', properties: [] })
    vi.spyOn(api, 'methods').mockResolvedValue([])
    await selection.select('1')
  }
  const search = (found: Record<string, number>, more: Partial<NamesSearch> = {}) =>
    live.apply({ type: 'names_search', names_search: { looking: false, done: 2, total: 2, found, problem: '', ...more } })
  async function show(found: Record<string, number>) {
    search({}, { done: 0, total: 0 })
    vi.spyOn(api, 'names').mockResolvedValue(names)
    const check = vi.spyOn(api, 'checkNames').mockResolvedValue(undefined)
    const change = vi.spyOn(api, 'changeName').mockResolvedValue(undefined)
    ui.panel = 'recorder'
    live.apply({ type: 'suite', suite })
    connect()
    render(NamesPanel)
    await waitFor(() => expect(api.names).toHaveBeenCalled())
    expect(check).not.toHaveBeenCalled()
    ui.panel = 'names'
    await waitFor(() => expect(check).toHaveBeenCalledExactlyOnceWith(false))
    search(found)
    return change
  }
  const order = () => screen.getAllByRole('row').slice(1).map((row) => row.querySelector('button')!.textContent)

  it('looks for the objects when it is opened, and has the broken ones first', async () => {
    await show({ addButton: 1, nameEdit: 0 })
    await waitFor(() => expect(order()).toEqual(['nameEdit', 'addButton']))
    expect(screen.getByRole('status')).toHaveTextContent('1 query does not find exactly one object now.')
    expect(screen.getByRole('button', { name: 'Use the selected object for nameEdit' })).toHaveTextContent('Use the selected object')
    expect(screen.getByRole('button', { name: 'Use the selected object for nameEdit' })).toBeDisabled()
  })

  it('says in words what each name finds, and filters by the words and by the query', async () => {
    await show({ addButton: 1, nameEdit: 1 })
    const query = within(await screen.findByRole('row', { name: /^nameEdit/ })).getByRole('button', { name: 'QLineEdit “nameEdit”' })
    expect(query).toHaveAttribute('title', expect.stringContaining(names[1].query))
    const filter = screen.getByRole('searchbox', { name: 'Filter the object map' })
    await userEvent.type(filter, 'edit “name')
    expect(order()).toEqual(['nameEdit'])
    await userEvent.clear(filter)
    await userEvent.type(filter, '"type":"^qpush')
    expect(order()).toEqual(['addButton'])
  })

  it('keeps the focus at a name that was typed anew', async () => {
    await show({ addButton: 1, nameEdit: 1 })
    const rename = vi.mocked(api.changeName).mockImplementation(async () => {
      vi.spyOn(api, 'names').mockResolvedValue([{ ...names[0], symbol: 'plusButton' }, names[1]])
      live.apply({ type: 'suite', suite: { ...suite } })
    })
    ;(await screen.findByRole('button', { name: 'addButton' })).focus()
    await userEvent.keyboard('{Enter}{Escape}')
    await waitFor(() => expect(screen.getByRole('button', { name: 'addButton' })).toHaveFocus())
    await userEvent.keyboard('{Enter}plusButton{Enter}')
    expect(rename).toHaveBeenCalledExactlyOnceWith('addButton', { rename: 'plusButton' })
    await waitFor(() => expect(screen.getByRole('button', { name: 'plusButton' })).toHaveFocus())
    await userEvent.keyboard('{ArrowDown}')
    expect(screen.getByRole('button', { name: 'nameEdit' })).toHaveFocus()
    await nameChanges.undo() // it would be there for the next test
  })

  it('tells how far it is, leaves the rows in their place meanwhile, and can be stopped', async () => {
    await show({})
    search({}, { looking: true, done: 0 })
    expect(await screen.findByRole('progressbar', { name: 'Looking for the names' })).toHaveAttribute('max', '2')
    search({ nameEdit: 0 }, { looking: true, done: 1 })
    expect(await screen.findByText('1 of 2, 1 not as they should be')).toBeInTheDocument()
    expect(order()).toEqual(['addButton', 'nameEdit'])
    expect(screen.getByRole('row', { name: /^nameEdit/ })).toHaveTextContent('Not there')
    const stop = vi.spyOn(api, 'stopCheckingNames').mockResolvedValue(undefined)
    await userEvent.click(screen.getByRole('button', { name: 'Stop' }))
    expect(stop).toHaveBeenCalledOnce()
    search({ nameEdit: 0 }, { done: 1 })
    expect(await screen.findByRole('status')).toHaveTextContent(/Looked for 1 of 2 names. 1 query does not find/)
    expect(order()).toEqual(['nameEdit', 'addButton'])
    const check = vi.mocked(api.checkNames)
    await userEvent.click(screen.getByRole('button', { name: 'Find all in the application' }))
    expect(check).toHaveBeenLastCalledWith(true)
  })

  it('asks before a name stands for another kind of object', async () => {
    const change = await show({ addButton: 1, nameEdit: 0 })
    await choose('QPushButton', 'clearButton')
    await userEvent.click(await screen.findByRole('button', { name: 'Use the selected object for nameEdit' }))
    await waitFor(() => expect(ui.question?.message).toContain('QLineEdit'))
    expect(ui.question?.message).toContain('QPushButton')
    ui.question?.answer(false)
    await Promise.resolve()
    expect(change).not.toHaveBeenCalled()
  })

  it('repairs a query of the same kind at once, and can take it back', async () => {
    const change = await show({ addButton: 1, nameEdit: 0 })
    await choose('QLineEdit', 'fullName')
    await userEvent.click(await screen.findByRole('button', { name: 'Use the selected object for nameEdit' }))
    expect(ui.question).toBeNull()
    await waitFor(() => expect(change).toHaveBeenCalledExactlyOnceWith('nameEdit', { query: '{"type":"^QLineEdit$"}' }))
    await waitFor(() => expect(ui.toasts[0]?.action?.label).toBe('Undo'))
    expect(screen.getByRole('button', { name: 'Undo: another query for nameEdit' })).toBeEnabled()
    ui.toasts[0].action!.run()
    await waitFor(() => expect(change).toHaveBeenLastCalledWith('nameEdit', { query: names[1].query }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Undo' })).toBeDisabled())
  })
})

describe('TestsPanel', () => {
  async function show() {
    vi.spyOn(api, 'readFile').mockImplementation(async (name) => ({ name, text: 'one\ntwo\nthree\n', etag: '1' }))
    live.apply({ type: 'suite', suite })
    connect()
    render(TestsPanel)
    await files.open('test_a.py')
  }

  it('runs a test in the open application, or in a fresh one', async () => {
    await show()
    const here = vi.spyOn(api, 'runTest').mockResolvedValue(undefined)
    const fresh = vi.spyOn(api, 'runTests').mockResolvedValue({ id: 'r' })
    await userEvent.click(await screen.findByRole('button', { name: 'Run' }))
    expect(here).toHaveBeenCalledExactlyOnceWith('test_a', false)
    await userEvent.click(screen.getByRole('button', { name: 'Where to run test_a' }))
    await userEvent.click(screen.getByRole('menuitem', { name: /In a fresh application/ }))
    await waitFor(() => expect(fresh).toHaveBeenCalledExactlyOnceWith(['test_a']))
  })

  it('asks for the application when there is none to start', async () => {
    await show()
    live.apply({ type: 'suite', suite: { ...suite, app_path: '' } })
    await userEvent.click(await screen.findByRole('button', { name: 'Where to run test_a' }))
    await userEvent.click(screen.getByRole('menuitem', { name: /In a fresh application/ }))
    expect(ui.dialog).toBe('app')
  })

  it('leads to the line that failed', async () => {
    await show()
    script({
      name: 'test_a', file: 'test_a.py', outcome: 'failed', message: '1 check failed',
      failures: [{ file: 'test_a.py', line: 2, text: 'two is wrong', detail: 'expected: 2\nactual:   3', missing: '' }],
    })
    await waitFor(() => expect(document.querySelector('.cm-line.cm-failed')).toHaveTextContent('two'))
    expect(document.querySelector('.cm-failure')).toHaveTextContent('two is wrong')
    expect(screen.getByRole('status')).toHaveTextContent('1 check failed')
    await userEvent.click(within(screen.getByRole('status')).getByRole('button', { name: /line 2/ }))
    expect(files.jump).toMatchObject({ file: 'test_a.py', line: 2 })
  })
})
