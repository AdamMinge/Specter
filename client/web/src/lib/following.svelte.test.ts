import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { Following } from './following.svelte'

// jsdom has no layout: the box says what a browser would say.
let box: HTMLElement
let height = 1000
let following: Following
let end = () => {}
beforeEach(() => {
  height = 1000
  box = document.createElement('div')
  Object.defineProperty(box, 'clientHeight', { configurable: true, get: () => 100 })
  Object.defineProperty(box, 'scrollHeight', { configurable: true, get: () => height })
  following = new Following(box)
  end = following.watch(document.createElement('div'))
  scroll(900)
})
afterEach(() => {
  end()
  vi.restoreAllMocks()
})
function scroll(to: number) {
  box.scrollTop = to
  box.dispatchEvent(new Event('scroll'))
}

it('goes on when the browser moves the view by itself', () => {
  scroll(300) // lines were taken away at the top
  height = 5000
  scroll(250)
  expect(following.on).toBe(true)
})

it.each([
  ['the wheel', () => box.dispatchEvent(new WheelEvent('wheel', { deltaY: -100 }))],
  ['a key', () => box.dispatchEvent(new KeyboardEvent('keydown', { key: 'PageUp' }))],
  ['the bar of the view', () => box.dispatchEvent(new Event('pointerdown'))],
])('ends when a person goes up with %s, and begins again at the end', (_, act) => {
  act()
  scroll(500)
  expect(following.on).toBe(false)
  window.dispatchEvent(new Event('pointerup'))
  scroll(890)
  expect(following.on).toBe(true)
  act()
  scroll(400)
  following.toEnd()
  expect([following.on, box.scrollTop]).toEqual([true, 1000])
})

it('does not end long after a person did something, nor when they go down', () => {
  const now = vi.spyOn(performance, 'now')
  now.mockReturnValue(1000)
  box.dispatchEvent(new WheelEvent('wheel', { deltaY: -100 }))
  now.mockReturnValue(9000)
  scroll(500)
  expect(following.on).toBe(true)
  box.dispatchEvent(new WheelEvent('wheel', { deltaY: 100 }))
  scroll(450)
  expect(following.on).toBe(true)
})
