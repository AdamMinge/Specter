<script lang="ts">
  import * as api from '../lib/api'
  import { copyText } from '../lib/clipboard'
  import { Following } from '../lib/following.svelte'
  import { levelOf, plural, time } from '../lib/format'
  import { live } from '../lib/live.svelte'
  import type { ConsoleLine } from '../lib/types'
  import { attempt, ui } from '../lib/ui.svelte'
  import Entry from './Entry.svelte'
  import Icon from './icons/Icon.svelte'
  import EmptyState from './ui/EmptyState.svelte'

  let steps = $state(true)
  let problems = $state(false)
  let typed = $state('')
  /** What was typed, a moment later: with thousands of lines every letter would be felt. */
  let filter = $state('')
  let test = $state('')
  let box = $state<HTMLElement>()
  let content = $state<HTMLElement>()

  const FILTER_MS = 150
  const PROBLEMS = new Set(['fail', 'error', 'result', 'stderr'])
  const LEVELS = new Set(['warning', 'critical', 'fatal', 'error']) // of what the application says of itself
  const isProblem = (line: ConsoleLine) => PROBLEMS.has(line.stream) || (line.stream === 'app' && LEVELS.has(levelOf(line.detail)))
  const tests = $derived([...new Set(live.lines.map((line) => line.test).filter(Boolean))].sort())
  /** The test whose lines are shown; '': all, also when its lines are gone. */
  const of = $derived(tests.includes(test) ? test : '')
  const has = (line: ConsoleLine, text: string) => `${line.text}\n${line.detail}\n${line.case}`.toLowerCase().includes(text)
  const lines = $derived(
    live.lines.filter(
      (line) => (problems ? isProblem(line) : steps || line.stream !== 'step') && (of === '' || line.test === of) && (filter === '' || has(line, filter)),
    ),
  )

  $effect(() => {
    const text = typed.trim().toLowerCase()
    const timer = setTimeout(() => (filter = text), text === '' ? 0 : FILTER_MS)
    return () => clearTimeout(timer)
  })

  const follow = $derived(box && new Following(box))
  $effect(() => (follow && content ? follow.watch(content) : undefined))

  function copy() {
    const text = lines.map((line) => [`${time(line.t)}  ${line.text}`, line.detail.trimEnd()].filter(Boolean).join('\n')).join('\n')
    if (copyText(text)) ui.say(`${plural(lines.length, 'line')} copied.`, 'done')
    else ui.say('The lines could not be copied.', 'error')
  }
</script>

<section class="panel" aria-label="Console">
  <div class="panel-bar">
    <input class="input compact filter" type="search" placeholder="Filter" aria-label="Filter the lines" spellcheck="false" autocomplete="off" bind:value={typed} onkeydown={(event) => event.key === 'Escape' && (typed = '')} />
    {#if tests.length > 0}
      <select class="select compact" aria-label="Lines of" title="Only what came while this test ran" value={of} onchange={(event) => (test = event.currentTarget.value)}>
        <option value="">All lines</option>
        {#each tests as name (name)}<option value={name}>{name}</option>{/each}
      </select>
    {/if}
    <label class="choice"><input type="checkbox" bind:checked={steps} disabled={problems} /> Steps</label>
    <label class="choice"><input type="checkbox" bind:checked={problems} /> Problems only</label>
    <span class="grow"></span>
    <button class="btn small quiet" type="button" disabled={lines.length === 0} title="Copy the lines that are shown" onclick={copy}><Icon name="copy" size={14} /> Copy</button>
    <button class="btn small quiet" type="button" disabled={live.lines.length === 0} onclick={() => attempt(api.clearConsole)}>
      <Icon name="trash" size={14} /> Clear
    </button>
  </div>
  <div class="place">
    <div class="panel-body" bind:this={box} role="log" aria-label="Output">
      <div bind:this={content}>
        {#if live.dropped > 0}<p class="dropped muted">{live.dropped === 1 ? 'One earlier line is' : `${live.dropped.toLocaleString('en')} earlier lines are`} not kept.</p>{/if}
        {#each lines as line (line.id)}
          <Entry
            kind={line.stream}
            text={line.text}
            detail={line.detail}
            file={line.file}
            line={line.line}
            when={time(line.t)}
            image={line.image === null ? null : api.consolePictureUrl(line.image)}
          />
        {:else}
          <EmptyState icon="terminal" title={live.lines.length > 0 ? 'Nothing of this kind' : 'Nothing yet'}>
            <p>What scripts and the application say, and what an assistant does, comes here.</p>
          </EmptyState>
        {/each}
      </div>
    </div>
    {#if follow && !follow.on && lines.length > 0}
      <button class="btn small end" type="button" title="Show the newest lines, and stay there" onclick={() => follow.toEnd()}><Icon name="chevron-down" size={14} /> To the end</button>
    {/if}
  </div>
</section>

<style>
  .filter {
    width: 12rem;
  }
  .select {
    width: auto;
    max-width: 14rem;
  }
  .place {
    position: relative;
    display: flex;
    flex: 1;
    flex-direction: column;
    min-height: 0;
  }
  .end {
    position: absolute;
    right: var(--space-5);
    bottom: var(--space-3);
    box-shadow: var(--shadow-2);
  }
  .dropped {
    padding: 2px var(--space-3);
    font-size: var(--text-xs);
  }
  .choice {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    color: var(--text-muted);
    font-size: var(--text-s);
  }
</style>
