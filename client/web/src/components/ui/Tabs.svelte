<script lang="ts">
  type Tab = { id: string; label: string; count?: number }

  /**
   * A row of tabs (WAI-ARIA tabs with automatic activation): one tab in the tab order, the arrow keys move between
   * them (wrapping), Home and End jump to the ends, and moving selects. The parent owns `active` and the panels;
   * `panel` is the id of the element that shows the active tab's panel (a `tabpanel` named by `${panel}-tab-<id>`).
   */
  let {
    tabs,
    active,
    onchange,
    label,
    panel,
  }: { tabs: Tab[]; active: string; onchange: (id: string) => void; label?: string; panel?: string } = $props()

  let buttons: HTMLButtonElement[] = $state([])

  function select(index: number) {
    const tab = tabs[index]
    if (!tab) return
    buttons[index]?.focus()
    if (tab.id !== active) onchange(tab.id)
  }

  function keydown(event: KeyboardEvent, index: number) {
    const count = tabs.length
    const targets: Record<string, number> = {
      ArrowRight: (index + 1) % count,
      ArrowLeft: (index - 1 + count) % count,
      Home: 0,
      End: count - 1,
    }
    const next = targets[event.key]
    if (next === undefined) return
    event.preventDefault()
    select(next)
  }
</script>

<div class="tabs" role="tablist" aria-label={label}>
  {#each tabs as tab, index (tab.id)}
    {@const selected = tab.id === active}
    <button
      bind:this={buttons[index]}
      type="button"
      role="tab"
      class="tab"
      id={panel ? `${panel}-tab-${tab.id}` : undefined}
      aria-controls={panel && selected ? panel : undefined}
      aria-selected={selected}
      tabindex={selected ? 0 : -1}
      onclick={() => select(index)}
      onkeydown={(event) => keydown(event, index)}
    >
      {tab.label}
      {#if tab.count !== undefined}<span class="count">{tab.count}</span>{/if}
    </button>
  {/each}
</div>

<style>
  .tabs {
    display: flex;
    gap: var(--space-1);
    border-bottom: 1px solid var(--border);
    overflow-x: auto;
    scrollbar-width: none;
  }
  .tab {
    position: relative;
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-2) var(--space-3);
    border: 0;
    border-radius: var(--radius-s) var(--radius-s) 0 0;
    background: transparent;
    color: var(--text-muted);
    font-size: var(--text-m);
    font-weight: 450;
    white-space: nowrap;
    cursor: pointer;
    transition: color var(--dur-fast) var(--ease);
  }
  .tab::after {
    content: '';
    position: absolute;
    inset: auto var(--space-2) -1px;
    height: 2px;
    border-radius: 2px;
    background: var(--accent-gradient);
    opacity: 0;
    transform: scaleX(0.6);
    transition:
      opacity var(--dur) var(--ease),
      transform var(--dur) var(--ease);
  }
  .tab:hover {
    color: var(--text);
  }
  .tab[aria-selected='true'] {
    color: var(--text);
    font-weight: 600;
  }
  .tab[aria-selected='true']::after {
    opacity: 1;
    transform: none;
  }
  .count {
    min-width: 1.5em;
    padding: 0 6px;
    border-radius: var(--radius-pill);
    background: var(--surface-2);
    color: var(--text-muted);
    font-size: var(--text-xs);
    font-variant-numeric: tabular-nums;
    text-align: center;
  }
  .tab[aria-selected='true'] .count {
    background: var(--accent-soft);
    color: var(--accent);
  }
</style>
