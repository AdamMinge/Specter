import { flushSync } from 'svelte'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from './api'
import { live } from './live.svelte'
import { keepResults, results } from './results.svelte'
import type { Outcome, PastRun, Run, Script, Suite, TestSummary } from './types'

const suiteAt = (path: string, versions: Record<string, string> = {}): Suite => ({
  path, name: 'suite', tests: ['test_a', 'test_b', 'test_c'], infos: {},
  files: ['test_a', 'test_b', 'test_c'].map((test) => ({ name: `${test}.py`, version: versions[test] ?? '1' })),
  settings: { timeout: 600, retries: 0, keep_runs: 50 }, app: { path: '', args: '', subprocess: '', folder: '', environment: {}, start_timeout: 30, close_timeout: 5, restart: true }, app_path: '', app_folder: '', problem: '',
})
const past = (run: string, outcome: Outcome, more: Partial<PastRun> = {}): PastRun => ({ run, started: 1, outcome, duration: 1, attempts: 1, message: '', ...more })
const test = (name: string, outcome: TestSummary['outcome'], more: Partial<TestSummary> = {}): TestSummary => ({
  name, outcome, message: '', file: '', line: 0, started: outcome ? 5 : 0, duration: 1, attempts: 1, notes: [], ...more,
})
const run = (id: string, state: Run['state'], tests: TestSummary[]): Run => ({ id, state, current: null, started: 5, finished: 0, outcome: '', app: 'shop', trace: false, message: '', tests })
const script = (more: Partial<Script>) =>
  live.apply({ type: 'script', script: { state: 'idle', name: 'test_a', file: '', line: null, stack: [], reason: '', outcome: '', message: '', problem: '', failures: [], ...more } })

let end = () => {}
let kept: Record<string, PastRun[]>
beforeEach(async () => {
  vi.restoreAllMocks()
  live.apply({ type: 'suite', suite: null })
  live.apply({ type: 'run', run: null })
  script({ name: '' })
  live.link = 'open'
  kept = { test_a: [past('r2', 'failed', { message: 'No' }), past('r1', 'passed')], test_b: [past('r1', 'failed')], gone: [past('r1', 'failed')] }
  vi.spyOn(api, 'results').mockResolvedValue([])
  vi.spyOn(api, 'history').mockImplementation(async () => kept)
  end = $effect.root(keepResults)
  live.apply({ type: 'suite', suite: suiteAt('/suite') })
  flushSync()
  await vi.waitFor(() => expect(results.history.test_a).toBeDefined())
})
afterEach(() => end())

describe('what became of the tests', () => {
  it('is asked for when a run has ended, not after every test', async () => {
    expect(api.history).toHaveBeenCalledTimes(1)
    live.apply({ type: 'run', run: run('r3', 'running', [test('test_a', ''), test('test_b', '')]) })
    flushSync()
    const began = vi.mocked(api.history).mock.calls.length
    for (const tests of [[test('test_a', 'passed'), test('test_b', '')], [test('test_a', 'passed'), test('test_b', 'passed')]]) {
      live.apply({ type: 'run', run: run('r3', 'running', tests) })
      flushSync()
    }
    expect(api.history).toHaveBeenCalledTimes(began)
    expect(results.history.test_a.map((one) => one.run)).toEqual(['r3', 'r2', 'r1'])
    live.apply({ type: 'run', run: run('r3', 'finished', [test('test_a', 'passed'), test('test_b', 'passed')]) })
    flushSync()
    expect(api.history).toHaveBeenCalledTimes(began + 1)
  })

  it('is asked for again when the server was away, and belongs to one suite', async () => {
    live.link = 'down'
    flushSync()
    live.link = 'open'
    flushSync()
    expect(api.history).toHaveBeenCalledTimes(2)
    kept = {}
    live.apply({ type: 'suite', suite: suiteAt('/other') })
    flushSync()
    expect(results.history).toEqual({})
    expect(api.history).toHaveBeenCalledTimes(3)
  })

  it('counts one run once, also when the kept ones have it already', async () => {
    kept = { test_a: [past('r4', 'failed'), past('r3', 'passed', { duration: 7 })] }
    live.apply({ type: 'run', run: run('r3', 'finished', [test('test_a', 'passed')]) })
    flushSync()
    await vi.waitFor(() => expect(results.history.test_a.map((one) => [one.run, one.duration])).toEqual([['r4', 1], ['r3', 1]]))
  })
})

describe('the last outcome of a test', () => {
  it('is not that of a test with the same name in the suite before', async () => {
    live.apply({ type: 'run', run: run('r3', 'finished', [test('test_a', 'failed')]) })
    flushSync()
    kept = {}
    live.apply({ type: 'suite', suite: suiteAt('/suite', { test_a: '2' }) }) // the same suite, a file was saved
    expect(results.last('test_a')?.outcome).toBe('failed')
    live.apply({ type: 'suite', suite: suiteAt('/other') }) // that its run is gone is told a moment later
    flushSync()
    expect(live.run).toBeNull()
    expect(results.last('test_a')).toBeNull()
  })

  it('is that of the last run the test was in, whatever was run since', () => {
    expect(results.last('test_a')).toMatchObject({ outcome: 'failed', message: 'No', run: 'r2' })
    expect(results.failed).toEqual(['test_a', 'test_b'])
    live.apply({ type: 'run', run: run('r3', 'finished', [test('test_a', 'passed')]) })
    flushSync()
    expect(results.last('test_a')).toMatchObject({ outcome: 'passed', run: 'r3' })
    expect(results.failed).toEqual(['test_b'])
    expect(results.last('test_c')).toBeNull()
  })

  it('is not taken away by a run that was stopped', () => {
    live.apply({ type: 'run', run: run('r3', 'finished', [test('test_a', 'stopped'), test('test_c', 'stopped'), test('test_b', 'stopped', { started: 0 })]) })
    flushSync()
    expect(results.last('test_a')?.outcome).toBe('failed')
    expect(results.last('test_c')?.outcome).toBe('stopped')
    expect(results.failed).toEqual(['test_a', 'test_b'])
  })

  it('can come from the open application', () => {
    vi.spyOn(Date, 'now').mockReturnValue(9000)
    script({ state: 'running' })
    flushSync()
    script({ outcome: 'passed' })
    flushSync()
    expect(results.last('test_a')).toMatchObject({ outcome: 'passed', run: null, at: 9 })
    expect(results.failed).toEqual(['test_b'])
    script({ state: 'running' })
    flushSync()
    script({ outcome: 'stopped' })
    flushSync()
    expect(results.last('test_a')?.outcome).toBe('passed')
    live.apply({ type: 'run', run: run('r3', 'finished', [test('test_a', 'failed', { started: 10 })]) })
    flushSync()
    expect(results.last('test_a')).toMatchObject({ outcome: 'failed', run: 'r3' })
  })

  it('is old when the test was changed since', () => {
    expect(results.isOld('test_a')).toBe(false)
    live.apply({ type: 'suite', suite: suiteAt('/suite', { test_a: '2500000000' }) })
    expect(results.isOld('test_a')).toBe(true)
    expect(results.isOld('test_c')).toBe(false)
  })
})
