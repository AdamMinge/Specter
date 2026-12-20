import { describe, expect, it } from 'vitest'
import { changed, live } from './live.svelte'
import type { ConsoleLine, RecEvent } from './types'

const event = (seq: number, line = `step ${seq}`) => ({ seq, line }) as RecEvent
const line = (id: number) => ({ id, text: `line ${id}` }) as ConsoleLine

describe('live', () => {
  it('replaces the events from the first one that changed', () => {
    live.apply({ type: 'recorder_events', start: 0, events: [event(1), event(2), event(3)] })
    live.apply({ type: 'recorder_events', start: 1, events: [event(2, 'longer')] })
    expect(live.events.map((e) => e.line)).toEqual(['step 1', 'longer'])
    live.apply({ type: 'recorder_events', start: 0, events: [] })
    expect(live.events).toEqual([])
  })

  it('has every console line once, also when it comes again around a new connection', () => {
    live.apply({ type: 'console', reset: true, lines: [line(1), line(2)], dropped: 0 })
    live.apply({ type: 'console', reset: false, lines: [line(2), line(3)], dropped: 4 })
    expect([live.dropped, ...live.lines.map((l) => l.id)]).toEqual([4, 1, 2, 3])
    live.apply({ type: 'console', reset: true, lines: [], dropped: 0 })
    expect(live.lines).toEqual([])
  })
})

describe('changed', () => {
  const properties = [
    { name: 'text', value: 'a', read_only: false },
    { name: 'width', value: 3, read_only: true },
  ]

  it('changes values in place and keeps what the change does not say', () => {
    expect(changed(properties, [{ op: 'set', name: 'width', value: 4 }])[1]).toEqual({ name: 'width', value: 4, read_only: true })
    expect(changed(properties, [{ op: 'set', name: 'new', value: true, read_only: true }])[2].name).toBe('new')
    expect(changed(properties, [{ op: 'remove', name: 'text' }])).toEqual([properties[1]])
    expect(changed(properties, [{ op: 'remove', name: 'nobody' }])).toEqual(properties)
  })
})
