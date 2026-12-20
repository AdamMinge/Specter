// What became of the suite's tests: the runs that are kept, and the last outcome of every test, whichever run had it.
import { untrack } from 'svelte'
import * as api from './api'
import { live } from './live.svelte'
import type { Outcome, PastRun, RunSummary } from './types'
import { messageOf, ui } from './ui.svelte'

/** How a test ended the last time. */
export interface Last {
  outcome: Outcome
  message: string
  /** When it began, in seconds since 1970. */
  at: number
  /** The run it was in; null: it was run in the open application, which is not kept. */
  run: string | null
}

export const isFailed = (outcome: '' | Outcome | undefined) => outcome === 'failed' || outcome === 'error'

class Results {
  /** The newest first. */
  runs = $state.raw<RunSummary[]>([])
  problem = $state('')
  /** What somebody asked to see; the Results panel takes it from here. */
  wanted = $state.raw<{ run: string; test: string } | null>(null)
  #kept = $state.raw<Record<string, PastRun[]>>({})
  #alone = $state.raw<Record<string, Last>>({})
  #asked = 0

  /** What became of every test in all runs, the newest first. The run that goes on is in it, as far as it has come. */
  history = $derived.by((): Record<string, PastRun[]> => {
    const { run } = live
    if (!run) return this.#kept
    const all = { ...this.#kept }
    for (const { name, outcome, started, duration, attempts, message } of run.tests) {
      if (!outcome || (outcome === 'stopped' && !started)) continue // it has had no turn
      const now: PastRun = { run: run.id, outcome, started, duration, attempts, message }
      const before = all[name] ?? []
      all[name] = before.some((one) => one.run === run.id) ? before.map((one) => (one.run === run.id ? now : one)) : [now, ...before]
    }
    return all
  })

  #last = $derived.by(() => {
    const found = new Map<string, Last>()
    for (const [test, past] of Object.entries(this.history)) {
      // One that was stopped says nothing about the test; what is known of it from before still holds.
      const told = past.find((one) => one.outcome !== 'stopped') ?? past[0]
      if (told) found.set(test, { outcome: told.outcome, message: told.message, at: told.started, run: told.run })
    }
    for (const [test, last] of Object.entries(this.#alone)) if (last.at >= (found.get(test)?.at ?? 0)) found.set(test, last)
    return found
  })

  last(test: string): Last | null {
    return this.#last.get(test) ?? null
  }

  /** The tests of the suite that failed the last time, in a run that can be looked at. */
  failed = $derived((live.suite?.tests ?? []).filter((test) => this.#last.get(test)?.run && isFailed(this.#last.get(test)?.outcome)))

  #versions = $derived(new Map(live.suite?.files.map(({ name, version }) => [name, Number(version) / 1e9])))

  /** The test was changed after it was run: the outcome is one of another text. */
  isOld(test: string): boolean {
    const last = this.last(test)
    return last !== null && (this.#versions.get(`${test}.py`) ?? 0) > last.at
  }

  clear(): void {
    this.#asked++
    this.runs = []
    this.#kept = {}
    this.#alone = {}
    this.problem = ''
    this.wanted = null
  }

  async load(): Promise<void> {
    const mine = ++this.#asked
    try {
      const [runs, kept] = await Promise.all([api.results(), api.history()])
      if (mine !== this.#asked) return
      this.runs = runs
      this.#kept = kept
      this.problem = ''
    } catch (error) {
      if (mine === this.#asked) this.problem = messageOf(error)
    }
  }

  /** Show what the last run of a test reported. */
  show(test: string): void {
    const run = this.last(test)?.run ?? this.history[test]?.[0]?.run
    if (!run) return
    this.wanted = { run, test }
    ui.panel = 'results'
  }

  ranAlone(test: string, last: Last): void {
    this.#alone = { ...this.#alone, [test]: last }
  }
}

export const results = new Results()

/** Keep all this as it is on the server. Call it in a component, once. */
export function keepResults(): void {
  const path = $derived(live.suite?.path)
  // When a run begins, the oldest ones go. While it goes on, the page knows of it already: with many tests and many
  // runs the whole is megabytes, too much to ask for after every test.
  const run = $derived(live.run ? `${live.run.id} ${live.run.state === 'finished'}` : '')
  $effect.pre(() => {
    void path
    untrack(() => results.clear())
  })
  $effect(() => {
    void run
    if (path && live.link !== 'down') untrack(() => void results.load())
  })

  let began: { test: string; at: number } | null = null
  $effect.pre(() => {
    const { state, name, outcome, message } = live.script
    if (state !== 'idle') began = began?.test === name ? began : { test: name, at: Date.now() / 1000 }
    else if (began) {
      if (outcome && outcome !== 'stopped' && began.test === name) untrack(() => results.ranAlone(name, { outcome: outcome as Outcome, message, at: began!.at, run: null }))
      began = null
    }
  })
}
