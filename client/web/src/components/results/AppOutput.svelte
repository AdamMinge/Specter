<script lang="ts">
  // What the application printed during a test; asked for only when somebody wants to read it.
  import * as api from '../../lib/api'
  import { attempt } from '../../lib/ui.svelte'
  import Icon from '../icons/Icon.svelte'

  let { run, test }: { run: string; test: string } = $props()

  let text = $state<string | null>(null)
  let open = $state(false)

  async function toggle() {
    open = !open
    if (open && text === null) text = (await attempt(() => api.output(run, test)))?.text ?? null
    if (text === null) open = false
  }
</script>

<div class="output">
  <button class="link" type="button" aria-expanded={open} onclick={toggle}>
    <Icon name={open ? 'chevron-down' : 'chevron-right'} size={12} /> What the application printed
  </button>
  {#if open && text !== null}
    <!-- svelte-ignore a11y_no_noninteractive_tabindex (it scrolls, also with the keys) -->
    <pre tabindex="0" aria-label="What the application printed during {test}">{text.trimEnd() || '(only empty lines)'}</pre>
  {/if}
</div>

<style>
  .output {
    padding: var(--space-1) var(--space-3);
    font-size: var(--text-s);
  }
  .link {
    display: inline-flex;
    align-items: center;
    gap: var(--space-1);
    color: var(--text-muted);
  }
  pre {
    max-height: 16rem;
    margin: var(--space-1) 0 0;
    padding: var(--space-2) var(--space-3);
    overflow: auto;
    border: 1px solid var(--border);
    border-radius: var(--radius-s);
    background: var(--surface-inset);
    font-size: var(--text-xs);
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
</style>
