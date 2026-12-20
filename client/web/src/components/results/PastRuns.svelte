<script lang="ts">
  // What became of a test in its last runs, as small marks; each of them leads to its run.
  import { dateTime, duration, OUTCOME_ICON, OUTCOME_WORD } from '../../lib/format'
  import { marksOf } from '../../lib/history'
  import { readable } from '../../lib/query'
  import type { Outcome, PastRun } from '../../lib/types'
  import Icon from '../icons/Icon.svelte'
  import type { IconName } from '../icons/icons'

  let { test, past, run, onrun }: { test: string; /** The newest first. */ past: PastRun[]; /** The one that is shown. */ run: string; onrun: (run: string) => void } = $props()

  const COUNT = 10
  // What passed is quiet, what failed stands out; every outcome has a shape of its own.
  const ICONS: Record<Outcome, IconName> = { ...OUTCOME_ICON, passed: 'dot' }

  /** It passed, but not at once. */
  const late = (one: PastRun) => one.outcome === 'passed' && one.attempts > 1

  const marks = $derived(marksOf(past, run, COUNT))
  const words = (one: PastRun) =>
    `${OUTCOME_WORD[one.outcome]}${one.attempts > 1 ? ` at attempt ${one.attempts}` : ''}, ${dateTime(one.started)}${one.outcome === 'skipped' ? '' : `, ${duration(one.duration)}`}${one.message ? `: ${readable(one.message)}` : ''}`
</script>

<!-- The list of tests has the arrow keys. -->
<!-- svelte-ignore a11y_interactive_supports_focus (the marks in it have the focus) -->
<div class="marks" role="toolbar" aria-label="The last runs of {test}" data-cell="runs">
  {#each marks as one (one.run)}
    <button type="button" class={one.outcome} class:late={late(one)} aria-current={one.run === run ? 'true' : undefined} aria-label={words(one)} title={words(one)} onclick={() => onrun(one.run)}>
      <Icon name={late(one) ? 'refresh' : ICONS[one.outcome]} size={one.outcome === 'failed' ? 13 : late(one) ? 11 : 12} />
    </button>
  {/each}
</div>

<style>
  .marks {
    display: flex;
    flex: none;
    justify-content: flex-end;
  }
  button {
    display: grid;
    place-items: center;
    width: 17px;
    height: 20px;
    padding: 0;
    border: 1px solid transparent;
    border-radius: 4px;
    background: none;
    color: var(--text-muted);
    cursor: pointer;
  }
  button:hover {
    background: var(--surface-3);
  }
  button[aria-current='true'] {
    border-color: var(--input-border);
    background: var(--surface-2);
  }
  button:focus-visible {
    outline-offset: 0;
  }
  .passed {
    color: var(--tone-done-fg);
  }
  .late {
    color: var(--tone-attention-fg);
  }
  .failed,
  .error {
    color: var(--tone-bad-fg);
  }
</style>
