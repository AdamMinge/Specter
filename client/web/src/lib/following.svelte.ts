// A list that grows at its end, such as the console: the end stays in view until a person looks for something above it.
// Only what they do counts: the browser moves the view by itself too, when lines are taken away at the top or grow.
const MOVING_MS = 600 // a view goes on for a moment after a turn of the wheel or a key
const AT_END = 24 // pixels
const UP = new Set(['ArrowUp', 'PageUp', 'Home', 'Tab'])

export class Following {
  on = $state(true)
  #box: HTMLElement
  #top = 0
  #moved = -Infinity
  #holds = false

  constructor(box: HTMLElement) {
    this.#box = box
  }

  toEnd(): void {
    this.on = true
    this.#box.scrollTop = this.#box.scrollHeight
  }

  scrolled(): void {
    const { scrollTop, scrollHeight, clientHeight } = this.#box
    if (clientHeight === 0) return // it is not in view
    if (scrollTop + clientHeight >= scrollHeight - AT_END) this.on = true
    else if (scrollTop < this.#top - 1 && (this.#holds || performance.now() - this.#moved < MOVING_MS)) this.on = false
    this.#top = scrollTop
  }

  /** Listen to the box and to the heights of what is in it; returns what ends that. */
  watch(content: HTMLElement): () => void {
    const box = this.#box
    const moved = () => (this.#moved = performance.now())
    const ending = new AbortController()
    const { signal } = ending
    box.addEventListener('scroll', () => this.scrolled(), { signal })
    box.addEventListener('wheel', (event) => event.deltaY < 0 && moved(), { signal, passive: true })
    box.addEventListener('touchmove', moved, { signal, passive: true })
    box.addEventListener('keydown', (event) => UP.has(event.key) && moved(), { signal })
    // The bar of the view, and a selection that is drawn upwards.
    box.addEventListener('pointerdown', () => (this.#holds = true), { signal })
    for (const end of ['pointerup', 'pointercancel']) window.addEventListener(end, () => ((this.#holds = false), moved()), { signal })
    const observer = new ResizeObserver(() => {
      if (this.on) box.scrollTop = box.scrollHeight
    })
    observer.observe(box)
    observer.observe(content)
    return () => {
      ending.abort()
      observer.disconnect()
    }
  }
}
