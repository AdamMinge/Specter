import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from './api'
import { debug } from './debug.svelte'
import { live } from './live.svelte'
import type { Evaluated, Frame, Script } from './types'

const script = (more: Partial<Script>) =>
  live.apply({
    type: 'script',
    script: { state: 'idle', name: 'test_a', file: '', line: null, stack: [], reason: '', outcome: '', message: '', problem: '', failures: [], ...more },
  })
const frame = (line: number): Frame => ({ file: 'test_a.py', line, function: 'main', variables: [] })
const pause = (line: number) => script({ state: 'paused', file: 'test_a.py', line, stack: [frame(line), frame(99)] })
const run = () => script({ state: 'running' })
const is = (text: string): Evaluated => ({ ok: true, text, type: 'int', plain: null })
const settled = () => vi.advanceTimersByTimeAsync(0)

describe('debug', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    script({})
    for (const watch of debug.watches) debug.unwatch(watch)
    debug.clearAnswers()
    debug.open = false
  })
  afterEach(() => vi.useRealTimers())

  it('stays as it is while the script goes one step', () => {
    expect(debug.shown).toBe(false)
    pause(1)
    expect([debug.shown, debug.old, debug.place?.line]).toEqual([true, false, 1])
    run()
    expect([debug.shown, debug.old, debug.place?.line]).toEqual([true, true, 1])
    vi.advanceTimersByTime(100)
    pause(2)
    vi.advanceTimersByTime(5000)
    expect([debug.shown, debug.old, debug.place?.line]).toEqual([true, false, 2])
  })

  it('has nothing old when the script runs on for long, and goes when it ends', () => {
    pause(1)
    run()
    vi.advanceTimersByTime(1000)
    expect([debug.shown, debug.place]).toEqual([true, null])
    run() // told again, such as with another line
    vi.advanceTimersByTime(1000)
    pause(2)
    expect([debug.shown, debug.old, debug.place?.line]).toEqual([true, false, 2])
    script({})
    expect([debug.shown, debug.place]).toEqual([false, null])
    debug.open = true
    expect(debug.shown).toBe(true)
  })

  it('asks for what is watched at every pause, and in every frame one chooses', async () => {
    const evaluate = vi.spyOn(api, 'evaluate').mockImplementation(async (expression, at) => is(`${expression}${at}`))
    debug.watch(' a ')
    debug.watch('a')
    debug.watch('b')
    expect(debug.watches).toEqual(['a', 'b'])
    expect(evaluate).not.toHaveBeenCalled()
    pause(1)
    await settled()
    expect([debug.values.a.text, debug.values.b.text]).toEqual(['a0', 'b0'])
    pause(1) // the same pause
    await settled()
    expect(evaluate).toHaveBeenCalledTimes(2)
    debug.choose(1)
    await settled()
    expect(debug.values.a.text).toBe('a1')
    run()
    pause(2)
    await settled()
    expect([debug.frame, debug.values.a.text]).toEqual([0, 'a0'])
    debug.watch('c')
    await settled()
    expect(evaluate).toHaveBeenCalledTimes(7)
  })

  it('does not show the value of an earlier pause', async () => {
    let answer!: (value: Evaluated) => void
    vi.spyOn(api, 'evaluate').mockImplementationOnce(() => new Promise((resolve) => (answer = resolve))).mockResolvedValue(is('new'))
    debug.watch('a')
    pause(1)
    run()
    pause(2)
    await settled()
    answer(is('old'))
    await settled()
    expect(debug.values.a.text).toBe('new')
  })

  it('answers once, and knows what was asked', async () => {
    vi.spyOn(api, 'evaluate').mockResolvedValueOnce(is('3')).mockRejectedValueOnce(new api.ApiError(400, 'There is no answer after 20 seconds.'))
    expect(debug.ask('a')).toBe(false) // nothing is paused
    expect(debug.answers).toEqual([])
    pause(1)
    expect(debug.ask('1 + 2')).toBe(true)
    await vi.waitFor(() => expect(debug.answers[0].value?.text).toBe('3'))
    debug.ask(' slow ')
    await vi.waitFor(() => expect(debug.answers[0].value).not.toBeNull())
    expect(debug.answers.map((a) => [a.expression, a.value?.ok, a.value?.text])).toEqual([
      ['slow', false, 'There is no answer after 20 seconds.'],
      ['1 + 2', true, '3'],
    ])
    debug.ask('1 + 2')
    expect(debug.history.slice(-2)).toEqual(['slow', '1 + 2'])
  })

  it('changes the breakpoints of any file', async () => {
    const set = vi.spyOn(api, 'setBreakpoints').mockResolvedValue(undefined)
    const point = (line: number, condition = '') => ({ line, condition, at: line, error: '' })
    live.apply({ type: 'breakpoints', breakpoints: { 'test_b.py': [point(2), point(5, 'x')], 'gone.py': [point(1)] } })
    live.apply({
      type: 'suite',
      suite: {
        path: '/s', name: 's', tests: [], infos: {}, files: ['test_a.py', 'test_b.py'].map((name) => ({ name, version: '1' })), app_path: '', app_folder: '', problem: '',
        settings: { timeout: 1, retries: 0, keep_runs: 0 }, app: { path: '', args: '', subprocess: '', folder: '', environment: {}, start_timeout: 30, close_timeout: 5, restart: true },
      },
    })
    expect(debug.breakpoints.map((p) => `${p.file}:${p.line}`)).toEqual(['test_b.py:2', 'test_b.py:5'])
    await debug.remove({ file: 'test_b.py', line: 2 })
    expect(set).toHaveBeenLastCalledWith('test_b.py', [{ line: 5, condition: 'x' }], undefined)
    await debug.setCondition('test_b.py', 5, ' y ')
    expect(set).toHaveBeenLastCalledWith('test_b.py', [{ line: 2, condition: '' }, { line: 5, condition: 'y' }], undefined)
  })
})
