import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from './api'
import { live } from './live.svelte'
import { steps } from './steps.svelte'
import type { RecEvent } from './types'
import { ui } from './ui.svelte'

const tell = (...seqs: number[]) =>
  live.apply({
    type: 'recorder_events', start: 0,
    events: seqs.map((seq): RecEvent => ({ seq, t_ms: 0, action: 'click', object: 'a', query: '{}', known: false, args: {}, raw: false, line: '' })),
  })
const chosen = () => steps.chosen.map((event) => event.seq)
/** A server that moves as the real one does, and tells it a moment later. */
const server = () =>
  vi.spyOn(api, 'moveRecorded').mockImplementation(async (seqs, after) => {
    const left = live.events.map((e) => e.seq).filter((seq) => !seqs.includes(seq))
    left.splice(after === null ? 0 : left.indexOf(after) + 1, 0, ...seqs)
    setTimeout(() => tell(...left), 5)
  })

beforeEach(() => {
  vi.restoreAllMocks()
  tell(1, 2, 3, 4, 5)
  steps.choose(null)
  ui.toasts = []
})

describe('choosing steps', () => {
  it('chooses one, several and a range', () => {
    steps.choose(2)
    expect(chosen()).toEqual([2])
    steps.choose(4, 'toggle')
    expect(chosen()).toEqual([2, 4])
    expect(ui.step).toBe(4)
    steps.choose(5, 'range') // from the one that was clicked last
    expect(chosen()).toEqual([4, 5])
    steps.choose(2, 'range')
    expect(chosen()).toEqual([2, 3, 4])
    steps.choose(2, 'toggle')
    expect(chosen()).toEqual([3, 4])
    expect(ui.step).toBe(4)
    steps.choose(1)
    expect(chosen()).toEqual([1])
  })
  it('has one step alone when somebody else sets it', () => {
    steps.choose(1)
    steps.choose(3, 'range')
    ui.step = 5
    expect(chosen()).toEqual([5])
    ui.step = null
    expect(chosen()).toEqual([])
  })
  it('goes with the arrows, also with Shift', () => {
    expect(steps.go(1)).toBe(0)
    expect(steps.go(1, 'range')).toBe(1)
    steps.go(1, 'range')
    expect(chosen()).toEqual([1, 2, 3])
    steps.go(-1, 'range')
    expect(chosen()).toEqual([1, 2])
    steps.go(9)
    expect(chosen()).toEqual([5])
    steps.all()
    expect(chosen()).toEqual([1, 2, 3, 4, 5])
  })
})

describe('moving steps', () => {
  it('moves by one place for every press, however fast', async () => {
    const move = server()
    steps.choose(1)
    await Promise.all([steps.shift('down'), steps.shift('down'), steps.shift('up')])
    expect(move.mock.calls).toEqual([[[1], 2], [[1], 3], [[1], 2]])
    expect(live.events.map((e) => e.seq)).toEqual([2, 1, 3, 4, 5])
    expect(chosen()).toEqual([1])
  })
  it('brings several together, and keeps their order', async () => {
    const move = server()
    steps.choose(4)
    steps.choose(2, 'toggle')
    await steps.shift('up')
    expect(move).toHaveBeenLastCalledWith([2, 4], 1)
    await steps.shift('first')
    expect(move).toHaveBeenLastCalledWith([2, 4], null)
    await steps.shift('up') // it is there
    expect(move).toHaveBeenCalledTimes(2)
    await steps.moveTo(5)
    expect(live.events.map((e) => e.seq)).toEqual([1, 3, 5, 2, 4])
  })
})

describe('removing steps', () => {
  it('removes all that are chosen at once, and goes on with the next', async () => {
    const remove = vi.spyOn(api, 'removeFromRecording').mockReturnValue(new Promise(() => {}))
    steps.choose(2)
    steps.choose(3, 'range')
    void steps.remove()
    expect(chosen()).toEqual([4])
    void steps.remove()
    void steps.remove()
    expect(chosen()).toEqual([1]) // none of those that are about to go
    expect(remove.mock.calls).toEqual([[[2, 3]], [[4]], [[5]]])
  })
  it('has them chosen again when it did not work', async () => {
    vi.spyOn(api, 'removeFromRecording').mockRejectedValue(new api.ApiError(409, 'Stop the recording first.'))
    steps.choose(1)
    steps.choose(2, 'range')
    await steps.remove()
    expect(chosen()).toEqual([1, 2])
    expect(ui.toasts[0].text).toBe('Stop the recording first.')
  })
})
