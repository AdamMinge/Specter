// The steps of the recording that are chosen, and what is done with all of them: one press of a key is one change.
import * as api from './api'
import { live, onMessage } from './live.svelte'
import type { RecEvent } from './types'
import { attempt, ui } from './ui.svelte'

/** Alone, beside the others that are chosen, or all from the one chosen before. */
export type How = 'only' | 'toggle' | 'range'

const ARRIVES_MS = 1000

class Steps {
  /** All that are chosen, as long as `ui.step` is one of them: whoever sets that chooses one step alone. */
  #several = $state.raw<ReadonlySet<number>>(new Set())
  #from: number | null = null // where a range begins
  /** They are being removed, and are still in the list. */
  #leaving = new Set<number>()
  #last: Promise<unknown> = Promise.resolve()

  has(seq: number): boolean {
    return seq === ui.step || (ui.step !== null && this.#several.has(ui.step) && this.#several.has(seq))
  }
  /** Those that are chosen, in the order of the recording. */
  get chosen(): RecEvent[] {
    return live.events.filter((event) => this.has(event.seq))
  }

  choose(seq: number | null, how: How = 'only'): void {
    const before = this.chosen.map((event) => event.seq)
    if (seq === null || how === 'only' || before.length === 0) {
      this.#several = new Set()
      this.#from = ui.step = seq
      return
    }
    const order = live.events.map((event) => event.seq)
    if (how === 'range') {
      const from = this.#from !== null && order.includes(this.#from) ? this.#from : (ui.step ?? seq)
      const [a, b] = [order.indexOf(from), order.indexOf(seq)].toSorted((x, y) => x - y)
      this.#from = from
      this.#several = new Set(order.slice(a, b + 1))
      ui.step = seq
      return
    }
    const all = new Set(before)
    this.#from = seq
    if (!all.delete(seq)) {
      this.#several = all.add(seq)
      ui.step = seq
      return
    }
    // The last one that is left is where one is now.
    this.#several = all
    ui.step = order.findLast((other) => all.has(other)) ?? null
  }
  all(): void {
    const order = live.events.map((event) => event.seq)
    this.#several = new Set(order)
    this.#from = order[0] ?? null
    ui.step = order.at(-1) ?? null
  }

  /** The step `by` places further down (or up), from the one where one is. */
  go(by: number, how: How = 'only'): number {
    const at = live.events.findIndex((event) => event.seq === ui.step)
    const next = Math.max(0, Math.min(at + by, live.events.length - 1))
    if (live.events[next]) this.choose(live.events[next].seq, how)
    return next
  }

  /** Remove what is chosen. The next step is chosen at once: the key may come again before the answer does. */
  async remove(): Promise<void> {
    const chosen = this.chosen.map((event) => event.seq)
    if (chosen.length === 0) return
    for (const seq of chosen) this.#leaving.add(seq)
    const left = live.events.filter((event) => !this.#leaving.has(event.seq) || event.seq === chosen.at(-1))
    const at = left.findIndex((event) => event.seq === chosen.at(-1))
    this.choose((left[at + 1] ?? left[at - 1])?.seq ?? null)
    const done = await attempt(async () => (await api.removeFromRecording(chosen), true))
    for (const seq of chosen) this.#leaving.delete(seq)
    if (!done) {
      this.#several = new Set(chosen)
      ui.step = chosen.at(-1)!
    }
  }

  /** Move what is chosen by one place, or to an end. */
  shift(to: 'up' | 'down' | 'first' | 'last'): Promise<void> {
    return this.#inTurn(async () => {
      const chosen = this.chosen
      const order = live.events
      if (chosen.length === 0) return
      if (to === 'first') return this.#move(0)
      if (to === 'last') return this.#move(order.length)
      const [top, bottom] = [order.indexOf(chosen[0]), order.indexOf(chosen.at(-1)!)]
      const gaps = bottom - top + 1 > chosen.length // then they come together first
      await this.#move(to === 'up' ? Math.max(0, gaps ? top : top - 1) : Math.min(order.length, gaps ? bottom + 1 : bottom + 2))
    })
  }
  /** Move what is chosen between the steps: before the one that is at this place now. */
  moveTo(place: number): Promise<void> {
    return this.#inTurn(() => this.#move(place))
  }

  async #move(place: number): Promise<void> {
    const order = live.events.map((event) => event.seq)
    const chosen = order.filter((seq) => this.has(seq))
    const before = order.slice(0, place).filter((seq) => !chosen.includes(seq))
    const after = order.slice(place).filter((seq) => !chosen.includes(seq))
    const wanted = [...before, ...chosen, ...after]
    if (chosen.length === 0 || wanted.every((seq, i) => seq === order[i])) return
    if (!(await attempt(async () => (await api.moveRecorded(chosen, before.at(-1) ?? null), true)))) return
    await arrived(wanted)
  }

  /** One after the other: where a step goes is worked out from what the one before has made of the recording. */
  #inTurn(work: () => Promise<void>): Promise<void> {
    const done = this.#last.then(work)
    this.#last = done.catch(() => {})
    return done
  }
}

/** The steps are in this order, which is told a moment after the answer (or never, when somebody else changed them). */
function arrived(order: number[]): Promise<void> {
  const there = () => live.events.length === order.length && live.events.every((event, i) => event.seq === order[i])
  if (there()) return Promise.resolve()
  return new Promise((resolve) => {
    const done = () => {
      stop()
      clearTimeout(timer)
      resolve()
    }
    const stop = onMessage((message) => message.type === 'recorder_events' && there() && done())
    const timer = setTimeout(done, ARRIVES_MS)
  })
}

export const steps = new Steps()
