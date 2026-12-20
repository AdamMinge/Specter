// How tests are run from this window, beside what the suite says. It holds for every way to start them, so what is on
// is shown at every "Run".
import type { RunOptions } from './api'
import type { IconName } from '../components/icons/icons'
import { keep, kept } from './kept'

export const TIMES = ['never', 'once', 'twice', '3 times']
export const times = (count: number) => TIMES[count] ?? `${count} times`

export interface Choice {
  text: string
  icon: IconName
  off: () => void
}

class RunChoices {
  #trace = $state(kept('run.trace', false))
  #retries = $state<number | null>(kept('run.retries', null))
  /** `checkPicture` saves the pictures it compares with. For one run only: it replaces files. */
  renew = $state(false)

  /** A picture for every step. */
  get trace(): boolean {
    return this.#trace
  }
  set trace(on: boolean) {
    this.#trace = on
    keep('run.trace', on)
  }
  /** How often a test that failed is run again; null: as the suite says. */
  get retries(): number | null {
    return this.#retries
  }
  set retries(count: number | null) {
    this.#retries = count
    keep('run.retries', count)
  }

  /** What is on, in words. */
  get on(): Choice[] {
    const choices: Choice[] = []
    if (this.trace) choices.push({ text: 'A picture for every step', icon: 'camera', off: () => (this.trace = false) })
    if (this.retries !== null) {
      const text = this.retries === 0 ? 'Failed tests are not tried again' : `Failed tests are tried again ${times(this.retries)}`
      choices.push({ text, icon: 'refresh', off: () => (this.retries = null) })
    }
    if (this.renew) choices.push({ text: 'Renews the pictures', icon: 'alert', off: () => (this.renew = false) })
    return choices
  }
  /** As the server takes it; without what is off. */
  get options(): RunOptions {
    return {
      ...(this.trace && { trace: true }),
      ...(this.retries !== null && { retries: this.retries }),
      ...(this.renew && { update_pictures: true }),
    }
  }
}

export const runChoices = new RunChoices()
