<script lang="ts">
  import { live } from '../lib/live.svelte'
  import { selection } from '../lib/selection.svelte'
  import type { Row } from '../lib/tree'
  import { ui } from '../lib/ui.svelte'
  import Icon from './icons/Icon.svelte'
  import EmptyState from './ui/EmptyState.svelte'
  import VirtualList from './ui/VirtualList.svelte'

  const ROW = 24

  let filter = $state('')
  let list = $state<VirtualList<Row>>()
  let tree = $state<HTMLElement>()

  /** The tree keeps the focus, not a row: a row goes away when it is far out of view, and the keys with it. */
  function choose(id: string) {
    tree?.focus({ preventScroll: true })
    void selection.select(id)
  }

  const rows = $derived.by(() => {
    void live.treeVersion // the tree itself is not watched
    return live.tree.rows(selection.opened, filter)
  })
  const count = $derived.by(() => {
    void live.treeVersion
    return live.tree.nodes.size
  })
  /** The objects that match, not those that are only on the way to them. */
  const matches = $derived(filter.trim() ? rows.filter((row) => !row.passing) : [])
  const shown = $derived(selection.pointed ?? selection.id)

  function infilter(event: KeyboardEvent) {
    if ((event.key !== 'ArrowDown' && event.key !== 'Enter') || rows.length === 0) return
    event.preventDefault()
    choose((matches[0] ?? rows[0]).node.id)
  }

  // What was selected elsewhere (picked in the application, a click on the picture) comes into view.
  let seen: string | null = null
  $effect(() => {
    const index = rows.findIndex((row) => row.node.id === shown)
    if (shown === seen || index < 0) return
    seen = shown
    list?.show(index)
  })

  function onkeydown(event: KeyboardEvent) {
    if (rows.length === 0) return
    const at = rows.findIndex((row) => row.node.id === selection.id)
    const row = rows[at] as Row | undefined
    const go = (index: number) => {
      const next = rows[Math.max(0, Math.min(index, rows.length - 1))]
      if (next.node.id !== selection.id) void selection.select(next.node.id)
    }
    const keys: Record<string, () => void> = {
      ArrowDown: () => go(at + 1),
      ArrowUp: () => go(at < 0 ? 0 : at - 1),
      PageDown: () => go(at + (list?.rowsInView() ?? 10)),
      PageUp: () => go(at - (list?.rowsInView() ?? 10)),
      Home: () => go(0),
      End: () => go(rows.length - 1),
      ArrowRight: () => {
        if (row?.open === false) selection.toggle(row.node.id, true)
        else if (row?.open) go(at + 1)
      },
      ArrowLeft: () => {
        if (row?.open && !filter) selection.toggle(row.node.id, false)
        else if (row && row.depth > 0) go(rows.findLastIndex((r, i) => i < at && r.depth === row.depth - 1))
      },
    }
    const action = keys[event.key]
    if (!action) return
    event.preventDefault()
    action()
  }
</script>

