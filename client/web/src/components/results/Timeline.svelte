<script lang="ts">
  // One test of a run, step by step: the steps in time, and how the application looked before and after the chosen one.
  import { untrack } from 'svelte'
  import { runTests } from '../../lib/actions'
  import { resultImageUrl } from '../../lib/api'
  import { attemptsOf, casesOf, checkOf, isPictureCheck, isProblem, picturesOf, type Placed } from '../../lib/reported'
  import { duration, OUTCOME_TONE, OUTCOME_WORD } from '../../lib/format'
  import { live } from '../../lib/live.svelte'
  import { modal } from '../../lib/modal'
  import type { RunDetail } from '../../lib/types'
  import { type PictureCheck as Check, ui } from '../../lib/ui.svelte'
  import Icon from '../icons/Icon.svelte'
  import Badge from '../ui/Badge.svelte'
  import EmptyState from '../ui/EmptyState.svelte'
  import Split from '../ui/Split.svelte'
  import StepPicture from './StepPicture.svelte'
  import Compare from './Compare.svelte'
  import TimelineSteps from './TimelineSteps.svelte'
  import StepWords from './StepWords.svelte'
  import TimeStrip from './TimeStrip.svelte'

  let { run, test: name, at, onclose }: { run: RunDetail; test: string; /** The entry to begin with; null: where it failed. */ at: number | null; onclose: () => void } = $props()

  const test = $derived(run.tests.find((one) => one.name === name)!)
  const attempts = $derived(attemptsOf(test.entries))
  let number = $state(untrack(() => (at === null ? attempts.at(-1) : attempts.find((one) => one.entries.some((placed) => placed.at === at)))?.number ?? 1))
  const entries = $derived(attempts.find((one) => one.number === number)?.entries ?? [])
  const cases = $derived(casesOf(entries))
  /** In the order of the list: without the lines that only name a case. */
  const order = $derived(cases.flatMap((one) => one.entries))
  const pictures = $derived(new Map(picturesOf(entries).map((pair, i) => [entries[i].at, pair])))

  const first = () => (order.find(({ entry }) => isProblem(entry)) ?? order[0])?.at ?? 0
  let chosen = $state(untrack(() => at ?? first()))
  let side = $state<'before' | 'after'>('after')

  const index = $derived(Math.max(0, order.findIndex((placed) => placed.at === chosen)))
  const now = $derived<Placed | undefined>(order[index])
  const pair = $derived((now && pictures.get(now.at)) ?? { before: null, after: null })
  const url = (image: string | null) => (image ? resultImageUrl(run.id, image) : null)
  const check = $derived<Check | null>(
    now && isPictureCheck(now.entry) ? checkOf(run.id, name, now) : null,
  )

  // The pictures beside the chosen one are fetched already, so that going through them does not stutter.
  $effect(() => {
    for (const placed of [order[index + 1], order[index - 1]]) {
      const next = placed && url(pictures.get(placed.at)?.after ?? null)
      if (next) new Image().src = next
    }
  })

  function choose(to: number) {
    chosen = to
    side = 'after'
  }
  function attempt(to: number) {
    number = to
    choose(first())
  }
  const again = () => runTests([name], { trace: true })

  const PAGE = 10
  function onkeydown(event: KeyboardEvent) {
    // The line between two pictures, and the bar between the panes, have the arrow keys for themselves.
    if (event.defaultPrevented || event.ctrlKey || event.altKey || event.metaKey || event.target instanceof HTMLInputElement) return
    const to = { ArrowDown: index + 1, ArrowUp: index - 1, PageDown: index + PAGE, PageUp: index - PAGE, Home: 0, End: order.length - 1 }[event.key]
    if (event.key === 'ArrowLeft') side = 'before'
    else if (event.key === 'ArrowRight') side = 'after'
    else if (to !== undefined && order.length > 0) choose(order[Math.max(0, Math.min(to, order.length - 1))].at)
    else return
    event.preventDefault()
  }
</script>

<div class="modal-backdrop">
  <!-- svelte-ignore a11y_interactive_supports_focus (what is in it has the focus) -->
  <div class="card" role="dialog" aria-modal="true" aria-labelledby="timeline-title" {onkeydown} use:modal={{ oncancel: onclose }}>
    <div class="bar">
      <h2 id="timeline-title" class="ellipsis">Timeline of <span class="mono">{name}</span></h2>
      {#if test.outcome}<Badge tone={OUTCOME_TONE[test.outcome]}>{OUTCOME_WORD[test.outcome]}</Badge>{/if}
      <span class="muted note">{duration(test.duration)}</span>
      {#if attempts.length > 1}
        <span class="attempts" role="group" aria-label="Attempts">
          {#each attempts as one (one.number)}
            <button class="btn small" type="button" aria-pressed={one.number === number} onclick={() => attempt(one.number)}>Attempt {one.number}{#if one.problems > 0}<span class="bad"><Icon name="x" size={12} title="failed" /></span>{/if}</button>
          {/each}
        </span>
      {/if}
      <span class="grow"></span>
      <button class="btn small" type="button" disabled={live.busy || !live.suite?.tests.includes(name)} title="Run this test again, with a picture for every step" onclick={again}><Icon name="camera" size={14} /> {run.trace ? 'Run it again' : 'Run it again with pictures'}</button>
      <button class="icon-btn" type="button" aria-label="Close" title="Close" onclick={onclose}><Icon name="x" /></button>
    </div>
    {#if order.length === 0}
      <EmptyState icon="timeline" title="This test reported nothing" />
    {:else}
      <TimeStrip {entries} {cases} {chosen} onchoose={choose} />
      <div class="main">
        <Split name="timeline" initial={360} min={220} rest={340} label="Width of the list of steps">
          {#snippet first()}<TimelineSteps {cases} {chosen} begin={entries[0].entry.t} onchoose={choose} />{/snippet}
          {#snippet second()}
            <div class="right">
              {#if check}
                <div class="check"><Compare {check} /></div>
              {:else}
                <StepPicture before={url(pair.before)} after={url(pair.after)} bind:side traced={run.trace} {now} onlarge={(picture) => (ui.picture = { url: picture, title: now?.entry.text ?? '' })} />
              {/if}
              {#if now}<StepWords {now} {check} test={name} begin={entries[0].entry.t} {onclose} />{/if}
            </div>
          {/snippet}
        </Split>
      </div>
    {/if}
  </div>
</div>

<style>
  .card {
    display: flex;
    flex-direction: column;
    width: calc(100vw - 2rem);
    height: calc(100vh - 2rem);
    overflow: hidden;
  }
  .bar {
    display: flex;
    flex: none;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-2) var(--space-3);
    border-bottom: 1px solid var(--border);
  }
  h2 {
    min-width: 4rem;
    font-size: var(--text-m);
  }
  .note {
    font-size: var(--text-s);
  }
  .bar .btn {
    flex: none;
  }
  .attempts {
    display: flex;
    gap: 2px;
    margin-left: var(--space-2);
  }
  .btn[aria-pressed='true'] {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .bad {
    color: var(--tone-bad-fg);
  }
  .grow {
    flex: 1;
  }
  .main {
    flex: 1;
    min-height: 0;
    border-top: 1px solid var(--border);
  }
  .right {
    display: flex;
    flex-direction: column;
    width: 100%;
    min-width: 0;
  }
  .check {
    display: flex;
    flex: 1;
    min-height: 0;
    padding: var(--space-3);
  }
</style>
