<script lang="ts">
  // A `checkPicture` that failed: its pictures side by side, and taking the new one as right.
  import { runTests } from '../../lib/actions'
  import { resultImageUrl } from '../../lib/api'
  import { live } from '../../lib/live.svelte'
  import { isTaken, takePicture, takeWords } from '../../lib/pictures.svelte'
  import { type PictureCheck, ui } from '../../lib/ui.svelte'

  let { check, title }: { check: PictureCheck; title: string } = $props()

  const shown = $derived(
    [['Expected', check.expected], [check.expected ? 'Now' : 'Now, there is none to compare with yet', check.actual], ['What differs', check.difference]].filter(
      (one): one is [string, string] => one[1] !== null,
    ),
  )
</script>

<div class="pictures">
  {#each shown as [label, image] (label)}
    <figure>
      <figcaption>{label}</figcaption>
      <button type="button" title="Compare them large" onclick={() => (ui.picture = { url: resultImageUrl(check.run, check.actual), title, check })}>
        <img src={resultImageUrl(check.run, image)} alt="Picture, {label.toLowerCase()}: {check.name}" loading="lazy" />
      </button>
    </figure>
  {/each}
</div>
<div class="actions">
  {#if isTaken(check)}
    <span role="status">This is the picture to compare with now.</span>
    <button class="btn small" type="button" disabled={live.busy || !live.suite?.tests.includes(check.test)} onclick={() => runTests([check.test])}>Run {check.test} again</button>
  {:else}
    <button class="btn small" type="button" onclick={() => takePicture(check)}>{takeWords(check)}</button>
  {/if}
</div>

<style>
  .pictures {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-3);
    margin: var(--space-1) 0;
  }
  figure {
    min-width: 0;
    margin: 0;
  }
  figcaption {
    color: var(--text-muted);
    font-size: var(--text-xs);
  }
  figure button {
    display: block;
    padding: 0;
    border: 0;
    background: none;
    cursor: zoom-in;
  }
  img {
    display: block;
    max-width: min(15rem, 100%);
    max-height: 11rem;
    border: 1px solid var(--border-strong);
    border-radius: var(--radius-s);
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2);
    margin: var(--space-1) 0 var(--space-2);
  }
</style>
