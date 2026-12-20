<script lang="ts">
  // The object map: the names the tests use, and the queries that find the objects.
  import { tick, untrack } from 'svelte'
  import { editQuery, openPlace, showObject } from '../lib/actions'
  import * as api from '../lib/api'
  import { files } from '../lib/files.svelte'
  import { plural } from '../lib/format'
  import { live } from '../lib/live.svelte'
  import { nameChanges } from '../lib/nameChanges.svelte'
  import { inWords, restOf, typeOf } from '../lib/query'
  import { enterRows, rows } from '../lib/rows'
  import { selection } from '../lib/selection.svelte'
  import type { NameEntry } from '../lib/types'
  import { attempt, messageOf, ui } from '../lib/ui.svelte'
  import Icon from './icons/Icon.svelte'
  import EmptyState from './ui/EmptyState.svelte'

  let names = $state.raw<NameEntry[]>([])
  let problem = $state('')
  let filter = $state('')
  let list = $state<HTMLElement>()
  /** The name that is typed anew. */
  let editing = $state<string | null>(null)

  const search = $derived(live.namesSearch)
  /** What a whole search has found: while one goes on, the rows stay where they are. */
  let settled = $state.raw<Record<string, number>>({})
  $effect.pre(() => {
    if (!search.looking) settled = search.found
  })
  const isBroken = (entry: NameEntry, found = search.found) => (found[entry.symbol] ?? 1) !== 1
  const broken = $derived(names.filter((entry) => isBroken(entry)).length)
  /** What is broken comes first: that is what one has to do something about. */
  const shown = $derived(
    names
      .filter((n) => `${n.symbol} ${inWords(n.query)} ${restOf(n.query)} ${n.query}`.toLowerCase().includes(filter.trim().toLowerCase()))
      .toSorted((a, b) => Number(isBroken(b, settled)) - Number(isBroken(a, settled))),
  )

  $effect(() => {
    if (!live.suite) return
    let wanted = true
    api.names().then(
      (list) => {
        if (!wanted) return
        names = list
        problem = ''
      },
      (error) => wanted && (problem = messageOf(error)),
    )
    return () => (wanted = false)
  })
  // The panel is opened: look for the objects, but not while something else has the application. The server looks only for
  // what it does not know yet.
  const look = $derived(ui.panel === 'names' && live.connected && !live.busy && names.length > 0)
  /** What is looked for: it can change here, in the editor, with a recording that is saved, and by an assistant. */
  const wanted = $derived(names.map((entry) => `${entry.symbol} ${entry.query}`).join('\n'))
  $effect(() => {
    void wanted
    if (look) api.checkNames(false).catch(() => {}) // nobody has asked for it
  })

  /** Files with unsaved changes would be in conflict with what this changes in them. */
  async function change<T>(work: () => Promise<T>): Promise<T | undefined> {
    editing = null
    return (await files.saveAll()) ? attempt(work) : undefined
  }
  /** Have a name stand for the selected object from now on. */
  async function repair(entry: NameEntry) {
    const object = selection.detail
    if (!object) return
    const was = typeOf(entry.query)
    if (was && was !== typeOf(object.query)) {
      const yes = await ui.ask({
        title: `Use another kind of object for ${entry.symbol}?`,
        message: `${entry.symbol} is a ${was}, and the selected object is a ${object.type}. The tests that use ${entry.symbol} may do something else then.`,
        confirm: 'Use it',
      })
      if (!yes) return
    }
    const done = await change(() => nameChanges.query(entry.symbol, entry.query, object.query))
    if (done) ui.say(`${entry.symbol} finds the selected ${object.type} now.`, 'done', { label: 'Undo', run: () => void nameChanges.undo(done) })
  }
  function commit(entry: NameEntry, text: string) {
    if (editing === null) return
    editing = null
    if (text !== entry.symbol && text !== '') void change(() => nameChanges.rename(entry.symbol, text))
  }
  /** The name that was typed with the keys, as it was and as it is to be: its row is another one then, and the focus goes along. */
  let typed: string[] = []
  function takeFocus(button: HTMLElement, symbol: string) {
    void tick().then(() => {
      if (typed.includes(symbol) && document.activeElement === document.body) button.focus()
    })
  }
  async function remove(entry: NameEntry) {
    if (entry.uses > 0) {
      const yes = await ui.ask({
        title: `Remove ${entry.symbol}?`,
        message: `The tests use it in ${plural(entry.uses, 'place')}. They fail without it.`,
        confirm: 'Remove it',
      })
      if (!yes) return
    }
    const done = await change(() => nameChanges.remove(entry.symbol))
    if (done) ui.say(`${entry.symbol} is removed.`, 'done', { label: 'Undo', run: () => void nameChanges.undo(done) })
  }
  function infilter(event: KeyboardEvent) {
    if (event.key !== 'ArrowDown') return
    event.preventDefault()
    enterRows(list)
  }
  function keys(event: KeyboardEvent & { currentTarget: HTMLInputElement }) {
    if (event.key === 'Enter') {
      typed = [editing ?? '', event.currentTarget.value.trim()]
      event.currentTarget.blur()
    } else if (event.key === 'Escape') {
      typed = [editing ?? '']
      editing = null
    }
  }
  const focus = (input: HTMLInputElement) => {
    input.focus()
    input.select()
  }
  const says = (count: number | undefined) =>
    count === undefined ? '' : count < 0 ? 'Not a query' : count === 0 ? 'Not there' : count === 1 ? 'Found' : `${count} objects`
