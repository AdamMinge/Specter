<script lang="ts">
  // What became of the steps when they were replayed, with what can be done about it.
  import { fixObject } from '../lib/actions'
  import { plural } from '../lib/format'
  import { live } from '../lib/live.svelte'
  import { readable } from '../lib/query'
  import { ownPart } from '../lib/traceback'
  import type { Replay } from '../lib/types'
  import Icon from './icons/Icon.svelte'

  let { result, onshow, ondismiss }: { result: Replay; /** Go to a step. */ onshow: (seq: number) => void; ondismiss: () => void } = $props()

  const failures = $derived(result.failures)
  const placeOf = (seq: number | null) => live.events.findIndex((event) => event.seq === seq) + 1 // 0: it is not there (any more)
  const count = $derived(new Set(failures.map((f) => f.seq)).size)
</script>

{#if result.outcome === 'failed' || result.outcome === 'error'}
  <div class="banner error result" role="alert">
    <div class="said">
      <strong>{failures.some((f) => f.seq !== null) ? `The replay failed at ${plural(count, 'step')}.` : `The replay failed: ${readable(result.message)}`}</strong>
      <button class="icon-btn" type="button" aria-label="Dismiss" title="Put this away; the marks at the steps stay" onclick={ondismiss}><Icon name="x" size={12} /></button>
    </div>
    {#each failures as failure, index (index)}
      {@const at = placeOf(failure.seq)}
      <div class="failure">
        <div class="text">
          {#if at > 0}<button class="link" type="button" title="Select the step" onclick={() => onshow(failure.seq!)}>Step {at}: {readable(failure.text)}</button>{:else}{readable(failure.text)}{/if}
          {#if failure.detail}<pre>{ownPart(failure.detail, live.suite?.path ?? '').own.trimEnd()}</pre>{/if}
        </div>
        {#if failure.missing}
          <button class="btn small" type="button" title="Find the object again, and have its query say so" onclick={() => fixObject(failure.missing)}>Fix this object…</button>
        {/if}
      </div>
    {/each}
  </div>
{:else}
  <p class="banner line {result.outcome}" role="status">
    <Icon name={result.outcome === 'passed' ? 'check' : 'stop'} size={14} />
    <span>{result.outcome === 'passed' ? 'The replay passed.' : 'The replay was stopped.'}</span>
    <button class="icon-btn" type="button" aria-label="Dismiss" title="Put this away" onclick={ondismiss}><Icon name="x" size={12} /></button>
  </p>
{/if}

<style>
  .banner {
    flex: none;
    margin: var(--space-2) var(--space-3);
    padding: var(--space-2) var(--space-3);
    font-size: var(--text-s);
  }
  .result {
    display: grid;
    gap: var(--space-1);
    max-height: min(11rem, 45%);
    overflow: auto;
  }
  .said,
  .line {
    display: flex;
    align-items: center;
    gap: var(--space-2);
  }
  .said {
    justify-content: space-between;
  }
  .failure {
    display: flex;
    align-items: flex-start;
    gap: var(--space-3);
  }
  .text {
    flex: 1;
    min-width: 0;
  }
  .failure .btn {
    flex: none;
  }
  .said .icon-btn,
  .line .icon-btn {
    width: 20px;
    height: 20px;
  }
  .line {
    border-color: var(--border);
    background: var(--surface-2);
  }
  .line.passed {
    border-color: var(--tone-done-border);
    background: var(--tone-done-bg);
  }
  .line.passed > :global(svg) {
    color: var(--tone-done-fg);
  }
  .line .icon-btn {
    margin-left: auto;
  }
  pre {
    margin: 2px 0 0;
    font-size: var(--text-xs);
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
</style>
