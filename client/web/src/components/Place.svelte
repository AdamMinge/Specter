<script lang="ts">
  // "test_login.py:12": a link when the editor can show it.
  import { canOpen, openPlace } from '../lib/actions'

  let { file, line }: { file: string; line: number } = $props()

  const name = $derived(file.split(/[\\/]/).at(-1) ?? file)
</script>

{#if canOpen(file)}
  <button class="link mono place" type="button" title="Show it in the editor" onclick={() => openPlace(file, line)}>{name}:{line}</button>
{:else if file}
  <span class="mono place muted" title={file}>{name}:{line}</span>
{/if}

<style>
  .place {
    font-size: var(--text-xs);
    white-space: nowrap;
  }
</style>
