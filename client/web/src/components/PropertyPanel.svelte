<script lang="ts">
  // All about the selected object: what it is, its properties (as they change) and its methods.
  import { check, checkMissing, checkPicture, chooseCheck } from '../lib/actions'
  import * as api from '../lib/api'
  import { live } from '../lib/live.svelte'
  import { copyText } from '../lib/clipboard'
  import { hasEntries } from '../lib/entries.svelte'
  import { enterRows, rows as rowKeys } from '../lib/rows'
  import { selection } from '../lib/selection.svelte'
  import { attempt, ui } from '../lib/ui.svelte'
  import EntriesView from './EntriesView.svelte'
  import Icon from './icons/Icon.svelte'
  import Menu from './Menu.svelte'
  import MethodRow from './MethodRow.svelte'
  import PropertyRow from './PropertyRow.svelte'
  import EmptyState from './ui/EmptyState.svelte'
  import Tabs from './ui/Tabs.svelte'

  let wanted = $state<'properties' | 'methods' | 'entries'>('properties')
  let filter = $state('')
  let list = $state<HTMLElement>()
  let rows = $state<number>() // in the table whose entries are shown

  const SLOW_MS = 250 // a blink: what was there before may stay so long

  const detail = $derived(selection.detail)
  /** What the panel has: until the selected object is read, the rows of the one before. */
  const shown = $derived(detail ?? selection.before?.detail ?? null)
  /** Its name and its type are known from the tree. */
  const about = $derived.by(() => {
    void live.treeVersion // the tree itself is not watched
    return detail ?? (selection.id === null ? undefined : live.tree.nodes.get(selection.id)) ?? { name: '', type: 'Object' }
  })
  const entries = $derived(shown !== null && hasEntries(shown))
  /** From a table to a button and back, one finds the entries again. */
  const tab = $derived(wanted === 'entries' && !entries ? 'properties' : wanted)
  const matches = (name: string) => name.toLowerCase().includes(filter.trim().toLowerCase())
  const properties = $derived((shown?.properties ?? []).filter((p) => matches(p.name)))
  // Several can have the same name and parameters that have none, so it is the place in the list that tells them apart.
  const allMethods = $derived(selection.methods ?? selection.before?.methods)
  const methods = $derived((allMethods ?? []).map((method, at) => ({ method, at })).filter((m) => matches(m.method.name)))

  const old = $derived(tab === 'methods' ? selection.methods === null : detail === null)
  let slow = $state(false)
  $effect(() => {
    if (!old || selection.id === null) return
    const timer = setTimeout(() => (slow = true), SLOW_MS)
    return () => {
      clearTimeout(timer)
      slow = false
    }
  })

  function intoList(event: KeyboardEvent) {
    if (event.key !== 'ArrowDown' || tab !== 'properties') return
    event.preventDefault()
    enterRows(list)
  }
  function copyQuery() {
    if (!detail) return
    if (copyText(detail.query)) ui.say('The query is copied.', 'done')
    else ui.say('The query could not be copied.', 'error')
  }
  async function call(name: string, args: Parameters<typeof api.callMethod>[2]) {
    const id = selection.id
    if (id && (await attempt(() => api.callMethod(id, name, args)))) ui.say(`${name} was called.`, 'done')
  }
</script>

