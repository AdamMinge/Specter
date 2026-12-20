<script lang="ts">
  // What is in a table, a list, a tree, a combo box or a tab bar, and checks of it: a cell, all of it, some columns.
  import { untrack } from 'svelte'
  import { add } from '../lib/actions'
  import { Entries, isRow, type Line, type Row } from '../lib/entries.svelte'
  import { plural } from '../lib/format'
  import type { Item, Selected } from '../lib/types'
  import { ui } from '../lib/ui.svelte'
  import Icon from './icons/Icon.svelte'
  import EmptyState from './ui/EmptyState.svelte'
  import VirtualList from './ui/VirtualList.svelte'

  let { object, count = $bindable() }: { object: Selected; /** How many rows are on top, once that is known. */ count?: number } = $props()

  const ROW = 26
  const COLUMN = 84 // px, the least a column gets
  const FOLLOW_MS = 1000

  // svelte-ignore state_referenced_locally (the panel makes a new view for another object)
  const entries = new Entries(object.id)
  let list = $state<VirtualList<Line>>()
  let box = $state<HTMLElement>()
  let follow = $state(false)
  let at = $state.raw<{ key: string; column: number } | null>(null) // the cell one is at
  let picked = $state.raw<ReadonlySet<number>>(new Set()) // the columns of a check

  const id = $props.id()
  const place = $derived(entries.lines.findIndex((line) => line.key === at?.key))
  const line = $derived(entries.lines[place] as Line | undefined)
  const cell = $derived(line && isRow(line) ? line.cells.find((item) => item.column === at?.column) : undefined)
  const tree = $derived(/Tree|Column/.test(object.type) || entries.lines.some((l) => isRow(l) && l.open !== null))
  const named = $derived(entries.columns.some((name) => name !== ''))
  /** Hidden columns are missing in the rows. */
  const columns = $derived.by(() => {
    const first = entries.lines.find(isRow)
    return first ? first.cells.map((item) => item.column) : entries.columns.map((_, i) => i)
  })
  const table = $derived(columns.length > 1)
  const chosen = $derived(columns.filter((column) => picked.has(column)))
  const all = $derived(chosen.length > 0 ? `Check ${plural(chosen.length, 'column')}` : tree ? 'Check top rows' : table ? 'Check table' : 'Check all')

  $effect(() => untrack(() => void entries.more()))
  $effect(() => {
    count = entries.ready && !entries.problem ? entries.count : undefined
  })
  $effect(() => {
    if (!follow) return
    let timer: ReturnType<typeof setTimeout>
    let ended = false
    const again = async () => {
      await entries.refresh()
      if (entries.problem) follow = false
      if (!ended) timer = setTimeout(again, FOLLOW_MS)
    }
    untrack(() => void again())
    return () => {
      ended = true
      clearTimeout(timer)
    }
  })

  const idOf = (item: Item, key: string) => `${id}-${key.replace(/[^\w]/g, '-')}-${item.column}`
  function choose(key: string, column: number) {
    at = { key, column }
    box?.focus({ preventScroll: true })
  }
  async function checkCell() {
    if (cell && (await add({ action: 'checkCell', args: entries.cell(cell) }, object.id)))
      ui.say(`The recording checks that this ${table ? 'cell' : 'entry'} is “${cell.text}”.`, 'done')
  }
  async function checkAll() {
    const names = chosen.map((column) => entries.column(column))
    if (await add({ action: 'checkTable', args: names.length > 0 ? { columns: names } : {} }, object.id))
      ui.say(names.length > 0 ? `The recording checks ${plural(names.length, 'column')} of it.` : `The recording checks ${tree ? 'the rows at the top' : 'all of it'}.`, 'done')
  }
  const pick = (column: number) => (picked = new Set(picked.has(column) ? [...picked].filter((c) => c !== column) : [...picked, column]))

  function go(to: number, column = at?.column ?? columns[0] ?? 0) {
    const next = entries.lines[Math.max(0, Math.min(to, entries.lines.length - 1))]
    if (!next) return
    at = { key: next.key, column }
    list?.show(entries.lines.indexOf(next))
  }
  function onkeydown(event: KeyboardEvent) {
    if (event.target !== event.currentTarget) return
    const page = list?.rowsInView() ?? 10
    const row: Row | null = line && isRow(line) ? line : null
    const column = columns.indexOf(at?.column ?? -1)
    const keys: Record<string, () => void> = {
      ArrowDown: () => go(place + 1),
      ArrowUp: () => go(Math.max(0, place - 1)),
      PageDown: () => go(place + page),
      PageUp: () => go(place - page),
      Home: () => go(0),
      End: () => go(entries.lines.length - 1),
      ArrowRight: () => {
        if (row?.open === false && column === 0) void entries.toggle(row, true)
        else go(Math.max(0, place), columns[Math.min(column + 1, columns.length - 1)])
      },
      ArrowLeft: () => {
        if (column > 0) go(place, columns[column - 1])
        else if (row?.open) void entries.toggle(row, false)
        else if (row && row.depth > 0) go(entries.lines.findLastIndex((l, i) => i < place && l.depth === row.depth - 1))
      },
      Enter: () => {
        if (line && !isRow(line)) void entries.more(line.parent)
        else if (row) void entries.toggle(row)
      },
      F7: () => void checkCell(),
    }
    if (!keys[event.key] || event.altKey || event.ctrlKey || event.metaKey) return
    event.preventDefault()
    keys[event.key]()
  }
  /** The rest comes when one gets there. */
  function reached(_: HTMLElement, parent: string) {
    void entries.more(parent)
  }
