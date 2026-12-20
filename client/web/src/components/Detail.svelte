<script lang="ts">
  // What is said under a message. Of a traceback that is the suite's own lines, until one asks for how the library got there.
  import { live } from '../lib/live.svelte'
  import { ownPart } from '../lib/traceback'

  let { text }: { text: string } = $props()

  let whole = $state(false)
  const part = $derived(ownPart(text.trimEnd(), live.suite?.path ?? ''))
</script>

<pre>{whole ? text.trimEnd() : part.own}</pre>
{#if part.left > 0}<button class="link" type="button" onclick={() => (whole = !whole)}>{whole ? 'Show only the lines of the suite' : 'Show the whole traceback'}</button>{/if}

<style>
  pre {
    margin: 2px 0 4px;
    padding: var(--space-1) var(--space-2);
    border-left: 2px solid var(--border-strong);
    color: var(--text-muted);
    font-size: var(--text-xs);
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
  .link {
    margin-bottom: var(--space-1);
    font-size: var(--text-xs);
  }
</style>
