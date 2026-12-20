// What became of a test in its last runs: the marks beside it, and what they mean in words.
import { dateTime, duration, plural } from './format'
import type { PastRun, Tone } from './types'

export interface Trend {
  word: string
  tone: Tone
  why: string
}

const LOOK_BACK = 10 // runs that tell how a test is nowadays
const UNSTEADY = 3 // so many changes between passed and failed among them are no pattern any more
const ENOUGH = 3 // runs, to know how long a test usually takes
const MUCH = 1.5 // times as long as usual, or that much shorter
const NOTICED_S = 1 // a shorter difference is of no interest, however large its share

const failed = (run: PastRun) => run.outcome === 'failed' || run.outcome === 'error'
const passed = (run: PastRun) => run.outcome === 'passed'

/** What the runs before say about the outcome of the first one; `past` has the newest first. */
export function trendOf(past: PastRun[]): Trend | null {
  const told = past.filter((run) => failed(run) || passed(run))
  const [now, before] = told
  if (!now || now !== past[0]) return null // it was skipped or stopped: that says nothing
  const recent = told.slice(0, LOOK_BACK)
  const changes = recent.filter((run, i) => i > 0 && failed(run) !== failed(recent[i - 1])).length
  const late = recent.filter((run) => passed(run) && run.attempts > 1).length
  if ((passed(now) && now.attempts > 1) || changes + 2 * late >= UNSTEADY) {
    const often = `It passed in ${recent.filter(passed).length} of the last ${plural(recent.length, 'run')}`
    return { word: 'Unsteady', tone: 'attention', why: `${often}${late ? `, ${late === 1 ? 'once' : `${late} times`} only at a later attempt` : ''}.` }
  }
  if (!before) return null
  if (passed(now)) return failed(before) ? { word: 'Fixed', tone: 'done', why: `It failed in the run before, ${dateTime(before.started)}.` } : null
  if (passed(before)) return { word: 'Newly failed', tone: 'bad', why: `It passed in the run before, ${dateTime(before.started)}.` }
  const good = told.findIndex(passed)
  const since = good < 0 ? told.length : good
  return {
    word: `Failed ${since} times in a row`,
    tone: 'paused',
    why: good < 0 ? 'It passed in none of the runs that are kept.' : `It passed the last time ${dateTime(told[good].started)}.`,
  }
}

/** When the first of these runs took much longer, or shorter, than the test usually does: what is usual. */
export function paceOf(past: PastRun[]): { slower: boolean; usual: number; why: string } | null {
  const steady = (run: PastRun) => passed(run) && run.attempts <= 1 // a check that fails waits first
  const [now, ...before] = past
  const times = before.filter(steady).slice(0, LOOK_BACK).map((run) => run.duration).sort((a, b) => a - b)
  if (!now || !steady(now) || times.length < ENOUGH) return null
  const usual = times[Math.floor(times.length / 2)]
  const [short, long] = [usual, now.duration].sort((a, b) => a - b)
  if (long - short < NOTICED_S || long < short * MUCH) return null
  return { slower: now.duration > usual, usual, why: `It usually takes ${duration(usual)}, as in the ${times.length} runs before.` }
}

/** The runs to show as marks, the oldest first: the newest ones, or those up to an earlier one that is looked at. */
export function marksOf(past: PastRun[], run: string, count: number): PastRun[] {
  const at = past.findIndex((one) => one.run === run)
  const end = Math.max(count, at + 1)
  return past.slice(end - count, end).reverse()
}