</script>

<div class="entries">
  <div class="bar">
    <label class="follow" title="Ask again every second, to see what changes in the application"><input type="checkbox" bind:checked={follow} /> Follow</label>
    <button class="icon-btn" type="button" aria-label="Read the entries again" title="Read the entries again" onclick={() => entries.refresh()}><Icon name="refresh" size={14} /></button>
    <div class="checks">
      <button class="btn small" type="button" disabled={!cell} title={cell ? `Put a check into the recording that this is “${cell.text}” (F7)` : `Choose ${table ? 'a cell' : 'an entry'} first`} onclick={checkCell}><Icon name="checks" size={14} /> {table ? 'Check cell' : 'Check entry'}</button>
      <button class="btn small" type="button" disabled={!entries.ready || !!entries.problem} title={chosen.length > 0 ? 'Put a check of these columns into the recording' : named && table ? 'Put a check of all of it into the recording. Click names of columns to check only those.' : 'Put a check of all of it into the recording'} onclick={checkAll}><Icon name="checks" size={14} /> {all}</button>
    </div>
  </div>
  {#if entries.problem}
    <EmptyState icon="alert" title="The entries cannot be shown"><p>{entries.problem}</p></EmptyState>
  {:else if entries.ready && entries.lines.length === 0}
    <EmptyState icon="file" title="It is empty"><p>Use the application until something is in it, then read the entries again.</p></EmptyState>
  {:else if entries.ready}
    <div class="sideways">
      <!-- svelte-ignore a11y_no_noninteractive_tabindex (a grid takes the keys for its cells) -->
      <div
        class="grid"
        style:min-width="{columns.length * COLUMN}px"
        style:--columns={columns.length}
        role={tree ? 'treegrid' : 'grid'}
        tabindex="0"
        aria-label="Entries of {object.name || object.type}"
        aria-rowcount={entries.count}
        aria-activedescendant={cell && line ? idOf(cell, line.key) : undefined}
        bind:this={box}
        {onkeydown}
      >
        {#if named}
          <div class="row head" role="row">
            {#each columns as column (column)}
              <div class="cell" role="columnheader" tabindex="-1">
                <button class="ellipsis" type="button" aria-pressed={picked.has(column)} title="{entries.columns[column]}: check {picked.has(column) ? 'without it' : 'only the columns that are chosen'}" onclick={() => pick(column)}>{entries.columns[column] || column}</button>
              </div>
            {/each}
          </div>
        {/if}
        <VirtualList items={entries.lines} height={ROW} key={(l) => l.key} bind:this={list}>
          {#snippet row(item: Line)}
            {#if isRow(item)}
              <div class="row" role="row" aria-level={tree ? item.depth + 1 : undefined} aria-expanded={item.open ?? undefined}>
                {#each item.cells as c, i (c.column)}
                  <!-- svelte-ignore a11y_click_events_have_key_events (the grid takes the keys) -->
                  <div
                    id={idOf(c, item.key)}
                    class="cell"
                    class:at={item.key === at?.key && c.column === at.column}
                    class:used={c.selected}
                    class:off={!c.enabled}
                    class:picked={picked.has(c.column)}
                    role="gridcell"
                    tabindex="-1"
                    aria-selected={item.key === at?.key && c.column === at.column}
                    title="{c.text}{c.selected ? ' (selected in the application)' : ''}{c.enabled ? '' : ' (disabled)'}"
                    style:padding-left={i === 0 && tree ? `${4 + item.depth * 14}px` : undefined}
                    onclick={() => choose(item.key, c.column)}
                    ondblclick={() => i === 0 && entries.toggle(item)}
                  >
                    {#if i === 0 && tree}
                      {#if item.open === null}<span class="twig"></span>
                      {:else}
                        <button class="twig" type="button" tabindex="-1" aria-label={item.open ? 'Close' : 'Open'} onclick={(e) => { e.stopPropagation(); choose(item.key, c.column); void entries.toggle(item) }} ondblclick={(e) => e.stopPropagation()}>
                          <Icon name={item.open ? 'chevron-down' : 'chevron-right'} size={12} />
                        </button>
                      {/if}
                    {/if}
                    {#if c.checked !== null}<span class="box" class:ticked={c.checked === true}>{#if c.checked === true}<Icon name="check" size={10} title="Checked" />{:else if c.checked === 'partially'}<Icon name="dot" size={10} title="Partly checked" />{:else}<span class="visually-hidden">Not checked</span>{/if}</span>{/if}
                    <span class="ellipsis">{c.text}</span>
                  </div>
                {/each}
              </div>
            {:else}
              <div class="row more" role="row" class:at={item.key === at?.key} style:padding-left="{8 + item.depth * 14}px" use:reached={item.parent}>
                <span role="gridcell" class="muted">{item.shown} of {item.of} are here. <button class="link" type="button" tabindex="-1" onclick={() => entries.more(item.parent)}>Read more</button></span>
              </div>
            {/if}
          {/snippet}
        </VirtualList>
      </div>
    </div>
  {/if}
</div>

<style>
  .entries,
  .grid {
    display: flex;
    flex-direction: column;
    height: 100%;
    min-height: 0;
  }
  .bar {
    display: flex;
    flex: none;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-1) var(--space-2);
    padding: 5px var(--space-3);
    border-bottom: 1px solid var(--border);
    font-size: var(--text-s);
  }
  /* In a narrow pane both of them go under the rest. */
  .checks {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: var(--space-1) var(--space-2);
    margin-left: auto;
  }
  .follow {
    display: flex;
    align-items: center;
    gap: 5px;
  }
  .sideways {
    flex: 1;
    min-height: 0;
    overflow: auto hidden;
  }
  .grid:focus-visible {
    outline-offset: -2px;
  }
  /* The same columns in every row, however far its first text is moved in. */
  .row {
    display: grid;
    flex: none;
    grid-template-columns: repeat(var(--columns), minmax(0, 1fr));
    height: 26px;
    border-bottom: 1px solid var(--border);
    font-size: var(--text-s);
  }
  .row:not(.head):hover {
    background: var(--hover-bg);
  }
  .cell {
    display: flex;
    align-items: center;
    gap: 5px;
    min-width: 0;
    padding: 0 var(--space-2);
    cursor: default;
  }
  .cell + .cell {
    border-left: 1px solid var(--border);
  }
  .cell.used {
    background: var(--selected-bg);
  }
  .cell.off {
    color: var(--text-muted);
  }
  .cell.at,
  .more.at {
    background: var(--accent-soft);
    box-shadow: inset 0 0 0 1px var(--accent);
  }
  .head {
    background: var(--surface-2);
  }
  .head .cell {
    padding: 0;
  }
  .head button {
    width: 100%;
    height: 100%;
    padding: 0 var(--space-2);
    border: 0;
    background: none;
    color: var(--text-muted);
    font-size: var(--text-xs);
    font-weight: 650;
    text-align: left;
    cursor: pointer;
  }
  .head button:hover {
    color: var(--text);
  }
  .head button:focus-visible {
    outline-offset: -2px;
  }
  .head button[aria-pressed='true'] {
    background: var(--accent-soft);
    color: var(--accent);
  }
  .cell.picked:not(.at) {
    background: var(--accent-soft);
  }
  .twig {
    display: grid;
    flex: none;
    place-items: center;
    width: 14px;
    height: 100%;
    padding: 0;
    border: 0;
    background: none;
    color: var(--text-muted);
  }
  button.twig {
    cursor: pointer;
  }
  .box {
    display: grid;
    flex: none;
    place-items: center;
    width: 14px;
    height: 14px;
    border: 1px solid var(--input-border);
    border-radius: 3px;
    color: var(--text);
  }
  .box.ticked {
    border-color: var(--accent);
    color: var(--accent);
  }
  .row.more {
    display: flex;
    align-items: center;
  }
</style>
