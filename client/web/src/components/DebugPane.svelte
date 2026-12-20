<script lang="ts">
  // Where a paused script is, what its values are, and the breakpoints of the suite.
  import { debug, type SuiteBreakpoint } from '../lib/debug.svelte'
  import { files } from '../lib/files.svelte'
  import type { Variable } from '../lib/types'
  import { ui } from '../lib/ui.svelte'
  import DebugSection from './DebugSection.svelte'
  import DebugValue from './DebugValue.svelte'
  import Icon from './icons/Icon.svelte'

  let { oncondition }: { /** The condition of a breakpoint is to be changed. */ oncondition: (point: SuiteBreakpoint) => void } = $props()

  let expression = $state('')
  let watched = $state<string | null>(null) // a new one that is typed
  /** The place in what was asked before, from the newest one; -1: none of them. */
  let back = -1
  let typed = ''

  const points = $derived(debug.breakpoints)

  function ask(event: SubmitEvent) {
    event.preventDefault()
    if (!debug.ask(expression)) {
      if (expression.trim()) ui.say('There are values only while a test is paused.', 'info')
      return
    }
    expression = ''
    back = -1
  }
  function recall(event: KeyboardEvent) {
    const by = event.key === 'ArrowUp' ? 1 : event.key === 'ArrowDown' ? -1 : 0
    const { history } = debug
    const next = back + by
    if (by === 0 || next < -1 || next >= history.length) return
    event.preventDefault()
    if (back === -1) typed = expression
    back = next
    expression = next === -1 ? typed : history[history.length - 1 - next]
  }
  function addWatch(event: SubmitEvent) {
    event.preventDefault()
    if (watched) debug.watch(watched)
    watched = null
  }
  function choose(index: number) {
    debug.choose(index)
    const { file, line } = debug.stack[index]
    if (!file.startsWith('<')) void files.open(file, line, { ofRun: true })
  }
  async function removeAll() {
    const before = points
    const names = [...new Set(before.map((point) => point.file))]
    for (const file of names) await debug.set(file, [])
    const again = async () => {
      for (const file of names) await debug.set(file, before.filter((point) => point.file === file))
    }
    ui.say('All breakpoints are removed.', 'info', { label: 'Undo', run: () => void again() })
  }
  const short = (variable: Variable) => ({ ok: true, text: variable.value, type: variable.type, plain: null })
  /** Not what Python calls its own values, such as `.0`. */
  const isName = (name: string) => /^[\p{L}_][\p{L}\p{N}_]*$/u.test(name)
  const focus = (field: HTMLElement) => field.focus()
</script>

