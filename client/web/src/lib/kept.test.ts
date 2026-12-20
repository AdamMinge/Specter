import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

describe('kept', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.resetModules()
    document.head.innerHTML = '<script id="kept" type="application/json">{"theme":"light","pane.files":250}</script>'
  })
  afterEach(() => {
    vi.useRealTimers()
    document.head.innerHTML = ''
  })

  it('has what the server sent with the page, and tells it what changes, not for every step', async () => {
    const api = await import('./api')
    const send = vi.spyOn(api, 'keep').mockResolvedValue({})
    const { keep, kept } = await import('./kept')
    expect([kept('theme', 'dark'), kept('pane.files', 1), kept('panel', 'recorder')]).toEqual(['light', 250, 'recorder'])
    for (const size of [251, 252, 253]) keep('pane.files', size)
    keep('panel', 'tests')
    keep('theme', 'light') // as it is
    expect(kept('pane.files', 1)).toBe(253)
    vi.advanceTimersByTime(1000)
    expect(send).toHaveBeenCalledExactlyOnceWith({ 'pane.files': 253, panel: 'tests' })
  })

  it('does without', async () => {
    document.head.innerHTML = '<script id="kept" type="application/json">nonsense</script>'
    const { kept } = await import('./kept')
    expect(kept('theme', 'dark')).toBe('dark')
  })
})
