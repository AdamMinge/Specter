<script lang="ts">
  // All the keys, by where they work.
  import { KEYS } from '../../lib/keys'
  import { modal } from '../../lib/modal'
  import { ui } from '../../lib/ui.svelte'

  const close = () => (ui.dialog = null)
</script>

<div class="modal-backdrop">
  <div class="card" role="dialog" aria-modal="true" aria-labelledby="keys-title" use:modal={{ oncancel: close }}>
    <h2 id="keys-title">Keys</h2>
    <!-- svelte-ignore a11y_no_noninteractive_tabindex (it scrolls) -->
    <div class="content" tabindex="0" role="group" aria-labelledby="keys-title">
      {#each KEYS as { where, keys } (where)}
        <section>
          <h3 class="eyebrow">{where}</h3>
          <dl>
            {#each keys as item (item.does)}
              <div>
                <dt>{#each item.keys as key, i (key)}{i ? ' ' : ''}<kbd>{key}</kbd>{/each}</dt>
                <dd>{item.does}</dd>
              </div>
            {/each}
          </dl>
        </section>
      {/each}
    </div>
    <div class="actions"><button class="btn primary" type="button" data-autofocus onclick={close}>Close</button></div>
  </div>
</div>

<style>
  .card {
    display: flex;
    flex-direction: column;
    gap: var(--space-4);
    width: min(54rem, calc(100vw - 2rem));
    max-height: calc(100vh - 2rem);
    padding: var(--space-6);
  }
  .content {
    min-height: 0;
    margin: -4px;
    padding: 4px;
    overflow: auto;
    columns: 2 20rem;
    column-gap: var(--space-6);
  }
  section {
    margin-bottom: var(--space-4);
    break-inside: avoid;
  }
  dl {
    margin: var(--space-1) 0 0;
    font-size: var(--text-s);
  }
  dl div {
    display: grid;
    grid-template-columns: 8.5rem minmax(0, 1fr);
    gap: var(--space-2);
    padding: 3px 0;
    border-top: 1px solid var(--border);
  }
  dd {
    margin: 0;
  }
  .actions {
    display: flex;
    justify-content: flex-end;
  }
</style>
