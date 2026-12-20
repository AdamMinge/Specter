<script lang="ts">
  // The files of the suite: to open, to run, to choose several of, and what one does with a test.
  import { SvelteSet } from 'svelte/reactivity'
  import { runFresh, runTest, runTests } from '../lib/actions'
  import * as api from '../lib/api'
  import { files } from '../lib/files.svelte'
  import { dateTime, OUTCOME_ICON, OUTCOME_WORD, plural } from '../lib/format'
  import { live } from '../lib/live.svelte'
  import { readable } from '../lib/query'
  import { results } from '../lib/results.svelte'
  import { enterRows, rows } from '../lib/rows'
  import { search } from '../lib/search.svelte'
  import { matches } from '../lib/tests'
  import type { Suite } from '../lib/types'
  import { attempt, ui } from '../lib/ui.svelte'
  import TestNameDialog from './dialogs/TestNameDialog.svelte'
  import Icon from './icons/Icon.svelte'
  import Menu, { type MenuItem } from './Menu.svelte'

  let { suite }: { suite: Suite } = $props()

  let filter = $state('')
  let list = $state<HTMLElement>()
  const chosen = new SvelteSet<string>()
  /** The choice that was made last: with Shift, all from there to here. */
  let last = ''
  let menu = $state<Menu>()
  /** The test the menu is about, or was. */
  let opened = $state('')
  let naming = $state<{ test: string; copy: boolean } | null>(null)

  const current = $derived(files.current)
  const infoOf = (test: string) => suite.infos[test] ?? { tags: [], skip: null, problems: [] }
  const testOf = (file: string) => (file.startsWith('test_') ? file.slice(0, -3) : '')
  const shown = $derived(suite.files.filter(({ name }) => matches(filter, name.slice(0, -3), suite.infos[testOf(name)]?.tags ?? [])))
  const shownTests = $derived(shown.map((file) => testOf(file.name)).filter(Boolean))
  const toRun = $derived(suite.tests.filter((test) => chosen.has(test)))
  /** What can be run from here: what is chosen, or what the filter leaves. All of them run from the top of the window. */
  const run = $derived<[string, string[]] | null>(
    toRun.length > 0
      ? [`Run ${plural(toRun.length, 'chosen test')}`, toRun]
      : filter.trim() && shownTests.length < suite.tests.length
        ? [`Run ${shownTests.length === 1 ? 'the test' : `the ${shownTests.length} tests`} shown`, shownTests]
        : null,
  )
  const running = $derived(live.testing ? (live.run?.current ?? null) : live.script.state !== 'idle' ? live.script.name : null)

  /** What to know about a file that its row has no room for. */
  function about(name: string, test: string): string {
    if (!test) return ''
    if (test === running) return `${name}\nIt runs now.`
    const last = results.last(test)
    if (!last) return `${name}\nIt was not run yet.`
    const where = last.run === null ? ', in the open application' : ''
    const why = last.message ? `: ${readable(last.message)}` : ''
    return `${name}\n${OUTCOME_WORD[last.outcome]}, ${dateTime(last.at)}${where}${why}${results.isOld(test) ? '\nThe test was changed after that.' : ''}`
  }
  function infilter(event: KeyboardEvent) {
    if (event.key === 'Escape') filter = ''
    else if (event.key === 'ArrowDown') {
      event.preventDefault()
      enterRows(list)
    }
  }
  const stop = () => attempt<unknown>(live.testing ? api.stopTests : () => api.control('stop'))

  function choose(event: MouseEvent, test: string) {
    const on = (event.currentTarget as HTMLInputElement).checked
    const [from, to] = [shownTests.indexOf(last), shownTests.indexOf(test)]
    const range = event.shiftKey && from >= 0 ? shownTests.slice(Math.min(from, to), Math.max(from, to) + 1) : [test]
    for (const name of range) if (on) chosen.add(name)
      else chosen.delete(name)
    last = test
  }
  function byTag(tag: string) {
    filter = filter.trim() === `#${tag}` ? '' : `#${tag}`
  }

  async function remove(test: string) {
    const yes = await ui.ask({
      title: `Delete ${test}?`,
      message: 'The test and its recording are deleted from the disk. This cannot be undone.',
      confirm: 'Delete it',
    })
    if (yes && (await attempt(async () => (await api.deleteTest(test), true)))) files.forget(`${test}.py`)
  }
  async function discard(name: string) {
    const yes = await ui.ask({
      title: `Discard the text of ${name}?`,
      message: 'The file was deleted from the disk, and this text is only here.',
      confirm: 'Discard it',
    })
    if (yes) files.forget(name)
  }
  function openMenu(test: string, x: number, y: number) {
    opened = test
    // After this click: one beside an open menu closes it.
    setTimeout(() => menu?.openAt(x, y))
  }
  function below(event: MouseEvent, test: string) {
    const { left, bottom } = (event.currentTarget as HTMLElement).getBoundingClientRect()
    openMenu(test, left, bottom + 4)
  }
  const itemsFor = (test: string): MenuItem[] => [
    { label: 'Run in the open application', icon: 'play', disabled: live.busy, action: () => void runTest(test) },
    { label: 'Run in a fresh application', icon: 'refresh', disabled: live.busy, action: () => void runFresh(test) },
    { label: 'Show its last result', icon: 'checks', disabled: !results.history[test]?.length, action: () => results.show(test) },
    { label: 'Rename…', icon: 'edit', detail: 'F2', disabled: live.testing || live.script.state !== 'idle', action: () => (naming = { test, copy: false }) },
    { label: 'Duplicate…', icon: 'copy', action: () => (naming = { test, copy: true }) },
    { label: 'Delete…', icon: 'trash', detail: 'Delete', action: () => void remove(test) },
  ]
  function onkeydown(event: KeyboardEvent, test: string) {
    if (!test || event.ctrlKey || event.altKey || event.metaKey || event.shiftKey) return
    if (event.key === 'Delete') void remove(test)
    else if (event.key === 'F2' && !live.busy) naming = { test, copy: false }
    else return
    event.preventDefault()
  }
