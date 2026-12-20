import { render, screen, waitFor, within } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '../../lib/api'
import { live } from '../../lib/live.svelte'
import { repairs } from '../../lib/repairs.svelte'
import { results } from '../../lib/results.svelte'
import { runChoices } from '../../lib/runChoices.svelte'
import type { Entry, Outcome, PastRun, Run, RunDetail, RunSummary, Suite, TestDetail } from '../../lib/types'
import { ui } from '../../lib/ui.svelte'
import ResultsPanel from '../ResultsPanel.svelte'
import RunMenu from '../RunMenu.svelte'
import TagsDialog from '../dialogs/TagsDialog.svelte'
import Timeline from './Timeline.svelte'

const suite: Suite = {
  path: '/suite', name: 'suite', tests: ['test_a', 'test_b', 'test_c'], files: [{ name: 'names.py', version: '1' }],
  infos: {
    test_a: { readable: true, tags: ['smoke'], skip: null, problems: [] }, test_b: { readable: true, tags: ['smoke', 'slow'], skip: null, problems: [] },
    test_c: { readable: true, tags: [], skip: null, problems: [] },
  },
  settings: { timeout: 600, retries: 0, keep_runs: 50 }, app: { path: '/shop', args: '', subprocess: '', folder: '', environment: {}, start_timeout: 30, close_timeout: 5, restart: true }, app_path: '/shop', app_folder: '', problem: '',
}
const entry = (kind: string, text: string, more: Partial<Entry> = {}): Entry => ({
  kind, text, detail: '', file: '', line: 0, t: 0, image: null, case: '', expected: null, difference: null, picture_name: '', missing: '', attempt: 1, ...more,
})
const test = (name: string, outcome: '' | Outcome, more: Partial<TestDetail> = {}): TestDetail => ({
  name, outcome, message: '', file: '', line: 0, started: 1, duration: 1, attempts: 1, notes: [], tags: [], output: '', entries: [], ...more,
})
const counts = (tests: TestDetail[]) => {
  const found = { passed: 0, failed: 0, error: 0, stopped: 0, skipped: 0 }
  for (const { outcome } of tests) if (outcome) found[outcome]++
  return found
}
const detail = (id: string, tests: TestDetail[], more: Partial<RunDetail> = {}): RunDetail => ({
  id, started: 1, finished: 2, state: 'finished', app: 'shop', outcome: 'failed', counts: counts(tests), trace: false, message: '', entries: [], tests, ...more,
})
const past = (run: string, outcome: Outcome, more: Partial<PastRun> = {}): PastRun => ({ run, started: 1, outcome, duration: 1, attempts: 1, message: '', ...more })

const runTests = () => vi.spyOn(api, 'runTests').mockResolvedValue({ id: 'new' })

beforeEach(() => {
  vi.restoreAllMocks()
  vi.spyOn(api, 'keep').mockResolvedValue(undefined)
  live.apply({ type: 'suite', suite })
  live.apply({ type: 'run', run: null })
  results.clear()
  ui.question = ui.timeline = ui.picture = ui.repair = ui.dialog = null
  ui.toasts = []
  runChoices.trace = runChoices.renew = false
  runChoices.retries = null
})

async function show(runs: RunDetail[], history: Record<string, PastRun[]> = {}) {
  const summaries: RunSummary[] = runs.map(({ entries: _entries, tests, ...run }) => ({ ...run, tests: tests.map((one) => one.name) }))
  vi.spyOn(api, 'results').mockResolvedValue(summaries)
  vi.spyOn(api, 'history').mockResolvedValue(history)
  vi.spyOn(api, 'result').mockImplementation(async (id) => runs.find((run) => run.id === id)!)
  await results.load()
  render(ResultsPanel)
  await screen.findAllByRole('article')
}
const row = (name: string) => screen.getAllByRole('article').find((article) => article.id === `result-${name}`)!

