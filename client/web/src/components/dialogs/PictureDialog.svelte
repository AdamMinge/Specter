<script lang="ts">
  // A picture of the results or the console, as large as the window allows; that of a `checkPicture` beside the expected.
  import { modal } from '../../lib/modal'
  import { isTaken, takePicture, takeWords } from '../../lib/pictures.svelte'
  import type { PictureCheck } from '../../lib/ui.svelte'
  import Icon from '../icons/Icon.svelte'
  import Compare from '../results/Compare.svelte'

  let { url, title, check, onclose }: { url: string; title: string; check?: PictureCheck; onclose: () => void } = $props()
</script>

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions (Escape and the button do the same) -->
<div class="modal-backdrop" onclick={(event) => event.target === event.currentTarget && onclose()}>
  <div class="card" class:large={check} role="dialog" aria-modal="true" aria-labelledby="picture-title" use:modal={{ oncancel: onclose }}>
    <div class="bar">
      <h2 id="picture-title" class="ellipsis">{title}</h2>
      {#if check}
        <button class="btn small take" type="button" disabled={isTaken(check)} onclick={() => takePicture(check)}>{takeWords(check)}</button>
      {/if}
      <button class="icon-btn" type="button" aria-label="Close" title="Close" data-autofocus onclick={onclose}><Icon name="x" /></button>
    </div>
    <div class="content">
      {#if check}<Compare {check} />{:else}<img src={url} alt="Picture: {title}" />{/if}
    </div>
  </div>
</div>

<style>
  .card {
    display: flex;
    flex-direction: column;
    max-width: calc(100vw - 2rem);
    max-height: calc(100vh - 2rem);
  }
  .large {
    width: 90rem;
    height: 56rem;
  }
  .bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-4);
    padding: var(--space-2) var(--space-3);
    border-bottom: 1px solid var(--border);
  }
  .take {
    flex: none;
    margin-left: auto;
  }
  h2 {
    min-width: 0;
    font-size: var(--text-m);
  }
  .content {
    min-height: 0;
    padding: var(--space-3);
    overflow: auto;
  }
  .large .content {
    display: flex;
    flex: 1;
    overflow: hidden;
  }
  img {
    display: block;
    max-width: none;
  }
</style>
