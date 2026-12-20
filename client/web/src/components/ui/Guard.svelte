<script lang="ts">
  // A fault in one part of the window stays in that part: without this, nothing on the page would answer any more.
  import type { Snippet } from 'svelte'
  import { live } from '../../lib/live.svelte'
  import EmptyState from './EmptyState.svelte'

  let { name, children }: { name: string; children: Snippet } = $props()

  const told = (error: unknown) => (error instanceof Error ? error.message : String(error))
  /** Try again with every change of the suite: what cannot be shown often stands in one of its files. */
  function retry(reset: () => void) {
    let first = true
    $effect(() => {
      void live.suite
      if (!first) reset()
      first = false
    })
  }
</script>

<svelte:boundary onerror={(error) => console.error(error)}>
  {@render children()}
  {#snippet failed(error, reset)}
    {retry(reset)}
    <div class="failed" role="alert">
      <EmptyState icon="alert" title="“{name}” cannot be shown">
        <p>The rest of the window works on. The fault: <span class="mono">{told(error)}</span></p>
        <p><button class="btn small" type="button" onclick={reset}>Try again</button></p>
      </EmptyState>
    </div>
  {/snippet}
</svelte:boundary>

<style>
  .failed {
    width: 100%;
    height: 100%;
    overflow: auto;
    background: var(--surface);
  }
  p + p {
    margin-top: var(--space-3);
  }
</style>
