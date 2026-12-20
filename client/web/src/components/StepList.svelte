<script lang="ts">
  // The steps of the recording: to choose, to move (with the keys, the menu or by dragging), to change and to remove.
  import { useSelected } from '../lib/actions'
  import * as api from '../lib/api'
  import { canChange, hasObject } from '../lib/arguments'
  import { clock, plural } from '../lib/format'
  import { live } from '../lib/live.svelte'
  import { selection } from '../lib/selection.svelte'
  import { steps } from '../lib/steps.svelte'
  import type { RecEvent } from '../lib/types'
  import { attempt, ui } from '../lib/ui.svelte'
  import Icon from './icons/Icon.svelte'
  import Menu, { type MenuItem } from './Menu.svelte'
  import VirtualList from './ui/VirtualList.svelte'

  let { fixed, failed, current }: {
    /** The steps cannot be changed now. */
    fixed: boolean
    /** What went wrong at which step (its seq). */
    failed: ReadonlyMap<number | null, string>
    /** The step that is replayed. */
    current: number | null
  } = $props()

  const ROW = 26
  const DRAG_PX = 5 // less is a click with a hand that is not quite still
  const SCROLL_MS = 50

  let renaming = $state<string | null>(null) // a query
  let list = $state<VirtualList<RecEvent>>()
  let box = $state<HTMLElement>()
  let menu = $state<Menu>()
  let gap = $state<number | null>(null) // where the steps that are dragged would go

  const events = $derived(live.events)
  const chosen = $derived(steps.chosen)
  const one = $derived(chosen.length === 1 ? chosen[0] : null)

  const focusList = () => box?.focus({ preventScroll: true })
  /** Choose a step and have it in view. */
  export function show(seq: number): void {
    steps.choose(seq)
    reveal(events.findIndex((event) => event.seq === seq))
    focusList()
  }
  /** Have the step at this place in view. */
  export function reveal(at: number): void {
    list?.show(at)
  }

  function change(step: RecEvent | null) {
    if (step && !fixed && canChange(step)) ui.dialog = 'step'
  }
  function remove() {
    focusList()
    void steps.remove()
  }
  async function shift(to: Parameters<typeof steps.shift>[0]) {
    await steps.shift(to)
    reveal(events.findIndex((event) => event.seq === ui.step))
  }
  async function rename(event: RecEvent, name: string) {
    if (renaming === null) return // left with Escape: the field going away is not a choice
    renaming = null
    focusList()
    if (name && name !== event.object) await attempt(() => api.renameRecorded(event.query, name))
  }
  const canRename = (step: RecEvent | null) => step !== null && step.object !== '' && !step.known

  const items = $derived.by<MenuItem[]>(() => {
    const first = chosen[0]?.seq === events[0]?.seq && chosen.length > 0
    const last = chosen.at(-1)?.seq === events.at(-1)?.seq && chosen.length > 0
    const together = events.indexOf(chosen.at(-1)!) - events.indexOf(chosen[0]) === chosen.length - 1
    const moves: MenuItem[] = [
      { label: 'Move up', detail: 'Alt+↑', disabled: first && together, action: () => void shift('up') },
      { label: 'Move down', detail: 'Alt+↓', disabled: last && together, action: () => void shift('down') },
      { label: 'Move to the beginning', disabled: first && together, action: () => void shift('first') },
      { label: 'Move to the end', disabled: last && together, action: () => void shift('last') },
    ]
    const own: MenuItem[] = one
      ? [
          { label: 'Change…', detail: 'Enter', disabled: !canChange(one), action: () => change(one) },
          { label: 'Use the selected object', detail: selection.detail?.name || selection.detail?.type, disabled: !selection.detail || !hasObject(one), action: () => void useSelected(one) },
          { label: 'Rename the object', detail: 'F2', disabled: !canRename(one), action: () => (renaming = one.query) },
        ]
      : []
    return [...own, ...moves, { label: one ? 'Remove' : `Remove ${plural(chosen.length, 'step')}`, detail: 'Delete', action: remove }]
  })
  function oncontextmenu(event: MouseEvent & { currentTarget: HTMLElement }) {
    if ((event.target as Element).closest('input')) return
    event.preventDefault()
    const row = (event.target as Element).closest<HTMLElement>('[data-seq]')
    if (row && !steps.has(Number(row.dataset.seq))) steps.choose(Number(row.dataset.seq))
    if (fixed || steps.chosen.length === 0) return
    focusList()
    // From the keyboard there is no place: it opens below the step.
    const step = row ? null : document.getElementById(`step-${ui.step}`)?.getBoundingClientRect()
    if (step) menu?.openAt(step.left + 40, step.bottom)
    else menu?.openAt(event.clientX, event.clientY)
  }

  function onclick(event: MouseEvent, seq: number) {
    focusList()
    if (event.detail > 1) return // the second one of a double click
    if (event.shiftKey) steps.choose(seq, 'range')
    else if (event.ctrlKey || event.metaKey) steps.choose(seq, 'toggle')
    else steps.choose(one?.seq === seq ? null : seq)
  }
  function ondblclick(step: RecEvent) {
    steps.choose(step.seq)
    change(step)
  }

  function onkeydown(event: KeyboardEvent) {
    if (event.target !== event.currentTarget) return
    const how = event.shiftKey ? 'range' : 'only'
    const ctrl = event.ctrlKey || event.metaKey
    const by = { ArrowDown: 1, ArrowUp: -1, Home: -Infinity, End: Infinity }[event.key]
    if (by !== undefined && !ctrl) {
      if (!event.altKey) reveal(steps.go(by, how))
      else if (!fixed && Math.abs(by) === 1) void shift(by > 0 ? 'down' : 'up')
    } else if (ctrl && event.key.toLowerCase() === 'a') steps.all()
    else if (event.key === 'Escape' && gap !== null) drop(false)
    else if (event.key === 'Escape') steps.choose(null)
    else if (fixed) return
    else if (event.key === 'Enter') change(one)
    else if (event.key === 'Delete' && chosen.length > 0) remove()
    else if (event.key === 'F2' && canRename(one)) renaming = one!.query
    else return
    event.preventDefault()
  }

  // Dragging: with the pointer itself, because a row that scrolls out of view is taken out of the page.
  let pressed: { seq: number; y: number } | null = null
  let pointer = 0
  let scrolling: ReturnType<typeof setInterval> | undefined
  function onpointerdown(event: PointerEvent) {
    const row = (event.target as Element).closest<HTMLElement>('[data-seq]')
    if (fixed || event.button !== 0 || !row || (event.target as Element).closest('button, input')) return
    pressed = { seq: Number(row.dataset.seq), y: event.clientY }
  }
  function onpointermove(event: PointerEvent) {
    if (!pressed) return
    pointer = event.clientY
    if (gap === null) {
      if (event.buttons === 0) pressed = null
      if (!pressed || Math.abs(pointer - pressed.y) < DRAG_PX) return
      if (!steps.has(pressed.seq)) steps.choose(pressed.seq)
      box?.setPointerCapture(event.pointerId)
      scrolling = setInterval(() => {
        list?.scrollTowards(pointer)
        gap = list?.gapAt(pointer) ?? null
      }, SCROLL_MS)
    }
    gap = list?.gapAt(pointer) ?? null
  }
  function drop(there: boolean) {
    const place = gap
    clearInterval(scrolling)
    pressed = gap = null
    if (there && place !== null) void steps.moveTo(place)
  }
  $effect(() => () => clearInterval(scrolling))

  const focus = (input: HTMLInputElement) => {
    input.focus()
    input.select()
  }
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_to_interactive_role -->
<div
  class="steps"
  class:dragging={gap !== null}
  role="listbox"
  tabindex="0"
  aria-label="Steps"
  aria-multiselectable="true"
  aria-activedescendant={ui.step !== null && chosen.length > 0 ? `step-${ui.step}` : undefined}
  bind:this={box}
  {onkeydown}
  {oncontextmenu}
  {onpointerdown}
  {onpointermove}
  onpointerup={() => drop(true)}
  onpointercancel={() => drop(false)}
