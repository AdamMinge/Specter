// What a test reported, in the order one reads it: by attempts, by cases, and with the pictures around a step.
import { levelOf } from './format'
import type { Entry } from './types'
import type { PictureCheck } from './ui.svelte'

export interface Placed {
  entry: Entry
  /** Its place among all entries of the test: what `api.acceptPicture` asks for. */
  at: number
}
export interface Attempt {
  number: number
  entries: Placed[]
  problems: number
}
/** The entries of one `m.case`, or (without a name) those between them. */
export interface Case {
  name: string
  entries: Placed[]
  problems: number
}

export const isProblem = (entry: Entry) => entry.kind === 'fail' || entry.kind === 'error'
const problems = (entries: Placed[]) => entries.filter(({ entry }) => isProblem(entry)).length

/** What the application says for its makers only. */
const CHATTER = new Set(['debug', 'info'])
/** What one wants to see only when one asks for every step. */
export const isStep = (entry: Entry) => entry.kind === 'step' || (entry.kind === 'app' && CHATTER.has(levelOf(entry.detail)))

export function attemptsOf(entries: Entry[]): Attempt[] {
  const found: Attempt[] = []
  entries.forEach((entry, at) => {
    const last = found.at(-1)
    if (last?.number === entry.attempt) last.entries.push({ entry, at })
    // a later attempt begins with a line that only says so
    else found.push({ number: entry.attempt, entries: entry.attempt > 1 && entry.kind === 'section' ? [] : [{ entry, at }], problems: 0 })
  })
  return found.map((attempt) => ({ ...attempt, problems: problems(attempt.entries) }))
}

export function casesOf(entries: Placed[]): Case[] {
  const found: Case[] = []
  for (const placed of entries) {
    const { entry } = placed
    const begins = entry.case !== '' && entry.kind === 'section' && entry.text === entry.case
    if (begins || found.at(-1)?.name !== entry.case) found.push({ name: entry.case, entries: [], problems: 0 })
    if (!begins) found.at(-1)!.entries.push(placed)
  }
  return found.map((one) => ({ ...one, problems: problems(one.entries) }))
}

/** A `checkPicture` that failed: it has pictures of its own to compare. */
export const isPictureCheck = (entry: Entry) => entry.kind === 'fail' && entry.picture_name !== '' && entry.image !== null

/** The pictures of such an entry, and where it is in the results. */
export const checkOf = (run: string, test: string, { entry, at }: Placed): PictureCheck => ({
  run, test, entry: at, name: entry.picture_name, actual: entry.image!, expected: entry.expected, difference: entry.difference,
})

/** How the application looked before and after every entry, as far as there are pictures. */
export function picturesOf(entries: Placed[]): { before: string | null; after: string | null }[] {
  let last: string | null = null
  return entries.map(({ entry }) => {
    const before = last
    // That of a `checkPicture` or a screenshot may be of one object only: it says nothing about the next step.
    if (isProblem(entry) && entry.image && !isPictureCheck(entry)) last = entry.image
    else if (entry.kind === 'step') last = entry.image
    else if (entry.kind === 'screenshot') return { before, after: entry.image }
    return { before, after: last }
  })
}