<section class="panel" aria-label="Selected object">
  {#if selection.id === null || selection.problem}
    <div class="panel-bar"><h2 class="eyebrow">Selected object</h2></div>
    {#if selection.problem}
      <EmptyState icon="alert" title="It cannot be shown"><p>{selection.problem}</p></EmptyState>
    {:else}
      <EmptyState icon="settings" title="Properties and methods"><p>Select an object to see and change them, and to put checks into a recording.</p></EmptyState>
    {/if}
  {:else}
    <div class="about">
      <div class="title">
        <h2 class="ellipsis">{about.name || about.type}</h2>
        {#if about.name}<span class="type mono ellipsis">{about.type}</span>{/if}
        <span class="grow"></span>
        <button class="icon-btn" type="button" aria-label="Copy the query" title="Copy the query that finds this object" disabled={!detail} onclick={copyQuery}>
          <Icon name="copy" />
        </button>
        <button class="btn small" type="button" title="Put a check into the recording that this object exists (F7)" disabled={!live.connected || !detail} onclick={() => check()}>
          <Icon name="checks" size={14} /> Check exists
        </button>
        <Menu
          label="Other checks of this object"
          align="right"
          items={[
            { label: 'It does not exist', icon: 'x', detail: 'any more', disabled: !live.connected || !detail, action: () => void checkMissing() },
            { label: 'It looks like this…', icon: 'camera', disabled: !live.connected || !detail, action: checkPicture },
            { label: 'Its properties…', icon: 'settings', detail: 'several at once', disabled: !live.connected || !detail, action: () => chooseCheck() },
          ]}
        />
      </div>
      <p class="path mono ellipsis" title={detail?.path}>{detail ? detail.path || '(outermost object)' : ' '}</p>
    </div>
    <div class="tabs">
      <Tabs
        label="About the object"
        panel="object-panel"
        tabs={[
          { id: 'properties', label: 'Properties', count: shown?.properties.length },
          { id: 'methods', label: 'Methods', count: allMethods?.length },
          ...(entries ? [{ id: 'entries', label: 'Entries', count: tab === 'entries' ? rows : undefined }] : []),
        ]}
        active={tab}
        onchange={(id) => (wanted = id as typeof wanted)}
      />
      {#if tab !== 'entries'}<input class="input compact filter" type="search" placeholder="Filter" aria-label="Filter {tab} by name" bind:value={filter} onkeydown={intoList} />{/if}
    </div>
    <div class="body">
      <!-- What is old is hidden and not taken away: the list stays where one has scrolled to. -->
      {#if slow}<p class="reading muted" role="status">Reading…</p>{/if}
      <div class="panel-body" class:old style:visibility={slow ? 'hidden' : undefined} id="object-panel" role="tabpanel" aria-labelledby="object-panel-tab-{tab}" inert={old}>
        {#if !shown}
          <!-- nothing was selected before -->
        {:else if tab === 'properties'}
          <table bind:this={list} use:rowKeys={{ row: 'tr' }}>
            <colgroup><col style:width="42%" /><col /><col style:width="56px" /></colgroup>
            <thead class="visually-hidden"><tr><th>Name</th><th>Value</th><th>Check</th></tr></thead>
            <tbody>
              {#each properties as property (property.name)}
                <PropertyRow {property} object={shown.id} onset={(object, value) => selection.setProperty(object, property.name, value)} oncheck={() => check(property)} onchoose={() => chooseCheck(property.name)} />
              {/each}
            </tbody>
          </table>
        {:else if tab === 'entries'}
          {#key shown.id}<EntriesView object={shown} bind:count={rows} />{/key}
        {:else}
          <!-- The rows have what was typed for the methods of this object. -->
          {#key allMethods}
            {#each methods as { method, at } (at)}
              <MethodRow {method} oncall={(args) => call(method.name, args)} />
            {/each}
          {/key}
        {/if}
        {#if shown && tab !== 'entries' && filter && (tab === 'properties' ? properties : methods).length === 0}
          <p class="none muted">No {tab} match “{filter}”.</p>
        {/if}
      </div>
    </div>
  {/if}
</section>

<style>
  .about {
    flex: none;
    padding: var(--space-2) var(--space-3);
  }
  .title {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    min-height: 28px;
  }
  .title h2 {
    font-size: var(--text-m);
  }
  .title .type {
    flex-shrink: 9999; /* the name is what one looks for: it gives way last */
    color: var(--text-muted);
    font-size: var(--text-s);
  }
  .grow {
    flex: 1;
  }
  .path {
    color: var(--text-muted);
    font-size: var(--text-xs);
  }
  /* In a narrow pane the filter goes under the tabs, not over them. */
  .tabs {
    display: flex;
    flex: none;
    flex-wrap: wrap;
    align-items: center;
    padding-right: var(--space-3);
    border-bottom: 1px solid var(--border);
  }
  .tabs > :global([role='tablist']) {
    flex: 999 0 auto;
    border-bottom: 0;
  }
  .tabs .filter {
    flex: 1 1 7rem;
    width: auto;
    min-width: 0;
    margin: 5px 0;
  }
  .body {
    position: relative;
    display: flex;
    flex: 1;
    flex-direction: column;
    min-height: 0;
  }
  .old {
    opacity: 0.5;
  }
  .reading {
    position: absolute;
    padding: var(--space-4);
    font-size: var(--text-s);
  }
  table {
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
  }
  .none {
    padding: var(--space-4);
    font-size: var(--text-s);
  }
</style>
