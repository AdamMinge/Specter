// What the debugger shows: where the script stands, the values one looks at, and the breakpoints of the suite.
import * as api from './api'
import { files } from './files.svelte'
import { keep, kept } from './kept'
import { live, onMessage } from './live.svelte'
import type { Evaluated, Frame, PlacedBreakpoint } from './types'
import { attempt, messageOf } from './ui.svelte'

/** Between two pauses the script runs for a moment: what is shown stays that long, so that nothing flickers. */
const STAYS_MS = 400
const MAX_ANSWERS = 20
const MAX_HISTORY = 50

export interface Answer {
  id: number
  expression: string
  /** null: it is being asked for. */
  value: Evaluated | null
}
export interface SuiteBreakpoint extends PlacedBreakpoint {
  file: string
}

class Debug {
  /** Where the script stands, or stood a moment ago. */
  stack = $state.raw<Frame[]>([])
  reason = $state('')
  /** Why the condition of the breakpoint there could not be told. */
  problem = $state('')
  /** The frame one looks at, from the innermost one. */
  frame = $state(0)
  /** It runs on: what is shown is of the pause before. */
  old = $state(false)
  /** Grows with every pause: values are asked for anew. */
  pause = $state(0)
  /** The script has been paused since it was started: the debugger stays until it ends. */
  #came = $state(false)
  /** The user has closed it since. */
  #closed = $state(false)
  #open = $state(kept('debug.open', false))
  #watches = $state.raw<string[]>(kept('debug.watches', []))
  values = $state.raw<Record<string, Evaluated>>({})
  answers = $state.raw<Answer[]>([])
  /** What was asked for, the newest last. */
  #history: string[] = kept('debug.history', [])
  #answer = 0
  #timer: ReturnType<typeof setTimeout> | undefined

  get shown(): boolean {
    return this.#open || (this.#came && !this.#closed)
  }
  /** Shown also while no script is paused. */
  get open(): boolean {
    return this.#open
  }
  set open(open: boolean) {
    this.#open = open
    keep('debug.open', open)
  }
  /** Show it or not. Closed while a script is paused, it stays so until that has ended. */
  toggle(): void {
    const open = !this.shown
    this.open = open
    if (!open) this.#closed = true
  }
  get paused(): boolean {
    return live.script.state === 'paused'
  }
  /** The script is paused, or was a moment ago and probably is again in a moment: after a step. */
  get standing(): boolean {
    return this.stack.length > 0
  }
  get history(): readonly string[] {
    return this.#history
  }
  get place(): Frame | null {
    return this.stack[this.frame] ?? null
  }

  /** The script's state has come. */
  follow(): void {
    const { state, stack, reason, problem } = live.script
    if (state === 'paused') {
      const again = this.#came && !this.old // the same pause, told once more
      this.stack = stack
      this.reason = reason
      this.problem = problem
      if (again) return
      clearTimeout(this.#timer)
      this.old = false
      this.#came = true
      this.frame = 0
      this.pause++
      void this.#look()
    } else if (state === 'idle') {
      clearTimeout(this.#timer)
      this.#clear()
      this.old = this.#came = this.#closed = false
    } else if (this.#came && !this.old) {
      this.old = true
      this.#timer = setTimeout(() => this.#clear(), STAYS_MS)
    }
  }
  #clear(): void {
    this.stack = []
    this.values = {}
    this.reason = this.problem = ''
  }

  choose(frame: number): void {
    this.frame = frame
    void this.#look()
  }

  // ---- values ------------------------------------------------------------------------

  /** The value where the script stands; one that cannot be had says why. Null: the script has gone on meanwhile. */
  async value(expression: string): Promise<Evaluated | null> {
    const { pause, frame } = this
    if (!this.paused) return null
    let value: Evaluated
    try {
      value = await api.evaluate(expression, frame)
    } catch (error) {
      value = { ok: false, text: messageOf(error), type: '', plain: null }
    }
    return pause === this.pause && frame === this.frame && this.paused ? value : null
  }

  /** Ask for the value of an expression once; false: there is nothing to ask, as no script is paused. */
  ask(expression: string): boolean {
    if (!this.paused) return false
    const wanted = expression.trim()
    if (wanted) void this.#ask(wanted)
    return true
  }
  async #ask(wanted: string): Promise<void> {
    this.#history = [...this.#history.filter((other) => other !== wanted), wanted].slice(-MAX_HISTORY)
    keep('debug.history', this.#history)
    const id = ++this.#answer
    this.answers = [{ id, expression: wanted, value: null }, ...this.answers].slice(0, MAX_ANSWERS)
    const value = (await this.value(wanted)) ?? { ok: false, text: 'The script went on before there was an answer.', type: '', plain: null }
    this.answers = this.answers.map((answer) => (answer.id === id ? { ...answer, value } : answer))
  }
  clearAnswers(): void {
    this.answers = []
  }

  /** Expressions whose values are shown at every pause. */
  get watches(): readonly string[] {
    return this.#watches
  }
  watch(expression: string): void {
    const wanted = expression.trim()
    if (!wanted || this.#watches.includes(wanted)) return
    this.#keepWatches([...this.#watches, wanted])
    void this.#look([wanted])
  }
  unwatch(expression: string): void {
    this.#keepWatches(this.#watches.filter((other) => other !== expression))
  }
  #keepWatches(watches: string[]): void {
    this.#watches = watches
    keep('debug.watches', watches)
  }
  async #look(watches: readonly string[] = this.#watches): Promise<void> {
    for (const watch of watches) {
      const value = await this.value(watch)
      if (value === null) return // the next pause asks for all of them
      this.values = { ...this.values, [watch]: value }
    }
  }

  // ---- breakpoints -----------------------------------------------------------------------

  /** Those of the files that are there, in their order. */
  get breakpoints(): SuiteBreakpoint[] {
    const names = [...(live.suite?.files.map((file) => file.name) ?? []), ...files.gone]
    return names.flatMap((file) => (live.breakpoints[file] ?? []).map((point) => ({ ...point, file })))
  }
  async set(file: string, points: { line: number; condition: string }[]): Promise<void> {
    const text = files.isDirty(file) ? files.buffers[file].text : undefined
    await attempt(() => api.setBreakpoints(file, points.map(({ line, condition }) => ({ line, condition })), text))
  }
  async remove({ file, line }: { file: string; line: number }): Promise<void> {
    await this.set(file, (live.breakpoints[file] ?? []).filter((point) => point.line !== line))
  }
  async setCondition(file: string, line: number, condition: string): Promise<void> {
    const others = (live.breakpoints[file] ?? []).filter((point) => point.line !== line)
    await this.set(file, [...others, { line, condition: condition.trim() }])
  }
}

export const debug = new Debug()

onMessage((message) => {
  if (message.type === 'script') debug.follow()
})
