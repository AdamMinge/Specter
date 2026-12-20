<script lang="ts">
  // A modal form: a title, what it asks, what went wrong, and its buttons. Enter in a field submits it.
  import type { Snippet } from 'svelte'
  import { modal } from '../../lib/modal'

  let {
    title,
    submit,
    busy = false,
    disabled = false,
    problem = '',
    wide = false,
    broad = false,
    also,
    onsubmit,
    onclose,
    oncancel,
    children,
  }: {
    title: string
    /** What the main button says. */
    submit: string
    busy?: boolean
    disabled?: boolean
    problem?: string
    wide?: boolean
    /** Wider still: two halves side by side. */
    broad?: boolean
    /** Another thing the form can do. */
    also?: { label: string; disabled?: boolean; run: () => void }
    onsubmit: () => void
    onclose: () => void
    /** Ends what the dialog waits for; without it, Cancel waits too. */
    oncancel?: () => void
    children: Snippet
  } = $props()

  const id = $props.id()
  const leave = () => (busy ? oncancel?.() : onclose())
</script>

<div class="modal-backdrop">
  <div class="card" class:wide class:broad role="dialog" aria-modal="true" aria-labelledby={id} use:modal={{ oncancel: leave }}>
  <form
    class="dialog"
    onsubmit={(event) => {
      event.preventDefault()
      if (!busy && !disabled) onsubmit()
    }}
  >
    <h2 {id}>{title}</h2>
    <div class="content">{@render children()}</div>
    {#if problem}<p class="banner error" role="alert">{problem}</p>{/if}
    <div class="actions">
      <button class="btn" type="button" onclick={leave} disabled={busy && !oncancel}>Cancel</button>
      {#if also}<button class="btn" type="button" disabled={busy || disabled || also.disabled} onclick={also.run}>{also.label}</button>{/if}
      <button class="btn primary" type="submit" disabled={busy || disabled}>{submit}</button>
    </div>
  </form>
  </div>
</div>

<style>
  .card {
    width: min(32rem, calc(100vw - 2rem));
  }
  .card.wide {
    width: min(44rem, calc(100vw - 2rem));
  }
  .card.broad {
    width: min(60rem, calc(100vw - 2rem));
  }
  .dialog {
    display: flex;
    flex-direction: column;
    gap: var(--space-4);
    max-height: calc(100vh - 2rem);
    padding: var(--space-6);
  }
  .content {
    display: grid;
    gap: var(--space-4);
    min-height: 0;
    /* room for the focus rings of the fields */
    margin: -4px;
    padding: 4px;
    overflow: auto;
  }
  .banner {
    font-size: var(--text-s);
    overflow-wrap: anywhere;
  }
  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-2);
  }
</style>