describe('the history of a test', () => {
  const runs = [detail('r3', [test('test_a', 'failed')]), detail('r2', [test('test_a', 'passed')], { outcome: 'passed' })]
  const history = { test_a: [past('r3', 'failed'), past('r2', 'passed', { attempts: 1 }), past('r1', 'passed')] }

  it('is marks from the oldest to the newest, and words', async () => {
    await show(runs, history)
    const marks = within(await screen.findByRole('toolbar', { name: 'The last runs of test_a' })).getAllByRole('button')
    expect(marks.map((mark) => mark.getAttribute('aria-label')!.split(',')[0])).toEqual(['Passed', 'Passed', 'Failed'])
    expect(marks[2]).toHaveAttribute('aria-current', 'true')
    expect(row('test_a')).toHaveTextContent('Newly failed')
  })

  it('leads to a run, where the test is open', async () => {
    await show(runs, history)
    const marks = within(await screen.findByRole('toolbar')).getAllByRole('button')
    marks[2].focus()
    await userEvent.keyboard('{ArrowLeft}{Enter}')
    await waitFor(() => expect(within(row('test_a')).getByText('Passed')).toBeInTheDocument())
    expect(screen.getByRole('button', { name: 'test_a' })).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('radio', { name: 'All 1' })).toBeChecked()
    expect(row('test_a')).not.toHaveTextContent('Newly failed')
  })
})

it('shows a test that says the same note twice', async () => {
  const note = 'The picture was renewed'
  await show([detail('r1', [test('test_a', 'failed', { notes: [note, note], entries: [entry('fail', 'No')] })])])
  expect(within(await within(row('test_a')).findByRole('list', { name: 'Notes' })).getAllByText(note)).toHaveLength(2)
})

describe('a run that goes on', () => {
  const going = (...tests: TestDetail[]): Run => ({ id: 'r2', state: 'running', current: null, started: 1, finished: 0, outcome: '', app: 'shop', trace: false, message: '', tests: tests.map(({ entries: _entries, ...told }) => told) })

  it('is read test by test, as they end', async () => {
    const one = vi.spyOn(api, 'testResult').mockImplementation(async (_run, name) => test(name, 'failed', { entries: [entry('fail', `${name} went wrong`)] }))
    const begun = [test('test_a', ''), test('test_b', '')]
    live.apply({ type: 'run', run: going(...begun) })
    await show([detail('r2', begun, { state: 'running', outcome: '' })])
    const whole = vi.mocked(api.result)
    expect(whole).toHaveBeenCalledTimes(1)
    live.apply({ type: 'run', run: going(test('test_a', 'failed'), begun[1]) })
    expect(await within(row('test_a')).findByText('test_a went wrong')).toBeVisible()
    live.apply({ type: 'run', run: going(test('test_a', 'failed'), test('test_b', 'failed')) })
    expect(await within(row('test_b')).findByText('test_b went wrong')).toBeVisible()
    expect(one.mock.calls).toEqual([['r2', 'test_a'], ['r2', 'test_b']])
    expect(whole).toHaveBeenCalledTimes(1)
    live.apply({ type: 'run', run: { ...going(test('test_a', 'failed'), test('test_b', 'failed')), state: 'finished' } })
    await waitFor(() => expect(whole).toHaveBeenCalledTimes(2))
  })

  it('is read also when nothing of it is on the disk at first', async () => {
    const one = vi.spyOn(api, 'testResult').mockImplementation(async (_run, name) => test(name, 'failed', { entries: [entry('fail', `${name} went wrong`)] }))
    live.apply({ type: 'run', run: going(test('test_a', 'failed'), test('test_b', '')) })
    vi.spyOn(api, 'result').mockRejectedValue(new api.ApiError(404, 'There is no such run.'))
    render(ResultsPanel)
    expect(await screen.findByText('test_a went wrong')).toBeVisible()
    expect(one).toHaveBeenCalledOnce()
    expect(screen.queryByText('There is no such run.')).toBeNull()
  })
})

it('what was asked for elsewhere is opened', async () => {
  await show([detail('r2', [test('test_a', 'passed'), test('test_b', 'passed')], { outcome: 'passed' }), detail('r1', [test('test_a', 'failed', { entries: [entry('fail', 'It went wrong')] }), test('test_b', 'passed')])], {
    test_a: [past('r2', 'passed')], test_b: [past('r1', 'passed')],
  })
  results.show('test_a')
  await waitFor(() => expect(screen.getByRole('button', { name: 'test_a' })).toHaveAttribute('aria-expanded', 'true'))
  results.show('test_b')
  await waitFor(() => expect(screen.getByRole('button', { name: 'test_b' })).toHaveAttribute('aria-expanded', 'true'))
  expect(screen.getByRole('button', { name: 'test_a' })).toHaveAttribute('aria-expanded', 'true') // it failed in that run
  expect(results.wanted).toBeNull()
})

