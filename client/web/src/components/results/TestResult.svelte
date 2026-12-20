<script lang="ts" module>
  import type { TestDetail, TestSummary } from '../../lib/types'
  /** A test of a run; what it reported comes when it has ended. */
  export type ShownTest = TestSummary & Partial<TestDetail>
</script>

<script lang="ts">
  // One test of a run: how it ended, how that fits to the runs before, and (open) what it reported.
  import { runTests } from '../../lib/actions'
  import { attemptsOf, isProblem } from '../../lib/reported'
  import { duration, OUTCOME_TONE, OUTCOME_WORD, plural } from '../../lib/format'
  import { paceOf, trendOf } from '../../lib/history'
  import { readable } from '../../lib/query'
  import { live } from '../../lib/live.svelte'
  import type { PastRun } from '../../lib/types'
  import Icon from '../icons/Icon.svelte'
  import Place from '../Place.svelte'
  import Badge from '../ui/Badge.svelte'
  import AppOutput from './AppOutput.svelte'
  import Entries from './Entries.svelte'
  import Failure from './Failure.svelte'
  import PastRuns from './PastRuns.svelte'

  let {
    test,
    run,
    past,
    current,
    open,
    steps,
    ontoggle,
    onrun,
    onlook,
  }: {
    test: ShownTest
    /** The run that is shown. */
    run: string
    /** What became of the test in all runs, the newest first. */
    past: PastRun[]
    /** It runs now. */
    current: boolean
    open: boolean
    steps: boolean
    ontoggle: () => void
    onrun: (run: string) => void
    /** Look at the steps one by one, from this entry on; null: where it failed. */
    onlook: (at: number | null) => void
  } = $props()

  let earlier = $state(false)
  let whole = $state(false)

  const upToNow = $derived.by(() => {
    const at = past.findIndex((one) => one.run === run)
    return at < 0 ? [] : past.slice(at)
  })
  const trend = $derived(trendOf(upToNow))
  const pace = $derived(paceOf(upToNow))
  const attempts = $derived(attemptsOf(test.entries ?? []))
  const last = $derived(attempts.at(-1))
  const problems = $derived((last?.entries ?? []).filter(({ entry }) => isProblem(entry)))
  /** Beside what went wrong there is more to read. */
  const more = $derived((last?.entries.length ?? 0) - problems.length)
  /** What to know about it. Closed, the first of it stands in for the message a passed test does not have. */
  const notes = $derived([...(trend ? [`${trend.word}. ${trend.why}`] : []), ...(pace ? [`${pace.slower ? 'Slower' : 'Faster'} than usual. ${pace.why}`] : []), ...test.notes])
  const said = $derived(readable(test.message) || test.notes[0] || '')
  /** Open, the same sentence stands in its block; how many checks failed stands only here. */
  const saidBelow = $derived(open && problems.some(({ entry }) => readable(entry.text.trimEnd()) === said))
  const bad = $derived(test.outcome === 'failed' || test.outcome === 'error')
  const again = $derived(live.suite?.tests.includes(test.name) ?? false)
</script>