<div class="pane panel" role="group" aria-label="Debugger">
  <form onsubmit={ask}>
    <input
      class="input compact mono"
      type="text"
      aria-label="Evaluate an expression"
      title="Enter: its value where the test is paused. ↑ ↓: what was asked before"
      placeholder={debug.standing ? 'Evaluate an expression' : 'Evaluate, while a test is paused'}
      spellcheck="false"
      autocomplete="off"
      bind:value={expression}
      onkeydown={recall}
    />
  </form>
  <div class="body">
    {#if debug.problem}<p class="banner warning" role="alert">{debug.problem}</p>{/if}
    {#if debug.answers.length > 0}
      <DebugSection name="answers" title="Answers">
        {#snippet tools()}
          <button class="icon-btn" type="button" aria-label="Clear the answers" title="Clear" onclick={() => debug.clearAnswers()}><Icon name="x" size={12} /></button>
        {/snippet}
        <ul aria-live="polite">
          {#each debug.answers as answer (answer.id)}
            <DebugValue name={answer.expression} value={answer.value}>
              {#snippet tools()}
                <button class="icon-btn" type="button" aria-label="Watch {answer.expression}" title="Watch it: show its value at every pause" disabled={debug.watches.includes(answer.expression)} onclick={() => debug.watch(answer.expression)}><Icon name="plus" size={12} /></button>
              {/snippet}
            </DebugValue>
          {/each}
        </ul>
      </DebugSection>
    {/if}
    {#if debug.standing}
      <DebugSection name="variables" title="Variables">
        <ul>
          {#each debug.place?.variables ?? [] as variable (variable.name)}
            <DebugValue name={variable.name} value={short(variable)} load={isName(variable.name) ? () => debug.value(variable.name) : undefined} />
          {:else}
            <li class="none muted">None here.</li>
          {/each}
        </ul>
      </DebugSection>
    {/if}
    <DebugSection name="watched" title="Watch">
      {#snippet tools()}
        <button class="icon-btn" type="button" aria-label="Watch an expression" title="Watch an expression: its value is shown at every pause" onclick={() => (watched = '')}><Icon name="plus" size={12} /></button>
      {/snippet}
      {#if watched !== null}
        <form class="new" onsubmit={addWatch}>
          <input class="input compact mono" type="text" aria-label="Expression to watch" placeholder="len(rows)" spellcheck="false" autocomplete="off" bind:value={watched} use:focus onkeydown={(event) => event.key === 'Escape' && (watched = null)} onblur={() => !watched && (watched = null)} />
        </form>
      {/if}
      <ul>
        {#each debug.watches as watch (watch)}
          <DebugValue name={watch} value={debug.values[watch] ?? null}>
            {#snippet tools()}
              <button class="icon-btn" type="button" aria-label="Do not watch {watch}" title="Remove it" onclick={() => debug.unwatch(watch)}><Icon name="x" size={12} /></button>
            {/snippet}
          </DebugValue>
        {:else}
          {#if watched === null}<li class="none muted">Expressions whose values you want to see at every pause.</li>{/if}
        {/each}
      </ul>
    </DebugSection>
    {#if debug.standing}
      <DebugSection name="stack" title="Call stack">
        <ol>
          {#each debug.stack as place, index (index)}
            <li>
              <button type="button" class="frame" class:chosen={index === debug.frame} aria-current={index === debug.frame ? 'true' : undefined} onclick={() => choose(index)}>
                <span class="mono ellipsis">{place.function === '<module>' ? '(file)' : place.function}</span>
                <span class="where mono">{place.file.split(/[\\/]/).at(-1)}:{place.line}</span>
              </button>
            </li>
          {/each}
        </ol>
      </DebugSection>
    {/if}
    <DebugSection name="breakpoints" title="Breakpoints" count={points.length}>
      {#snippet tools()}
        {#if points.length > 0}<button class="icon-btn" type="button" aria-label="Remove all breakpoints" title="Remove all" onclick={removeAll}><Icon name="trash" size={12} /></button>{/if}
      {/snippet}
      <ul>
        {#each points as point (`${point.file}:${point.line}`)}
          {@const place = `${point.file}:${point.line}`}
          {@const wrong = point.error || (point.at ? '' : 'There is no code at or after this line.')}
          <li class="point">
            <button type="button" class="frame" title="Show it in the editor" onclick={() => files.open(point.file, point.line)}>
              <span class="dot" class:wrong></span>
              <span class="what">
                <span class="mono ellipsis">{place}</span>
                {#if point.condition}<small class="mono ellipsis" title={point.condition}>when {point.condition}</small>{/if}
                {#if wrong}<small class="problem">{wrong}</small>{/if}
              </span>
            </button>
            <button class="icon-btn" type="button" aria-label="Condition of {place}" title="Stop only when… (Shift+F9, or a right click beside the line)" onclick={() => oncondition(point)}><Icon name="edit" size={12} /></button>
            <button class="icon-btn" type="button" aria-label="Remove {place}" title="Remove it (F9)" onclick={() => debug.remove(point)}><Icon name="x" size={12} /></button>
          </li>
        {:else}
          <li class="none muted">Click beside a line number, or press F9, and the test stops there.</li>
        {/each}
      </ul>
    </DebugSection>
  </div>
</div>

<style>
  .pane {
    font-size: var(--text-s);
  }
  form {
    flex: none;
    padding: 5px var(--space-2);
    border-bottom: 1px solid var(--border);
  }
  form.new {
    padding-top: 0;
    border: 0;
  }
  .body {
    flex: 1;
    min-height: 0;
    overflow: auto;
  }
  .banner {
    margin: var(--space-2);
    padding: var(--space-2) var(--space-3);
    overflow-wrap: anywhere;
  }
  ol,
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .none {
    padding: 0 var(--space-3) var(--space-1);
  }
  .frame {
    display: flex;
    flex: 1;
    align-items: baseline;
    justify-content: space-between;
    gap: var(--space-2);
    width: 100%;
    min-width: 0;
    padding: 3px var(--space-3);
    border: 0;
    background: none;
    color: var(--text);
    text-align: left;
    cursor: pointer;
  }
  .frame:focus-visible {
    outline-offset: -2px;
  }
  .frame:hover,
  .point:hover {
    background: var(--hover-bg);
  }
  .frame.chosen {
    background: var(--accent-soft);
  }
  .where {
    flex: none;
    color: var(--text-muted);
  }
  .point {
    display: flex;
    align-items: center;
    padding-right: var(--space-1);
  }
  .point .frame {
    justify-content: start;
    padding-right: 0;
  }
  .what {
    display: grid;
    min-width: 0;
  }
  small {
    color: var(--text-muted);
    font-size: var(--text-xs);
  }
  .problem {
    color: var(--tone-attention-fg);
  }
  .dot {
    flex: none;
    width: 9px;
    height: 9px;
    border-radius: 50%;
    background: var(--tone-bad-fg);
  }
  .dot.wrong {
    background: none;
    box-shadow: inset 0 0 0 2px var(--tone-attention-fg);
  }
</style>
