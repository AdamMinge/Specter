<script lang="ts">
  // A path to type, or to choose in the system's dialog where there is Specter's own window.
  import * as api from '../../lib/api'
  import { attempt, ui } from '../../lib/ui.svelte'

  let {
    label,
    kind,
    value = $bindable(),
    placeholder = '',
    hint = '',
    autofocus = false,
    dialogs = ui.dialogs,
  }: {
    label: string
    kind: 'app' | 'library' | 'folder'
    value: string
    placeholder?: string
    hint?: string
    autofocus?: boolean
    dialogs?: boolean
  } = $props()

  async function browse() {
    const answer = await attempt(() => api.choose(kind, value))
    if (answer?.path) value = answer.path
  }
</script>

<div class="field" class:with-button={dialogs}>
  <label>
    <span class="name">{label}</span>
    <input class="input mono" type="text" spellcheck="false" autocomplete="off" {placeholder} bind:value data-autofocus={autofocus || undefined} />
  </label>
  {#if dialogs}<button class="btn" type="button" onclick={browse}>Browse…</button>{/if}
  {#if hint}<small>{hint}</small>{/if}
</div>

<style>
  .field.with-button {
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: end;
    gap: var(--space-1) var(--space-2);
  }
  label {
    display: grid;
    gap: var(--space-1);
  }
  .name {
    font-weight: 500;
  }
  small {
    grid-column: 1 / -1;
  }
</style>