<article class="test" id="result-{test.name}">
  <div class="head">
    <h3>
      <button type="button" aria-expanded={open} onclick={ontoggle}>
        <Icon name={open ? 'chevron-down' : 'chevron-right'} size={14} />
        <span class="mono ellipsis" title={test.name}>{test.name}</span>
      </button>
    </h3>
    <span class="outcome">
      {#if test.outcome}<Badge tone={OUTCOME_TONE[test.outcome]}>{OUTCOME_WORD[test.outcome]}</Badge>
      {:else if current}<Badge tone="running">Running</Badge>
      {:else}<Badge tone="paused">Waiting</Badge>{/if}
    </span>
    <span class="took">
      {#if test.outcome && test.outcome !== 'skipped'}<span class="muted">{duration(test.duration)}</span>{/if}
    </span>
    <span class="said ellipsis">
      {#if trend}<span class="trend {trend.tone}" title={trend.why}>{trend.word}</span>{/if}
      {#if pace}<span class="trend {pace.slower ? 'attention' : 'done'}" title={pace.why}>{pace.slower ? 'Slower' : 'Faster'} than usual</span>{/if}
      {#if said && !saidBelow}<span class:bad title={said}>{said}</span>{/if}
    </span>
    <PastRuns test={test.name} {past} {run} {onrun} />
    <span class="tools" data-cell="tools">
      <button class="icon-btn" type="button" aria-label="Timeline of {test.name}" title="Timeline: look at it step by step" disabled={!test.entries?.length} onclick={() => onlook(null)}><Icon name="timeline" size={14} /></button>
      <button class="icon-btn" type="button" aria-label="Run {test.name} again" title="Run it again" disabled={live.busy || !again} onclick={() => runTests([test.name])}><Icon name="refresh" size={14} /></button>
    </span>
  </div>
  {#if open}
    <div class="body">
      {#if notes.length > 0}
        <ul class="notes" aria-label="Notes">{#each notes as note, i (i)}<li>{note}</li>{/each}</ul>
      {/if}
      {#if attempts.length > 1}
        <button class="link earlier" type="button" aria-expanded={earlier} onclick={() => (earlier = !earlier)}>
          <Icon name={earlier ? 'chevron-down' : 'chevron-right'} size={12} />
          {attempts.length === 2 ? 'Attempt 1' : `Attempts 1 to ${attempts.length - 1}`}, {plural(attempts.slice(0, -1).reduce((sum, one) => sum + one.problems, 0), 'problem')}
        </button>
        {#if earlier}
          {#each attempts.slice(0, -1) as attempt (attempt.number)}
            <h4>Attempt {attempt.number}</h4>
            <Entries {run} test={test.name} entries={attempt.entries} {steps} {onlook} />
          {/each}
        {/if}
        <h4>Attempt {last?.number}</h4>
      {/if}
      {#each problems as placed (placed.at)}<Failure {run} test={test.name} {placed} onlook={more > 0 ? () => onlook(placed.at) : undefined} />{/each}
      {#if problems.length > 0 && more > 0}
        {@const open = whole || steps}
        <button class="link earlier" type="button" aria-expanded={open} disabled={steps} onclick={() => (whole = !whole)}>
          <Icon name={open ? 'chevron-down' : 'chevron-right'} size={12} /> All it reported, {plural(last!.entries.length, 'line')}
        </button>
        {#if open}<Entries {run} test={test.name} entries={last!.entries} {steps} told {onlook} />{/if}
      {:else if last && problems.length === 0}<Entries {run} test={test.name} entries={last.entries} {steps} {onlook} />{/if}
      {#if test.outcome === 'skipped'}<p class="nothing muted">Its file says SKIP{test.message ? `: ${test.message}` : ''}. Take that out to run it again.</p>
      {:else if test.outcome === 'stopped' && !test.entries?.length}<p class="nothing muted">{test.message || 'It was stopped before it did anything.'}</p>
      {:else if test.entries && problems.length === 0 && bad}
        <p class="nothing bad">{readable(test.message)} {#if test.file}<Place file={test.file} line={test.line} />{/if}</p>
      {/if}
      {#if test.output}<AppOutput {run} test={test.name} />{/if}
    </div>
  {/if}
</article>

<style>
  .test {
    border-bottom: 1px solid var(--border);
    font-size: var(--text-s);
  }
  /* The same columns in every row, so that the marks of the runs stand under each other. */
  .head {
    position: sticky;
    z-index: 1;
    top: 0;
    display: grid;
    grid-template-columns: clamp(7rem, 22%, 17rem) 5rem 4.500rem minmax(3rem, 1fr) auto auto;
    gap: var(--space-2);
    align-items: center;
    min-height: 32px;
    padding: 2px var(--space-3);
    background: var(--surface);
  }
  h3 {
    min-width: 0;
  }
  h3 button {
    display: flex;
    align-items: center;
    gap: 6px;
    max-width: 100%;
    padding: 0;
    border: 0;
    background: none;
    color: var(--text);
    font-weight: 500;
    cursor: pointer;
  }
  .outcome {
    display: flex;
  }
  .took {
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
  .trend {
    margin-right: var(--space-2);
    font-weight: 500;
  }
  .trend.bad,
  .bad {
    color: var(--tone-bad-fg);
  }
  .trend.done {
    color: var(--tone-done-fg);
  }
  .trend.attention {
    color: var(--tone-attention-fg);
  }
  .trend.paused {
    color: var(--text-muted);
  }
  .said {
    color: var(--text-muted);
  }
  .tools {
    display: flex;
  }
  .body {
    padding-bottom: var(--space-2);
  }
  .notes {
    margin: 0 0 var(--space-1);
    padding: 0 var(--space-3) 0 calc(var(--space-3) + 20px);
    list-style: none;
    color: var(--text-muted);
    overflow-wrap: anywhere;
  }
  .earlier {
    display: inline-flex;
    align-items: center;
    gap: var(--space-1);
    padding: 2px var(--space-3);
    color: var(--text-muted);
  }
  h4 {
    margin: var(--space-1) 0 0;
    padding: 0 var(--space-3);
    font-size: var(--text-s);
    font-weight: 650;
  }
  .nothing {
    padding: 0 var(--space-3) 0 calc(var(--space-3) + 20px);
  }
</style>
