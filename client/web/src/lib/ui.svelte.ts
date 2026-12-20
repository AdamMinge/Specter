// What only the page knows: the open panel and dialog, messages to the user, sizes of the panes.
import { ApiError } from './api'
import { keep, kept } from './kept'
import type { RunDetail } from './types'

export type Panel = 'recorder' | 'tests' | 'results' | 'names' | 'console'
export type DialogName = 'connect' | 'suite' | 'save' | 'app' | 'settings' | 'newtest' | 'keys' | 'assistant' | 'tags' | 'step' | 'check' | 'checkpicture'

export interface Question {
  title: string
  message: string
  confirm: string
  cancel?: string
  answer: (yes: boolean) => void
}
/** A file that was changed elsewhere while its text here is not saved: which of both is to be kept; null: neither yet. */
export interface Conflict {
  name: string
  mine: string
  theirs: string
  /** It came up while saving, so that is what follows. */
  saving: boolean
  answer: (keep: 'mine' | 'theirs' | null) => void
}
export interface Toast {
  id: number
  /** Something was done, could not be done, is not as one expects, or is only told. */
  tone: 'done' | 'error' | 'warning' | 'info'
  text: string
  /** What can be done about it, as a button. */
  action?: { label: string; run: () => void }
}

// An error stays until somebody has read it: it is written nowhere else.
const TOAST_MS = { done: 4000, error: Infinity, warning: 6000, info: 5000 }
const ACTION_MS = 12_000 // long enough to read it, think, and get there
const AFTER_MS = 2000 // what would have gone while somebody was at it

export interface ShownPicture {
  url: string
  title: string
  /** Of a `checkPicture`: the entry of the results, to compare it with what was expected. */
  check?: PictureCheck
}
/** A `checkPicture` that failed: where it is in the results, and its pictures. */
export interface PictureCheck {
  run: string
  test: string
  entry: number
  name: string
  actual: string
  expected: string | null
  difference: string | null
}

class Ui {
  #panel = $state<Panel>(kept<Panel>('panel', 'recorder'))
  dialog = $state<DialogName | null>(null)
  /** The dialog that follows when the open one has done its work: a suite is wanted to save the recording into it. */
  next = $state<DialogName | null>(null)
  /** The step (its seq) that is selected in the recorder: what is added comes after it. */
  step = $state<number | null>(null)
  /** The property that the dialog for checks begins with. */
  property = $state<string | null>(null)
  question = $state.raw<Question | null>(null)
  conflict = $state.raw<Conflict | null>(null)
  toasts = $state.raw<Toast[]>([])
  /** The query of a script that found no object, or several: it is to be mended. */
  repair = $state<string | null>(null)
  /** Whose query it is, when that is known, and what to run again once it is mended. */
  repairFor = $state.raw<{ symbol?: string; again?: () => void }>({})
  /** A picture that is shown large. */
  picture = $state.raw<ShownPicture | null>(null)
  /** A test of a run whose steps are looked at one by one, and the entry to begin with. */
  timeline = $state.raw<{ run: RunDetail; test: string; at: number | null } | null>(null)
  /** The lower half has the whole window. */
  tall = $state(false)
  /** There is Specter's own window, with the system's file dialogs. */
  dialogs = $state(false)
  version = $state('')
  /** The fake application stands in for a real one: no server library is needed. */
  fake = $state(false)
  #nextToast = 1
  #held = false
  #overdue = new Set<number>()

  /** A dialog is open, whichever. */
  get modal(): boolean {
    return this.dialog !== null || this.question !== null || this.conflict !== null || this.picture !== null || this.timeline !== null || this.repair !== null
  }

  get panel(): Panel {
    return this.#panel
  }
  set panel(panel: Panel) {
    this.#panel = panel
    keep('panel', panel)
  }

  /** Ask before something that cannot be taken back; a newer question answers the older one with no. */
  ask(question: Omit<Question, 'answer'>): Promise<boolean> {
    this.question?.answer(false)
    return new Promise((resolve) => {
      this.question = {
        ...question,
        answer: (yes) => {
          this.question = null
          resolve(yes)
        },
      }
    })
  }

  /** Have the user say which text of a file is to be kept; a newer conflict leaves the older one open. */
  decide(conflict: Omit<Conflict, 'answer'>): Promise<'mine' | 'theirs' | null> {
    this.conflict?.answer(null)
    return new Promise((resolve) => {
      this.conflict = {
        ...conflict,
        answer: (keep) => {
          this.conflict = null
          resolve(keep)
        },
      }
    })
  }

  say(text: string, tone: Toast['tone'] = 'info', action?: Toast['action']): void {
    const toast = { id: this.#nextToast++, tone, text, action }
    this.toasts = [...this.toasts.filter((t) => t.text !== text), toast].slice(-4)
    const ms = Math.max(TOAST_MS[tone], action ? ACTION_MS : 0)
    if (ms < Infinity) this.#expire(toast.id, ms)
  }
  #expire(id: number, ms: number): void {
    setTimeout(() => (this.#held ? this.#overdue.add(id) : this.dismiss(id)), ms)
  }
  /** Somebody is at the messages, with the pointer or the keyboard: none of them goes away meanwhile. */
  hold(on: boolean): void {
    this.#held = on
    if (on) return
    for (const id of this.#overdue) this.#expire(id, AFTER_MS)
    this.#overdue.clear()
  }
  dismiss(id: number): void {
    this.toasts = this.toasts.filter((toast) => toast.id !== id)
  }
}

export const ui = new Ui()
export const paneSize = (name: string, fallback: number) => kept(`pane.${name}`, fallback)
export const keepPaneSize = (name: string, size: number) => keep(`pane.${name}`, size)

export function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

/** Do something the user asked for; what goes wrong is told to them. The answer is undefined then. */
export async function attempt<T>(work: () => Promise<T>): Promise<T | undefined> {
  try {
    return await work()
  } catch (error) {
    if (error instanceof ApiError && error.code === 'cancelled') return undefined // by them, so they know
    if (!(error instanceof ApiError)) console.error(error)
    ui.say(messageOf(error), 'error')
    return undefined
  }
}
