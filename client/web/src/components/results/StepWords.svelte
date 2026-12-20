<script lang="ts">
  // Under the picture: what the chosen step was, what it said, and what can be done about it.
  import type { Placed } from '../../lib/reported'
  import { offset } from '../../lib/format'
  import { isTaken, takePicture, takeWords } from '../../lib/pictures.svelte'
  import type { PictureCheck } from '../../lib/ui.svelte'
  import Entry from '../Entry.svelte'
  import FixObject from '../FixObject.svelte'

  let { now, check, test, begin, onclose }: { now: Placed; check: PictureCheck | null; test: string; begin: number; onclose: () => void } = $props()

  const entry = $derived(now.entry)
  /** What leads to the editor leaves the timeline; an object is mended above it. */
  function left(event: MouseEvent) {
    if ((event.target as HTMLElement).closest('.place button')) onclose()
  }
</script>

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions (the buttons in it have the keys) -->
<div class="words" onclick={left}>
  {#if entry.case}<span class="case muted">{entry.case}</span>{/if}
  <Entry kind={entry.kind === 'output' ? entry.detail : entry.kind} text={entry.text.trimEnd()} detail={entry.kind === 'output' ? '' : entry.detail} file={entry.file} line={entry.line} when={offset(entry.t - begin)}>
    {#if entry.missing}<FixObject query={entry.missing} {test} />{/if}
    {#if check}
      {#if isTaken(check)}<p class="muted" role="status">This is the picture to compare with now.</p>
      {:else}<button class="btn small take" type="button" onclick={() => takePicture(check)}>{takeWords(check)}</button>{/if}
    {/if}
  </Entry>
</div>

<style>
  .words {
    flex: none;
    max-height: 40%;
    padding: var(--space-2) 0;
    overflow: auto;
    border-top: 1px solid var(--border);
  }
  .case {
    padding: 0 var(--space-3);
    font-size: var(--text-xs);
    font-weight: 650;
  }
  .take {
    margin: var(--space-1) 0;
  }
</style>
