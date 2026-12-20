<script lang="ts">
  // The runs that are kept, the newest first.
  import { dateTime, outcomes, plural } from '../../lib/format'
  import { rows } from '../../lib/rows'
  import type { Run, RunSummary } from '../../lib/types'
  import Icon from '../icons/Icon.svelte'

  let { runs, chosen, going, onchoose }: { runs: RunSummary[]; chosen: string | null; /** The one that runs now. */ going: Run | null; onchoose: (run: string) => void } = $props()

  function words(run: RunSummary): string {
    if (run.id === going?.id) return 'Running…'
    if (run.state === 'running') return 'Runs in another Specter'
    return [...(run.state === 'interrupted' ? ['Cut off'] : []), outcomes(run.counts) || 'No test has run'].join(', ')
  }
</script>

<ul class="panel runs" aria-label="Runs" use:rows={{ row: 'li', begin: '[aria-current]' }}>
  {#if going && !runs.some((run) => run.id === going.id)}
    <li><button type="button" aria-current={chosen === going.id ? 'true' : undefined} onclick={() => onchoose(going.id)}><span>Running…</span><small>{plural(going.tests.length, 'test')}</small></button></li>
  {/if}
  {#each runs as run (run.id)}
    <li>
      <button type="button" aria-current={run.id === chosen ? 'true' : undefined} onclick={() => onchoose(run.id)}>
        <span>{dateTime(run.started)}</span>
        <small class={run.state === 'running' ? '' : run.outcome}>
          {words(run)}
          {#if run.trace}<span class="trace" title="It has a picture for every step"><Icon name="camera" size={12} title="with a picture for every step" /></span>{/if}
        </small>
      </button>
    </li>
  {/each}
</ul>

<style>
  .runs {
    margin: 0;
    padding: var(--space-1) 0;
    overflow: auto;
    list-style: none;
  }
  button {
    display: grid;
    width: 100%;
    padding: var(--space-1) var(--space-3);
    border: 0;
    background: none;
    color: var(--text);
    font-size: var(--text-s);
    text-align: left;
    cursor: pointer;
  }
  button:hover {
    background: var(--hover-bg);
  }
  button[aria-current='true'] {
    background: var(--accent-soft);
    box-shadow: inset 2px 0 0 var(--accent);
  }
  button:focus-visible {
    outline-offset: -2px;
  }
  small {
    color: var(--text-muted);
  }
  small.passed {
    color: var(--tone-done-fg);
  }
  small.failed,
  small.error {
    color: var(--tone-bad-fg);
  }
  .trace {
    margin-left: var(--space-1);
    color: var(--text-muted);
  }
</style>
