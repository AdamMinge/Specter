// What was changed in the object map from this window: it rewrites files of the suite, so it can be taken back, one after
// the other, for as long as the window is open.
import * as api from './api'
import { files } from './files.svelte'
import { live } from './live.svelte'
import { repairs } from './repairs.svelte'
import { attempt } from './ui.svelte'

export interface Change {
  suite: string
  /** What was changed, for the button that takes it back. */
  text: string
  back: () => Promise<unknown>
}

const MAP = 'names.py'

class NameChanges {
  #done = $state.raw<Change[]>([])
  /** Of the suite that is open. */
  #here = $derived(this.#done.filter((change) => change.suite === live.suite?.path))

  get last(): Change | undefined {
    return this.#here.at(-1)
  }

  #note(text: string, back: Change['back']): Change {
    const change = { suite: live.suite?.path ?? '', text, back }
    this.#done = [...this.#done, change]
    return change
  }

  async query(symbol: string, was: string, now: string): Promise<Change> {
    await api.changeName(symbol, { query: now })
    repairs.note(was, now)
    return this.#note(`another query for ${symbol}`, async () => {
      await api.changeName(symbol, { query: was })
      repairs.note(now, was)
    })
  }

  async rename(symbol: string, to: string): Promise<Change> {
    await api.changeName(symbol, { rename: to })
    return this.#note(`${symbol} is called ${to}`, () => api.changeName(to, { rename: symbol }))
  }

  async remove(symbol: string): Promise<Change> {
    const before = await api.readFile(MAP)
    await api.removeName(symbol)
    const { etag } = await api.readFile(MAP) // so that nothing is replaced that was written into the file since
    return this.#note(`${symbol} is removed`, () => api.writeFile(MAP, before.text, etag))
  }

  /** Take back a change, the last one by itself. What cannot be taken back any more is told, and forgotten. */
  async undo(change = this.last): Promise<void> {
    if (!change || !this.#done.includes(change) || !(await files.saveAll())) return
    this.#done = this.#done.filter((one) => one !== change)
    await attempt(change.back)
  }
}

export const nameChanges = new NameChanges()
