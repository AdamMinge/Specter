<script lang="ts">
  // Asks before something that cannot be taken back. Escape and Cancel leave things as they were; Tab stays inside
  // the dialog, and the focus goes back to where it was when the dialog closes.
  import { modal } from '../lib/modal'

  let {
    title,
    message,
    confirmLabel,
    cancelLabel = 'Cancel',
    busy = false,
    problem = null,
    onconfirm,
    oncancel,
  }: {
    title: string
    message: string
    confirmLabel: string
    /** The button that leaves things as they were. */
    cancelLabel?: string
    busy?: boolean
    problem?: string | null
    onconfirm: () => void
    oncancel: () => void
  } = $props()
</script>

<div class="modal-backdrop">
  <div
    class="card dialog"
    role="dialog"
    aria-modal="true"
    aria-labelledby="confirm-title"
    aria-describedby="confirm-message"
    use:modal={{ oncancel: () => busy || oncancel() }}
  >
    <h2 id="confirm-title">{title}</h2>
    <p id="confirm-message">{message}</p>
    {#if problem}
      <p class="problem" role="alert">{problem}</p>
    {/if}
    <div class="actions">
      <button class="btn" type="button" onclick={oncancel} disabled={busy} data-autofocus>{cancelLabel}</button>
      <button class="btn danger solid" type="button" onclick={onconfirm} disabled={busy}>{confirmLabel}</button>
    </div>
  </div>
</div>

<style>
  .dialog {
    display: grid;
    gap: var(--space-3);
    width: min(28rem, calc(100vw - 2rem));
    padding: var(--space-6);
  }
  .problem {
    color: var(--tone-bad-fg);
    font-size: var(--text-m);
  }
  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-2);
  }
</style>