>
  <VirtualList items={events} height={ROW} key={(event) => event.seq} bind:this={list}>
    {#snippet row(event: RecEvent, index)}
      {@const running = event.seq === current}
      <!-- svelte-ignore a11y_click_events_have_key_events, a11y_interactive_supports_focus (the list takes the keys) -->
      <div
        id="step-{event.seq}"
        data-seq={event.seq}
        class="step"
        class:selected={steps.has(event.seq)}
        class:check={event.action.startsWith('check') && event.action !== 'checkItem'}
        class:note={event.line.startsWith('#')}
        class:failed={failed.has(event.seq)}
        class:current={running}
        class:gap={gap === index}
        class:gap-after={gap === events.length && index === events.length - 1}
        role="option"
        aria-selected={steps.has(event.seq)}
        onclick={(e) => onclick(e, event.seq)}
        ondblclick={() => ondblclick(event)}
      >
        <span class="mark">{#if failed.has(event.seq)}<Icon name="x" size={12} title="Failed: {failed.get(event.seq)}" />{:else if running}<Icon name="play" size={12} />{/if}</span>
        <span class="n">{index + 1}</span>
        <span class="t">{clock(event.t_ms)}</span>
        {#if renaming === event.query && event.seq === ui.step}
          <input
            class="input compact mono"
            aria-label="Name of the object"
            value={event.object}
            use:focus
            onclick={(e) => e.stopPropagation()}
            ondblclick={(e) => e.stopPropagation()}
            onblur={(e) => rename(event, e.currentTarget.value.trim())}
            onkeydown={(e) => {
              e.stopPropagation()
              if (e.key === 'Enter') e.currentTarget.blur()
              if (e.key === 'Escape') {
                renaming = null
                focusList()
              }
            }}
          />
        {:else}
          <code class="line ellipsis" title={event.line}>{event.line}</code>
        {/if}
        {#if event.seq === ui.step && !fixed}
          <!-- What is done with the buttons is no click on the step. -->
          <span class="tools" role="presentation" onclick={(e) => e.stopPropagation()} ondblclick={(e) => e.stopPropagation()}>
            {#if one && canChange(event)}
              <button class="icon-btn" type="button" aria-label="Change the step" title="Change the step (Enter)" onclick={() => change(event)}><Icon name="edit" size={14} /></button>
            {/if}
            <button class="icon-btn" type="button" aria-label={one ? 'Remove the step' : `Remove ${plural(chosen.length, 'step')}`} title="{one ? 'Remove the step' : `Remove ${plural(chosen.length, 'step')}`} (Delete)" onclick={remove}><Icon name="trash" size={14} /></button>
            <button
              class="icon-btn"
              type="button"
              aria-haspopup="menu"
              aria-label="More to do with {one ? 'the step' : plural(chosen.length, 'step')}"
              title="Move, and more"
              onclick={(e) => {
                const { left, bottom } = e.currentTarget.getBoundingClientRect()
                menu?.openAt(left, bottom + 2)
              }}><Icon name="more" size={14} /></button>
          </span>
        {/if}
      </div>
    {/snippet}
  </VirtualList>
</div>
<Menu bind:this={menu} opener={false} label="What to do with {one ? 'the step' : plural(chosen.length, 'step')}" {items} />

<style>
  .steps {
    display: flex;
    flex: 1;
    min-width: 0;
    min-height: 0;
  }
  .steps:focus-visible {
    outline-offset: -2px;
  }
  .dragging,
  .dragging .step {
    cursor: grabbing;
  }
  .step {
    position: relative;
    display: flex;
    align-items: center;
    gap: var(--space-2);
    height: 26px;
    padding: 0 var(--space-2) 0 var(--space-1);
    font-size: var(--text-s);
    cursor: default;
    user-select: none;
  }
  .step:hover {
    background: var(--hover-bg);
  }
  .step.failed {
    background: var(--tone-bad-bg);
  }
  .step.current {
    background: var(--tone-running-bg);
  }
  /* Where the dragged steps would go. */
  .step.gap::before,
  .step.gap-after::after {
    content: '';
    position: absolute;
    z-index: 1;
    inset: -1px 0 auto;
    height: 2px;
    background: var(--accent);
  }
  .step.gap-after::after {
    inset: auto 0 0;
  }
  .mark {
    display: grid;
    flex: none;
    place-items: center;
    width: 14px;
    color: var(--tone-running-fg);
  }
  .failed .mark,
  .step.failed .line {
    color: var(--tone-bad-fg);
  }
  .step.selected {
    background: var(--accent-soft);
    box-shadow: inset 2px 0 0 var(--accent);
  }
  .n,
  .t {
    flex: none;
    color: var(--text-muted);
    font-size: var(--text-xs);
    font-variant-numeric: tabular-nums;
    text-align: right;
  }
  .n {
    width: 2.2em;
  }
  .t {
    width: 3.8em;
  }
  .line {
    flex: 1;
    min-width: 0;
    padding: 0;
    border: 0;
    background: none;
    font-size: var(--text-s);
  }
  .check .line {
    color: var(--tone-done-fg);
  }
  .step.note .line {
    color: var(--code-comment);
    font-style: italic;
  }
  .tools {
    display: flex;
    flex: none;
  }
</style>
