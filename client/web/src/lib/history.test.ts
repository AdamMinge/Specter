import { describe, expect, it } from 'vitest'
import { marksOf, paceOf, trendOf } from './history'
import type { Outcome, PastRun } from './types'

const OUTCOMES: Record<string, Outcome> = { P: 'passed', F: 'failed', E: 'error', S: 'stopped', K: 'skipped', L: 'passed' }
/** The newest run first. P passed, F failed, E error, S stopped, K skipped, L passed at the second attempt. */
const past = (runs: string, durations: number[] = []): PastRun[] =>
  [...runs].map((letter, i) => ({
    run: `r${runs.length - i}`, started: 1000 - i, outcome: OUTCOMES[letter], duration: durations[i] ?? 1, attempts: letter === 'L' ? 2 : 1, message: '',
  }))

describe('what the runs before say', () => {
  it.each([
    ['P', undefined],
    ['F', undefined],
    ['PPPP', undefined],
    ['FPPP', 'Newly failed'],
    ['EP', 'Newly failed'],
    ['PFF', 'Fixed'],
    ['FEFPP', 'Failed 3 times in a row'],
    ['PFPFP', 'Unsteady'],
    ['L', 'Unsteady'],
    ['FLPP', 'Unsteady'],
    ['PPPPL', undefined],
    ['KFP', undefined],
    ['FSKP', 'Newly failed'],
    [`FP${'P'.repeat(9)}FPFPF`, 'Newly failed'],
    ['', undefined],
  ])('%s: %s', (runs, word) => expect(trendOf(past(runs))?.word).toBe(word))

  it('says how often it passed', () => {
    expect(trendOf(past('LFPL'))?.why).toBe('It passed in 3 of the last 4 runs, 2 times only at a later attempt.')
  })
})

describe('how long it took', () => {
  it('is told when it is much longer or shorter than usual', () => {
    expect(paceOf(past('PPPP', [6, 2, 2.2, 1.8]))).toMatchObject({ slower: true, usual: 2 })
    expect(paceOf(past('PPPP', [2, 6, 6, 6]))).toMatchObject({ slower: false, usual: 6 })
  })
  it.each([
    ['a little', 'PPPP', [2.5, 2, 2, 2]],
    ['a short time', 'PPPP', [0.9, 0.2, 0.2, 0.2]],
    ['too few runs', 'PPP', [9, 1, 1]],
    ['a failure, which waits', 'FPPP', [9, 1, 1, 1]],
    ['only passed runs to compare with', 'PFFF', [1, 9, 9, 9]],
    ['several attempts', 'LPPP', [9, 1, 1, 1]],
  ])('is of no interest: %s', (_why, runs, durations) => expect(paceOf(past(runs, durations))).toBeNull())
})

describe('the marks', () => {
  const runs = (shown: string, count: number) => marksOf(past('PPPPP'), shown, count).map((run) => run.run)
  it('are those of the newest runs, the newest at the right', () => {
    expect(runs('r5', 3)).toEqual(['r3', 'r4', 'r5'])
    expect(runs('r4', 3)).toEqual(['r3', 'r4', 'r5'])
    expect(runs('gone', 9)).toEqual(['r1', 'r2', 'r3', 'r4', 'r5'])
  })
  it('have the run that is looked at', () => expect(runs('r1', 3)).toEqual(['r1', 'r2', 'r3']))
})
