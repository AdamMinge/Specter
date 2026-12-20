<script lang="ts">
  // A part of the debugger that can be closed; it stays so between runs.
  import type { Snippet } from 'svelte'
  import { keep, kept } from '../lib/kept'
  import Icon from './icons/Icon.svelte'

  let { name, title, count = 0, tools, children }: { name: string; title: string; count?: number; tools?: Snippet; children: Snippet } = $props()

  // svelte-ignore state_referenced_locally
  let open = $state(kept(`debug.${name}`, true))
  const id = $props.id()
  function toggle() {
    open = !open
    keep(`debug.${name}`, open)
  }
</script>

<section aria-labelledby={id}>
  <div class="head">
    <button class="eyebrow" type="button" {id} aria-expanded={open} onclick={toggle}>
      <Icon name={open ? 'chevron-down' : 'chevron-right'} size={12} />{title}{#if count > 0}<span class="count">{count}</span>{/if}
    </button>
    {@render tools?.()}
  </div>
  {#if open}{@render children()}{/if}
</section>

<style>
  section {
    padding-bottom: var(--space-1);
  }
  .head {
    display: flex;
    align-items: center;
    min-height: 28px;
    padding-right: var(--space-1);
  }
  .head button.eyebrow {
    display: flex;
    flex: 1;
    align-items: center;
    gap: var(--space-1);
    min-width: 0;
    padding: var(--space-1) var(--space-2);
    border: 0;
    background: none;
    cursor: pointer;
  }
  .count {
    margin-left: var(--space-1);
    letter-spacing: 0;
  }
</style>
