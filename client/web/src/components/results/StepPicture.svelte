<script lang="ts">
  // How the application looked before or after a step, as large as there is room.
  import type { Placed } from '../../lib/reported'
  import EmptyState from '../ui/EmptyState.svelte'

  let {
    before,
    after,
    side = $bindable(),
    traced,
    now,
    onlarge,
  }: {
    before: string | null
    after: string | null
    side: 'before' | 'after'
    /** The run has a picture for every step. */
    traced: boolean
    now: Placed | undefined
    onlarge: (picture: string) => void
  } = $props()

  const picture = $derived(side === 'before' ? before : after)
  const step = $derived(now?.entry.kind === 'step')
  const why = $derived(
    !traced ? 'Only failures have a picture in this run. Run it again with pictures to see every step.'
    : side === 'before' ? 'There is none from before this.'
    : step ? 'The application could not be pictured after this step.'
    : 'Nothing was done before this.',
  )
</script>

<div class="how">
  <span class="sides" role="group" aria-label="When">
    <button class="btn small" type="button" aria-pressed={side === 'before'} title="Before it (←)" onclick={() => (side = 'before')}>Before</button>
    <button class="btn small" type="button" aria-pressed={side === 'after'} title="After it (→)" onclick={() => (side = 'after')}>After</button>
  </span>
  <span class="muted note ellipsis">{picture === null ? '' : before === after ? 'The application did not change: this is no action.' : ''}</span>
  <span class="muted keys"><kbd>↑</kbd> <kbd>↓</kbd> steps, <kbd>←</kbd> <kbd>→</kbd> before and after</span>
</div>
<div class="stage">
  {#if picture}
    <button type="button" title="Show it in its own size" onclick={() => onlarge(picture)}><img src={picture} alt="The application {side} “{now?.entry.text}”" /></button>
  {:else}
    <EmptyState icon="camera" title="No picture"><p>{why}</p></EmptyState>
  {/if}
</div>

<style>
  .how {
    display: flex;
    flex: none;
    align-items: center;
    gap: var(--space-3);
    padding: var(--space-2) var(--space-3);
  }
  .sides {
    display: flex;
    flex: none;
    gap: 2px;
  }
  .btn[aria-pressed='true'] {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .note,
  .keys {
    font-size: var(--text-s);
  }
  .keys {
    flex: none;
    margin-left: auto;
  }
  .stage {
    display: grid;
    flex: 1;
    place-items: center;
    min-height: 0;
    padding: 0 var(--space-3) var(--space-3);
  }
  button:has(img) {
    display: grid;
    place-items: center;
    width: 100%;
    height: 100%;
    min-height: 0;
    padding: 0;
    border: 0;
    background: none;
    cursor: zoom-in;
  }
  img {
    max-width: 100%;
    max-height: 100%;
    min-height: 0;
    border: 1px solid var(--border-strong);
  }
</style>