</script>

<section class="panel" aria-label="Object map">
  {#if !live.suite}
    <EmptyState icon="target" title="No suite is open">
      <p>The object map belongs to a suite: it gives every object the tests use a name.</p>
    </EmptyState>
  {:else}
    <div class="panel-bar">
      <input class="input compact filter" type="search" placeholder="Filter" aria-label="Filter the object map" bind:value={filter} onkeydown={infilter} />
      {#if search.looking}
        <button class="btn small" type="button" onclick={() => attempt(api.stopCheckingNames)}><Icon name="stop" size={14} /> Stop</button>
        <progress max={search.total} value={search.done} aria-label="Looking for the names"></progress>
        <span class="note muted ellipsis">{search.done} of {search.total}{broken > 0 ? `, ${broken} not as they should be` : ''}</span>
      {:else}
        <button class="btn small" type="button" disabled={!live.connected || live.testing || live.script.state !== 'idle' || names.length === 0} title={live.connected ? 'Look for every object in the application as it is now' : 'Connect to the application first'} onclick={() => attempt(() => api.checkNames(true))}><Icon name="search" size={14} /> Find all in the application</button>
        {#if search.total > 0}
          <span class="note muted ellipsis" role="status">
            {#if search.problem}{search.problem}{/if}
            {#if search.done < search.total}Looked for {search.done} of {search.total} names.{/if}
            {#if broken > 0}{plural(broken, 'query does', 'queries do')} not find exactly one object now.
            {:else if search.done === search.total}Every query finds exactly one object.{/if}
          </span>
        {/if}
      {/if}
      <span class="grow"></span>
      <button class="icon-btn" type="button" aria-label={nameChanges.last ? `Undo: ${nameChanges.last.text}` : 'Undo'} title="{nameChanges.last ? `Undo: ${nameChanges.last.text}` : 'Nothing to undo'} (Ctrl+Z)" disabled={!nameChanges.last} onclick={() => nameChanges.undo()}><Icon name="undo" /></button>
      <button class="btn small quiet" type="button" onclick={() => openPlace('names.py', 1)}>Open names.py</button>
    </div>
    {#if problem}<p class="banner error" role="alert">{problem} <button class="link" type="button" onclick={() => openPlace('names.py', 1)}>Open the file</button></p>{/if}
    <div class="panel-body">
      {#if names.length === 0 && !problem}
        <EmptyState icon="target" title="The object map is empty"><p>Objects come into it when a recording is saved.</p></EmptyState>
      {:else if names.length > 0}
        <table bind:this={list} use:rows={{ row: 'tbody tr' }}>
          <thead><tr><th class="symbol">Name</th><th>What it finds</th><th class="uses">Used</th><th class="state">In the application</th><th class="tools" class:wide={broken > 0}><span class="visually-hidden">Actions</span></th></tr></thead>
          <tbody>
            {#each shown as entry (entry.symbol)}
              {@const count = search.found[entry.symbol]}
              {@const rest = restOf(entry.query)}
              <tr class:broken={isBroken(entry)}>
                <td class="mono">
                  {#if editing === entry.symbol}
                    <input class="input compact mono" spellcheck="false" aria-label="Name of {entry.symbol}" value={entry.symbol} use:focus onkeydown={keys} onblur={(event) => commit(entry, event.currentTarget.value.trim())} />
                  {:else}
                    <button class="value ellipsis" type="button" title="{entry.symbol}&#10;Click to change it" use:takeFocus={entry.symbol} onclick={() => (editing = entry.symbol)}>{entry.symbol}</button>
                  {/if}
                </td>
                <td>
                  <button class="value ellipsis" type="button" title="{entry.query}&#10;Click to change it" onclick={() => editQuery(entry.symbol, entry.query)}>{inWords(entry.query)}{#if rest}<span class="muted">, {rest}</span>{/if}</button>
                </td>
                <td class="uses">{entry.uses === 0 ? 'not used' : entry.uses}</td>
                <td class="state" class:good={count === 1} class:bad={count !== undefined && count !== 1}>{says(count)}</td>
                <td class="tools">
                  <button class="icon-btn" type="button" aria-label="Show {entry.symbol}" title="Select the object in the tree" disabled={!live.connected} onclick={() => showObject(entry.query)}><Icon name="target" size={14} /></button>
                  {#if isBroken(entry)}
                    <button class="btn small" type="button" aria-label="Use the selected object for {entry.symbol}" title={selection.detail ? `Have ${entry.symbol} find ${selection.detail.name || selection.detail.type}, which is selected in the tree` : 'Select the object in the tree first, or pick it in the application'} disabled={!selection.detail} onclick={() => repair(entry)}>Use the selected object</button>
                  {:else}
                    <button class="icon-btn" type="button" aria-label="Use the selected object for {entry.symbol}" title="Have it find the object that is selected in the tree" disabled={!selection.detail} onclick={() => repair(entry)}><Icon name="refresh" size={14} /></button>
                  {/if}
                  <button class="icon-btn" type="button" aria-label="Remove {entry.symbol}" title="Remove it" onclick={() => remove(entry)}><Icon name="trash" size={14} /></button>
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
      {/if}
    </div>
  {/if}
</section>

<style>
  .filter {
    width: 12rem;
  }
  .note {
    font-size: var(--text-s);
  }
  progress {
    width: 8rem;
    accent-color: var(--accent);
  }
  .banner {
    margin: var(--space-2) var(--space-3);
    font-size: var(--text-s);
  }
  table {
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
    font-size: var(--text-s);
  }
  th {
    position: sticky;
    z-index: 1;
    top: 0;
    padding: var(--space-1) var(--space-3);
    background: var(--surface);
    color: var(--text-muted);
    font-weight: 500;
    text-align: left;
  }
  tbody tr {
    border-top: 1px solid var(--border);
  }
  tbody tr:hover {
    background: var(--hover-bg);
  }
  td {
    height: 28px;
    padding: 0 var(--space-2);
  }
  .symbol {
    width: 22%;
  }
  .uses {
    width: 5.5rem;
    color: var(--text-muted);
  }
  .state {
    width: 9rem;
  }
  .good {
    color: var(--tone-done-fg);
  }
  .bad {
    color: var(--tone-bad-fg);
  }
  .tools {
    width: 6.5rem;
    white-space: nowrap;
    text-align: right;
  }
  .tools.wide {
    width: 16.5rem;
  }
  td.tools > * {
    vertical-align: middle;
  }
  .value {
    display: block;
    width: 100%;
    padding: 3px 6px;
    border: 1px solid transparent;
    border-radius: var(--radius-s);
    background: none;
    color: var(--text);
    font: inherit;
    text-align: left;
    cursor: text;
  }
  .value:hover {
    border-color: var(--input-border);
    background: var(--input-bg);
  }
</style>