it('a run names the tests that are not in it and failed the last time', async () => {
  const again = runTests()
  await show([detail('r2', [test('test_a', 'passed')], { outcome: 'passed' }), detail('r1', [test('test_a', 'failed'), test('test_b', 'failed')])], {
    test_a: [past('r2', 'passed'), past('r1', 'failed')], test_b: [past('r1', 'failed')], test_c: [past('r1', 'passed')],
  })
  const told = (await screen.findByText(/failed the last time/)).closest('p')!
  expect(within(told).getAllByRole('button').map((button) => button.textContent)).toEqual(['test_b', 'Run it'])
  await userEvent.click(within(told).getByRole('button', { name: 'Run it' }))
  expect(again).toHaveBeenCalledWith(['test_b'])
  await userEvent.click(within(told).getByRole('button', { name: 'test_b' }))
  await waitFor(() => expect(row('test_b')).toHaveTextContent('Failed'))
  expect(screen.queryByText(/failed the last time/)).toBeNull()
})

describe('what is told of a run', () => {
  it('has skipped tests with their reason, notes, and tests that did not get their turn', async () => {
    const again = runTests()
    await show([
      detail('r1', [test('test_a', 'passed', { notes: ['Nothing was checked'] }), test('test_b', 'skipped', { message: 'needs a printer' }), test('test_c', 'stopped', { message: 'It did not get its turn.' })], { state: 'interrupted', outcome: 'stopped' }),
    ])
    expect(row('test_a')).toHaveTextContent('Nothing was checked')
    expect(row('test_b')).toHaveTextContent('Skipped')
    expect(row('test_b')).toHaveTextContent('needs a printer')
    expect(screen.getByRole('radio', { name: 'Skipped 1' })).toBeInTheDocument()
    expect(screen.getByText(/This run was cut off/)).toHaveTextContent('One test did not come to an end')
    expect(screen.getByText(/, with shop/)).toHaveTextContent('1 passed, 1 skipped, 1 stopped, 1.0 s, with shop')
    expect(within(screen.getByRole('list', { name: 'Runs' })).getByRole('button')).toHaveTextContent('Cut off, 1 passed, 1 skipped, 1 stopped')
    await userEvent.click(screen.getByRole('button', { name: 'Run 1 test now' }))
    expect(again).toHaveBeenCalledExactlyOnceWith(['test_c'])
  })

  it('has what went wrong outside of the tests', async () => {
    await show([detail('r1', [test('test_a', 'stopped')], { message: 'before_suite failed: no database', entries: [entry('error', 'no database')] })])
    expect(screen.getByRole('alert')).toHaveTextContent('before_suite failed')
    expect(screen.getByRole('button', { name: 'Before and after the tests' })).toHaveAttribute('aria-expanded', 'true')
  })

  it('shows the last attempt, and those before on request', async () => {
    await show([detail('r1', [test('test_a', 'failed', { attempts: 2, entries: [entry('fail', 'the first time'), entry('section', 'Attempt 2 of 2', { attempt: 2 }), entry('fail', 'the second time', { attempt: 2 })] })])])
    expect(screen.getByText('the second time')).toBeInTheDocument()
    expect(screen.queryByText('the first time')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Attempt 1, 1 problem' }))
    expect(screen.getByText('the first time')).toBeInTheDocument()
  })

  it('has the cases in which something failed open', async () => {
    await show([detail('r1', [test('test_a', 'failed', {
      entries: [entry('section', 'Alice', { case: 'Alice' }), entry('pass', 'right', { case: 'Alice' }), entry('section', 'Bob', { case: 'Bob' }), entry('fail', 'wrong', { case: 'Bob' })],
    })])])
    expect(screen.getByRole('region', { name: 'What went wrong: wrong' })).toHaveTextContent('Bob: wrong')
    await userEvent.click(screen.getByRole('button', { name: /^All it reported/ }))
    expect(screen.getAllByText('wrong')).toHaveLength(2)
    expect(screen.queryByText('right')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: /^Alice/ }))
    expect(screen.getByText('right')).toBeInTheDocument()
  })

  it('asks for what the application printed only when one wants it', async () => {
    const output = vi.spyOn(api, 'output').mockResolvedValue({ text: 'hello\n' })
    await show([detail('r1', [test('test_a', 'failed', { output: 'test_a.output.txt' })])])
    expect(output).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'What the application printed' }))
    expect(await screen.findByText('hello')).toBeInTheDocument()
    expect(output).toHaveBeenCalledExactlyOnceWith('r1', 'test_a')
  })
})