</script>

<div class="panel">
  <div class="panel-bar">
    <input class="input compact" type="search" aria-label="Filter the files by name or #tag" title="Part of a name, or # and a tag" placeholder="Name or #tag" spellcheck="false" autocomplete="off" bind:value={filter} onkeydown={infilter} />
    <button class="icon-btn" type="button" aria-label="Find in all files" title="Find in all files (Ctrl+Shift+F)" onclick={() => search.show()}><Icon name="search" /></button>
    <button class="icon-btn" type="button" aria-label="New test" title="New test" onclick={() => (ui.dialog = 'newtest')}><Icon name="plus" /></button>
  </div>
  {#if suite.problem}<p class="banner error" role="alert">{suite.problem}</p>{/if}
  <ul class="panel-body" class:choosing={toRun.length > 0} aria-label="Files of the suite" bind:this={list} use:rows={{ row: 'li', main: '.file', begin: '.file[aria-current]' }}>
    {#each shown as { name } (name)}
      {@const test = testOf(name)}
      {@const last = results.last(test)}
      {@const { tags, skip, problems } = infoOf(test)}
      <li class:current={name === current} oncontextmenu={(event) => test && (event.preventDefault(), openMenu(test, event.clientX, event.clientY))}>
        <div class="line">
          <span class="mark {last?.outcome ?? ''}" class:old={results.isOld(test)} data-cell="choose">
            {#if test && test === running}<span class="turning"></span>
            {:else}<Icon name={!test ? 'file' : last ? OUTCOME_ICON[last.outcome] : 'test'} size={14} />{/if}
            {#if test}<input type="checkbox" aria-label="Choose {test}" title="Choose it, to run several (Shift: all from the last one)" checked={chosen.has(test)} onclick={(event) => choose(event, test)} />{/if}
          </span>
          <button class="file" type="button" aria-current={name === current ? 'true' : undefined} title={about(name, test) || name} onclick={() => files.open(name)} onkeydown={(event) => onkeydown(event, test)}>
            <span class="ellipsis">{name}</span>
            {#if files.isChangedElsewhere(name)}<span class="wrong"><Icon name="alert" size={12} title="Not saved, and changed by another program" /></span>
            {:else if files.isDirty(name)}<span class="unsaved" title="Not saved">●</span>{/if}
          </button>
          {#if test}
            <button class="icon-btn more" type="button" aria-haspopup="menu" aria-label="More for {test}" title="Run it in a fresh application, rename, delete, and more" onclick={(event) => below(event, test)}><Icon name="chevron-down" size={12} /></button>
            {#if test === running}
              <button class="icon-btn" type="button" data-cell="run" aria-label="Stop {name}" title="Stop it" onclick={stop}><Icon name="stop" size={12} /></button>
            {:else}
              <button class="icon-btn" type="button" data-cell="run" aria-label="Run {name}" title={live.connected ? 'Run it in the open application, as it is now' : "Start the suite's application and run it there"} disabled={live.busy} onclick={() => runTest(test)}><Icon name="play" size={12} /></button>
            {/if}
          {/if}
        </div>
        {#if tags.length > 0 || skip !== null || problems.length > 0}
          <div class="about">
            {#if skip !== null}<span class="skipped" title={skip ? `It is not run: ${skip}` : 'It is not run: its file says SKIP'}>skipped</span>{/if}
            {#each new Set(tags) as tag (tag)}<button type="button" title="Show the tests with this tag" onclick={() => byTag(tag)}>#{tag}</button>{/each}
            {#if problems.length > 0}<span class="wrong" title={problems.join('\n')}><Icon name="alert" size={12} title={problems.join(' ')} /></span>{/if}
          </div>
        {/if}
      </li>
    {:else}
      {#if filter.trim()}<li class="none muted">Nothing is called “{filter.trim()}”. <button class="link" type="button" onclick={() => (filter = '')}>Show all</button></li>{/if}
    {/each}
    {#each files.gone as name (name)}
      <li class:current={name === current}>
        <div class="line">
          <span class="mark"><Icon name="alert" size={14} /></span>
          <button class="file gone" type="button" aria-current={name === current ? 'true' : undefined} title="Deleted from the disk; the text in the editor is not saved" onclick={() => files.open(name)}>
            <span class="ellipsis">{name}</span>
            <span class="unsaved">●</span>
          </button>
          <button class="icon-btn" type="button" aria-label="Discard {name}" title="Discard the text" onclick={() => discard(name)}><Icon name="x" size={12} /></button>
        </div>
      </li>
    {/each}
  </ul>
  {#if run}
    <div class="all">
      <button class="btn small" type="button" disabled={live.busy || run[1].length === 0} onclick={() => runTests(run[1])}><Icon name="play" size={14} /> {run[0]}</button>
      {#if toRun.length > 0}<button class="icon-btn" type="button" aria-label="Choose none" title="Choose none" onclick={() => chosen.clear()}><Icon name="x" size={12} /></button>{/if}
    </div>
  {/if}
</div>

<Menu bind:this={menu} opener={false} label="More for {opened}" items={itemsFor(opened)} />
{#if naming}<TestNameDialog {...naming} onclose={() => (naming = null)} />{/if}

<style>
  .panel-bar {
    gap: var(--space-1);
    padding-right: var(--space-1);
  }
  ul {
    margin: 0;
    padding: var(--space-1) 0;
    list-style: none;
  }
  li {
    position: relative;
    background: var(--surface);
  }
  li:not(.none):hover {
    background: var(--hover-bg);
  }
  li.current {
    background: var(--accent-soft);
  }
  li.current::before {
    position: absolute;
    z-index: 1;
    top: 0;
    bottom: 0;
    left: 0;
    width: 2px;
    background: var(--accent);
    content: '';
  }
  .none {
    padding: var(--space-2) var(--space-3);
    font-size: var(--text-s);
    overflow-wrap: anywhere;
  }
  .line {
    position: relative;
    display: flex;
    align-items: center;
    background: inherit;
    padding-right: var(--space-1);
  }
  /* The box to choose a test with is there when one comes near, and for all when there is a choice. */
  .mark {
    position: relative;
    display: grid;
    flex: none;
    place-items: center;
    width: 30px;
    padding-left: var(--space-2);
    color: var(--text-muted);
  }
  .mark > :global(*) {
    grid-area: 1 / 1;
  }
  .mark.passed {
    color: var(--tone-done-fg);
  }
  .mark.failed,
  .mark.error {
    color: var(--tone-bad-fg);
  }
  .mark.old > :global(svg) {
    opacity: 0.5;
  }
  .turning {
    width: 12px;
    height: 12px;
    border: 2px solid var(--accent-border);
    border-top-color: var(--accent);
    border-radius: 50%;
    animation: turn 0.9s linear infinite;
  }
  @keyframes turn {
    to {
      transform: rotate(1turn);
    }
  }
  .mark input {
    margin: 0;
    opacity: 0;
    cursor: pointer;
  }
  li:hover .mark input,
  .mark input:focus-visible,
  .choosing .mark input {
    opacity: 1;
  }
  li:hover .mark:has(input) > :global(:not(input)),
  .mark:has(input:focus-visible) > :global(:not(input)),
  .choosing .mark:has(input) > :global(:not(input)) {
    visibility: hidden;
  }
  .file {
    display: flex;
    flex: 1;
    align-items: center;
    gap: 6px;
    min-width: 0;
    height: 26px;
    padding: 0 var(--space-1) 0 2px;
    border: 0;
    background: none;
    color: var(--text);
    font-size: var(--text-s);
    text-align: left;
    cursor: pointer;
  }
  .file:focus-visible {
    outline-offset: -2px;
  }
  .file.gone .ellipsis {
    text-decoration: line-through;
  }
  /* Over the end of the name, which needs the room as long as nobody looks for them. */
  .more {
    position: absolute;
    right: calc(var(--space-1) + 26px);
    opacity: 0;
  }
  li:hover .more,
  .line:focus-within .more {
    background: var(--surface-3);
    opacity: 1;
  }
  .about {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0 var(--space-2);
    margin: -4px var(--space-2) 0 32px;
    padding-bottom: 4px;
    color: var(--text-muted);
    font-size: var(--text-xs);
  }
  .about button {
    padding: 0;
    border: 0;
    background: none;
    color: inherit;
    cursor: pointer;
  }
  .about button:hover {
    color: var(--accent);
    text-decoration: underline;
  }
  .skipped {
    color: var(--tone-waiting-fg);
  }
  .wrong {
    color: var(--tone-attention-fg);
  }
  .banner {
    margin: var(--space-2) var(--space-3);
    font-size: var(--text-s);
    overflow-wrap: anywhere;
  }
  .unsaved {
    color: var(--accent);
  }
  .all {
    display: flex;
    gap: var(--space-1);
    padding: var(--space-2) var(--space-3);
    border-top: 1px solid var(--border);
  }
  .all .btn {
    flex: 1;
    min-width: 0;
  }
</style>
