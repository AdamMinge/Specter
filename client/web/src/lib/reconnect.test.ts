import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { connect, live } from './live.svelte'

// A WebSocket that does what the test says.
class Socket {
  static all: Socket[] = []
  onopen = () => {}
  onclose = () => {}
  onmessage = () => {}
  constructor() {
    Socket.all.push(this)
  }
  close() {}
}
const last = () => Socket.all.at(-1)!
let end = () => {}
let status: number | null
beforeEach(() => {
  vi.useFakeTimers()
  Socket.all = []
  vi.stubGlobal('WebSocket', Socket)
  vi.stubGlobal('fetch', async () => {
    if (status === null) throw new TypeError('no server')
    return { status }
  })
  end = connect()
})
afterEach(() => {
  end()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('tries again as long as nobody answers', async () => {
  status = null
  last().onopen()
  for (let n = 1; n < 5; n++) {
    last().onclose()
    await vi.advanceTimersByTimeAsync(5000)
    expect([live.link, Socket.all.length]).toEqual(['down', n + 1])
  }
  last().onopen()
  expect(live.link).toBe('open')
})

it('ends when another Specter answers, which does not let this page in', async () => {
  status = 403
  last().onopen()
  last().onclose()
  await vi.advanceTimersByTimeAsync(400)
  last().onclose()
  await vi.advanceTimersByTimeAsync(60_000)
  expect([live.link, Socket.all.length]).toEqual(['ended', 2])
})
