// The queries that were mended in this window: what failed because of one of them can be tried again.
import { live } from './live.svelte'
import { sameQuery } from './query'

interface Repair {
  suite: string
  query: string
}

class Repairs {
  #done = $state.raw<Repair[]>([])
  readonly #is = (one: Repair, query: string) => one.suite === (live.suite?.path ?? '') && sameQuery(one.query, query)

  /** Whether the object map has another query now, instead of this one. */
  has(query: string): boolean {
    return this.#done.some((one) => this.#is(one, query))
  }
  /** `now` stands for `was` in the object map. */
  note(was: string, now: string): void {
    const others = this.#done.filter((one) => !this.#is(one, was) && !this.#is(one, now))
    this.#done = [...others, { suite: live.suite?.path ?? '', query: was }]
  }
}
export const repairs = new Repairs()