describe('what went wrong', () => {
  const went = [
    entry('section', 'Add a person'), entry('pass', 'the form is empty'), entry('step', 'click add'),
    entry('fail', 'statusLabel.text is not "Added"', { detail: 'It is "".', image: '2.png', file: 'test_a.py', line: 7 }),
    entry('error', 'not found', { missing: '{"type":"^X$"}', image: '3.png' }), entry('log', 'the end'),
  ]
  it('is told in one place, with its picture, its line and what helps', async () => {
    await show([detail('r1', [test('test_a', 'failed', { entries: went })])])
    const first = within(screen.getByRole('region', { name: /^What went wrong: statusLabel/ }))
    expect(first.getByText('It is "".')).toBeVisible()
    expect(first.getByText('test_a.py:7')).toBeVisible()
    expect(first.getByRole('img', { name: /^Picture: statusLabel/ })).toHaveAttribute('src', expect.stringContaining('2.png'))
    expect(first.queryByRole('button', { name: 'Fix this object…' })).toBeNull()
    expect(within(screen.getByRole('region', { name: 'What went wrong: not found' })).getByRole('button', { name: 'Fix this object…' })).toBeVisible()
    await userEvent.click(first.getByRole('button', { name: 'Step by step' }))
    expect(ui.timeline).toMatchObject({ test: 'test_a', at: 3 })
  })

  it('is said once: in the row of a closed test, or in its block', async () => {
    await show([detail('r1', [test('test_a', 'failed', { message: 'It went wrong', entries: [entry('fail', 'It went wrong')] })])])
    expect(screen.getAllByText('It went wrong')).toHaveLength(1)
    expect(screen.queryByRole('button', { name: 'Step by step' })).toBeNull() // there is only this one
    await userEvent.click(screen.getByRole('button', { name: 'test_a' }))
    expect(within(row('test_a')).getByText('It went wrong')).toBeVisible()
  })

  it('leaves in the row what no block says', async () => {
    await show([detail('r1', [test('test_a', 'failed', { message: '2 checks failed', entries: [entry('fail', 'one'), entry('fail', 'two')] })])])
    expect(within(row('test_a')).getByText('2 checks failed')).toBeVisible()
  })

  it('stands before all the rest, which one asks for', async () => {
    await show([detail('r1', [test('test_a', 'failed', { entries: went })])])
    expect(screen.queryByText('the form is empty')).toBeNull()
    const all = screen.getByRole('button', { name: 'All it reported, 6 lines' })
    await userEvent.click(all)
    expect(screen.getByText('the form is empty')).toBeVisible()
    expect(screen.queryByText('click add')).toBeNull()
    expect(screen.getAllByRole('button', { name: 'Fix this object…' })).toHaveLength(1) // in its place it is only named
    expect(screen.getAllByRole('img', { name: /^Picture/ })).toHaveLength(2)
    await userEvent.click(all)
    expect(screen.queryByText('the form is empty')).toBeNull()
    await userEvent.click(screen.getByRole('checkbox', { name: 'Steps' }))
    expect(screen.getByText('click add')).toBeVisible()
  })
})