<section class="panel" aria-label="Objects">
  <div class="panel-bar">
    <h2 class="eyebrow">Objects</h2>
    {#if count > 0}<span class="muted count" title={filter.trim() ? 'Objects that match, of all' : 'Objects'}>{filter.trim() ? `${matches.length} of ${count}` : count}</span>{/if}
    <span class="grow"></span>
    <input id="find-object" class="input compact filter" type="search" placeholder="Filter" aria-label="Filter objects by name, type or text" bind:value={filter} onkeydown={infilter} />
  </div>
  {#if live.treeProblem && live.connected}<p class="banner warning" role="alert">{live.treeProblem}</p>{/if}
  {#if count === 0}
    <EmptyState icon="plug" title={live.connection.state === 'connecting' ? 'Connecting…' : live.connected ? 'Reading the objects…' : 'No application'}>
      {#if live.connection.state === 'idle' || live.connection.state === 'lost'}
        <p>Start your Qt application from here, or attach to one that is running, to see its objects.</p>
        <p class="start"><button class="btn primary" type="button" onclick={() => (ui.dialog = 'connect')}>Connect…</button></p>
      {/if}
    </EmptyState>
  {:else if rows.length === 0}
    <EmptyState icon="search" title="Nothing matches">
      <p>No object has “{filter}” in its name, type or text.</p>
    </EmptyState>
  {:else}
    <div
      bind:this={tree}
      class="tree"
      role="tree"
      tabindex="0"
      aria-label="Objects of the application"
      aria-activedescendant={selection.id ? `node-${selection.id}` : undefined}
      {onkeydown}
    >
      <VirtualList items={rows} height={ROW} key={(row) => row.node.id} bind:this={list}>
        {#snippet row(item: Row)}
          {@const { node } = item}
          <!-- svelte-ignore a11y_click_events_have_key_events, a11y_interactive_supports_focus (the tree takes the keys) -->
          <div
            id="node-{node.id}"
            class="row"
            class:selected={node.id === shown}
            class:passing={item.passing}
            class:hidden={!node.visible}
            role="treeitem"
            aria-level={item.depth + 1}
            aria-selected={node.id === selection.id}
            aria-expanded={item.open ?? undefined}
            style:padding-left="{6 + item.depth * 14}px"
            title="{node.type}{node.name ? ` “${node.name}”` : ''}{node.visible ? '' : ' (not visible)'}{node.enabled ? '' : ' (disabled)'}"
            onclick={() => choose(node.id)}
            ondblclick={() => item.open !== null && selection.toggle(node.id)}
          >
            {#if item.open === null}
              <span class="twig"></span>
            {:else}
              <button
                class="twig"
                type="button"
                tabindex="-1"
                aria-label={item.open ? 'Close' : 'Open'}
                disabled={filter !== ''}
                onclick={(event) => {
                  event.stopPropagation()
                  tree?.focus({ preventScroll: true })
                  selection.toggle(node.id)
                }}
              >
                <Icon name={item.open ? 'chevron-down' : 'chevron-right'} size={12} />
              </button>
            {/if}
            {#if node.name}<span class="name">{node.name}</span>{/if}
            <span class="type">{node.type}</span>
            {#if node.label && node.label !== node.name}<span class="label">“{node.label}”</span>{/if}
          </div>
        {/snippet}
      </VirtualList>
    </div>
  {/if}
</section>

<style>
  .count {
    flex: none;
    font-size: var(--text-xs);
    font-variant-numeric: tabular-nums;
  }
  .filter {
    flex: 0 1 11rem;
    width: auto;
    min-width: 4rem;
  }
  .banner {
    margin: var(--space-2) var(--space-3);
    padding: var(--space-2) var(--space-3);
    font-size: var(--text-s);
  }
  .start {
    margin-top: var(--space-3);
  }
  .tree {
    display: flex;
    flex: 1;
    min-height: 0;
  }
  .tree:focus-visible {
    outline-offset: -2px;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 6px;
    height: 24px;
    padding-right: var(--space-3);
    font-size: var(--text-s);
    white-space: nowrap;
    cursor: default;
  }
  .row:hover {
    background: var(--hover-bg);
  }
  .row.selected {
    background: var(--accent-soft);
    box-shadow: inset 2px 0 0 var(--accent);
  }
  .twig {
    display: grid;
    flex: none;
    place-items: center;
    width: 16px;
    height: 16px;
    padding: 0;
    border: 0;
    background: none;
    color: var(--text-muted);
  }
  .selected .name {
    font-weight: 600;
  }
  .type,
  .label {
    color: var(--text-muted);
  }
  .type {
    font-family: var(--font-mono);
    font-size: var(--text-xs);
  }
  .label {
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .passing .name,
  .passing .type {
    color: var(--text-muted);
  }
  .hidden .name {
    font-style: italic;
    color: var(--text-muted);
  }
</style>
