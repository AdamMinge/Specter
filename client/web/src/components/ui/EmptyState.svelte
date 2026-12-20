<script lang="ts">
  import type { Snippet } from 'svelte'
  import Icon from '../icons/Icon.svelte'
  import type { IconName } from '../icons/icons'

  /** What a panel shows when it has nothing yet: an icon, a short title and an optional explanation. */
  let { icon, title, children }: { icon: IconName; title: string; children?: Snippet } = $props()
</script>

<div class="empty">
  <span class="mark"><Icon name={icon} size={20} /></span>
  <p class="title">{title}</p>
  {#if children}<div class="body">{@render children()}</div>{/if}
</div>

<style>
  .empty {
    display: grid;
    justify-items: center;
    gap: var(--space-2);
    padding: var(--space-8) var(--space-4);
    text-align: center;
    color: var(--text-muted);
  }
  .mark {
    display: grid;
    place-items: center;
    width: 44px;
    height: 44px;
    margin-bottom: var(--space-1);
    border: 1px solid var(--border-strong);
    border-radius: var(--radius-m);
    background: var(--surface-2);
    box-shadow: var(--inset-hi);
    color: var(--accent);
  }
  .title {
    color: var(--text);
    font-weight: 600;
  }
  .body {
    max-width: 32rem;
    font-size: var(--text-s);
  }
</style>