describe('what can be done about a failure', () => {
  it('mends its object, and runs the test again when the map has changed', async () => {
    const again = runTests()
    await show([detail('r1', [test('test_a', 'error', { entries: [entry('error', 'not found', { missing: '{"type":"^X$"}' })] })])])
    await userEvent.click(screen.getByRole('button', { name: 'Fix this object…' }))
    expect(ui.repair).toBe('{"type":"^X$"}')
    ui.repairFor.again!() // "Save and run again" in the dialog
    await waitFor(() => expect(again).toHaveBeenCalledExactlyOnceWith(['test_a']))
    again.mockClear()
    expect(screen.queryByRole('button', { name: 'Run test_a again', description: '' })).toBeNull()
    repairs.note('{"type":"^X$"}', '{"type":"^Y$"}')
    expect(await screen.findByText('The object map has changed.')).toBeInTheDocument()
    await userEvent.click(within(screen.getByText('The object map has changed.').parentElement!).getByRole('button', { name: 'Run test_a again' }))
    expect(again).toHaveBeenCalledExactlyOnceWith(['test_a'])
  })

  it('takes the new picture after a question, and says what comes next', async () => {
    const accept = vi.spyOn(api, 'acceptPicture').mockResolvedValue({ picture: 'form' })
    const again = runTests()
    await show([detail('r1', [test('test_a', 'failed', {
      entries: [entry('step', 'click'), entry('fail', 'form is different', { image: '2.png', expected: '3.png', difference: '4.png', picture_name: 'form' })],
    })])])
    expect(screen.getAllByRole('img', { name: /^Picture/ })).toHaveLength(3)
    await userEvent.click(screen.getByRole('button', { name: 'Take the new picture…' }))
    await waitFor(() => expect(ui.question?.message).toContain('replaces pictures/form.png'))
    expect(accept).not.toHaveBeenCalled()
    ui.question!.answer(true)
    await waitFor(() => expect(accept).toHaveBeenCalledExactlyOnceWith('r1', 'test_a', 1))
    expect(await screen.findByText('This is the picture to compare with now.')).toBeInTheDocument()
    ui.toasts[0].action!.run()
    await waitFor(() => expect(again).toHaveBeenCalledExactlyOnceWith(['test_a']))
  })

  it('takes the first picture when there is none to compare with', async () => {
    await show([detail('r1', [test('test_a', 'failed', {
      entries: [entry('fail', 'There is no picture “form” yet', { image: '2.png', picture_name: 'form' })],
    })])])
    await userEvent.click(screen.getByRole('button', { name: 'Take this picture…' }))
    await waitFor(() => expect(ui.question?.title).toBe('Take this picture as “form”?'))
    ui.question!.answer(false)
  })
})

describe('the choices at Run', () => {
  const open = async (failed: string[] = []) => {
    render(RunMenu, { failed })
    await userEvent.click(screen.getByRole('button', { name: /^Which tests to run/ }))
  }

  it('runs the failed ones, or those with a tag', async () => {
    const run = runTests()
    await open(['test_b', 'test_gone'])
    await userEvent.click(screen.getByRole('menuitem', { name: /^The failed ones again/ }))
    await waitFor(() => expect(run).toHaveBeenLastCalledWith(['test_b']))
    await userEvent.click(screen.getByRole('button', { name: /^Which tests to run/ }))
    await userEvent.click(screen.getByRole('menuitem', { name: /^smoke 2 tests/ }))
    await waitFor(() => expect(run).toHaveBeenLastCalledWith(null, { tags: ['smoke'] }))
  })

  it('keeps what is on, and shows it', async () => {
    const run = runTests()
    await open()
    await userEvent.click(screen.getByRole('menuitemcheckbox', { name: /^A picture for every step/ }))
    expect(screen.getByRole('menuitemradio', { name: 'As the suite says never' })).toBeChecked()
    await userEvent.click(screen.getByRole('menuitemradio', { name: 'Twice' }))
    expect(screen.getAllByRole('menuitemradio', { checked: true }).map((item) => item.textContent?.trim())).toEqual(['Twice'])
    expect(screen.getByRole('button', { name: /On: A picture for every step, Failed tests are tried again twice$/ })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('menuitem', { name: /^All tests/ }))
    await waitFor(() => expect(run).toHaveBeenLastCalledWith(null, { trace: true, retries: 2 }))
    expect(runChoices.trace).toBe(true)
  })

  it('renews the pictures once, after a question', async () => {
    const run = runTests()
    runChoices.renew = true
    await open()
    await userEvent.click(screen.getByRole('menuitem', { name: /^All tests/ }))
    await waitFor(() => expect(ui.question).not.toBeNull())
    ui.question!.answer(false)
    await Promise.resolve()
    expect(run).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: /^Which tests to run/ }))
    await userEvent.click(screen.getByRole('menuitem', { name: /^All tests/ }))
    await waitFor(() => expect(ui.question).not.toBeNull())
    ui.question!.answer(true)
    await waitFor(() => expect(run).toHaveBeenCalledExactlyOnceWith(null, { update_pictures: true }))
    await waitFor(() => expect(runChoices.renew).toBe(false))
  })

  it('tells which tests the tags leave', async () => {
    const run = runTests()
    render(TagsDialog)
    expect(screen.getByRole('button', { name: 'Run 3 tests' })).toBeDisabled()
    await userEvent.selectOptions(screen.getByLabelText('smoke'), 'with')
    await userEvent.selectOptions(screen.getByLabelText('slow'), 'without')
    expect(screen.getByRole('status')).toHaveTextContent('Runs test_a')
    await userEvent.click(screen.getByRole('button', { name: 'Run 1 test' }))
    await waitFor(() => expect(run).toHaveBeenCalledExactlyOnceWith(null, { tags: ['smoke', '~slow'] }))
  })
})

describe('the timeline', () => {
  const steps = [
    entry('section', 'Alice', { case: 'Alice', t: 1 }), entry('step', 'setText name', { case: 'Alice', t: 1, image: '1.png' }),
    entry('step', 'click add', { case: 'Alice', t: 2, image: '2.png' }), entry('fail', 'status is wrong', { case: 'Alice', t: 3, image: '3.png' }), entry('log', 'the end', { t: 4 }),
  ]
  const open = (trace: boolean, at: number | null = null, entries = steps) => {
    const onclose = vi.fn()
    render(Timeline, { run: detail('r1', [test('test_a', 'failed', { entries })], { trace }), test: 'test_a', at, onclose })
    return onclose
  }
  const picture = () => screen.queryByRole('img', { name: /^The application/ })?.getAttribute('src')?.split('/').at(-1)
  const chosen = () => screen.getByRole('option', { selected: true }).textContent

  it('begins where it failed, and the arrow keys go through it', async () => {
    open(true)
    expect(chosen()).toContain('status is wrong')
    expect(picture()).toBe('3.png')
    await userEvent.keyboard('{ArrowLeft}')
    expect(picture()).toBe('2.png')
    await userEvent.keyboard('{ArrowUp}')
    expect(chosen()).toContain('click add')
    expect(picture()).toBe('2.png')
    await userEvent.keyboard('{ArrowLeft}')
    expect(picture()).toBe('1.png')
    await userEvent.keyboard('{Home}{ArrowLeft}')
    expect(picture()).toBeUndefined()
    await userEvent.keyboard('{End}')
    expect(chosen()).toContain('the end')
    expect(picture()).toBe('3.png')
  })

  it('stays while an object is mended, and closes when the test runs again', async () => {
    const run = runTests()
    ui.timeline = { run: detail('r1', []), test: 'test_a', at: null }
    const onclose = open(false, null, [entry('error', 'not found', { missing: '{"type":"^X$"}' })])
    await userEvent.click(screen.getByRole('button', { name: 'Fix this object…' }))
    expect(ui.repair).toBe('{"type":"^X$"}')
    expect(onclose).not.toHaveBeenCalled()
    ui.repairFor.again!()
    await waitFor(() => expect(run).toHaveBeenCalledExactlyOnceWith(['test_a']))
    await waitFor(() => expect(ui.timeline).toBeNull())
  })

  it('offers a run with pictures when there are none', async () => {
    const run = runTests()
    ui.timeline = { run: detail('r1', []), test: 'test_a', at: null }
    open(false, 1, steps.map((one) => ({ ...one, image: null })))
    expect(chosen()).toContain('setText name')
    expect(screen.getByText(/Only failures have a picture in this run/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Run it again with pictures' }))
    await waitFor(() => expect(run).toHaveBeenCalledExactlyOnceWith(['test_a'], { trace: true }))
    await waitFor(() => expect(ui.timeline).toBeNull())
  })

  it('has every attempt for itself', async () => {
    open(false, null, [entry('fail', 'once'), entry('section', 'Attempt 2 of 2', { attempt: 2 }), entry('pass', 'twice', { attempt: 2 })])
    expect(screen.getAllByRole('option').map((option) => option.textContent)).toEqual([expect.stringContaining('twice')])
    await userEvent.click(screen.getByRole('button', { name: /^Attempt 1/ }))
    expect(chosen()).toContain('once')
  })
})
