<script lang="ts">
  // Two panes with a bar between them to drag, or to move with the arrow keys. One pane has a size that is kept
  // between runs, the other takes what is left.
  import type { Snippet } from 'svelte'
  import { keepPaneSize, paneSize } from '../../lib/ui.svelte'

  let {
    name,
    direction = 'row',
    sized = 'first',
    initial,
    min = 180,
    rest = 240,
    label,
    only = null,
    share = false,
    first,
    second,
  }: {
    /** What the size is kept under. */
    name: string
    direction?: 'row' | 'column'
    /** The pane that has the size. */
    sized?: 'first' | 'second'
    initial: number
    /** The smallest size of the sized pane, and of the other. */
    min?: number
    rest?: number
    label: string
    /** Show only this pane. */
    only?: 'first' | 'second' | null
    /** The size is a part of the whole (0 to 1), and stays one when the window gets another size. */
    share?: boolean
    first: Snippet
    second: Snippet
  } = $props()

  // svelte-ignore state_referenced_locally
  let size = $state(whole(paneSize(name, initial)))
  let root = $state<HTMLElement>()
  let dragging = $state(false)

  const row = $derived(direction === 'row')
  const basis = $derived(share ? `${(size * 100).toFixed(2)}%` : `${size}px`)

  /** Earlier versions kept pixels: they are a part of the window they are opened in now. */
  function whole(kept: number): number {
    return share && kept > 1 ? Math.min(0.8, kept / window.innerHeight) : kept
  }
  const room = () => (row ? root?.clientWidth : root?.clientHeight) || Infinity

  function resize(next: number) {
    const all = room()
    const pixels = Math.round(Math.max(min, Math.min(next, Math.max(min, all - rest))))
    size = share ? (all === Infinity ? size : pixels / all) : pixels
  }
  function onpointerdown(event: PointerEvent) {
    const bar = event.currentTarget as HTMLElement
    const start = row ? event.clientX : event.clientY
    const box = bar.parentElement!.querySelector<HTMLElement>(':scope > .sized')!
    const from = row ? box.offsetWidth : box.offsetHeight
    bar.setPointerCapture(event.pointerId)
    dragging = true
    const move = (e: PointerEvent) => {
      const by = (row ? e.clientX : e.clientY) - start
      resize(from + (sized === 'first' ? by : -by))
    }
    const up = () => {
      dragging = false
      bar.removeEventListener('pointermove', move)
      keepPaneSize(name, size)
    }
    bar.addEventListener('pointermove', move)
    bar.addEventListener('lostpointercapture', up, { once: true })
  }
  function onkeydown(event: KeyboardEvent) {
    const keys = row ? ['ArrowLeft', 'ArrowRight'] : ['ArrowUp', 'ArrowDown']
    const at = keys.indexOf(event.key)
    if (at < 0) return
    event.preventDefault()
    resize((share ? size * room() : size) + (at === 0 ? -20 : 20) * (sized === 'first' ? 1 : -1))
    keepPaneSize(name, size)
  }
</script>

<div class="split {direction}" class:dragging bind:this={root} style:--size={basis} style:--rest="{rest}px" style:--min="{min}px">
  {#if only !== 'second'}
    <div class="pane" class:sized={sized === 'first' && only === null}>{@render first()}</div>
  {/if}
  {#if only === null}
    <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions (a separator that can be moved is a control) -->
    <div
      class="bar"
      role="separator"
      tabindex="0"
      aria-label={label}
      aria-orientation={row ? 'vertical' : 'horizontal'}
      aria-valuenow={share ? Math.round(size * 100) : size}
      {onpointerdown}
      {onkeydown}
    ></div>
  {/if}
  {#if only !== 'first'}
    <div class="pane" class:sized={sized === 'second' && only === null}>{@render second()}</div>
  {/if}
</div>

<style>
  .split {
    display: flex;
    width: 100%;
    height: 100%;
    min-width: 0;
    min-height: 0;
  }
  .split.column {
    flex-direction: column;
  }
  .pane {
    display: flex;
    flex: 1 1 0;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
  }
  .pane.sized {
    flex: 0 0 clamp(var(--min), var(--size), calc(100% - var(--rest)));
  }
  .bar {
    position: relative;
    flex: 0 0 1px;
    background: var(--border);
    touch-action: none;
  }
  /* Wider to the pointer than to the eye. */
  .bar::after {
    content: '';
    position: absolute;
    z-index: 1;
    inset: 0 -4px;
    transition: background-color var(--dur-fast) var(--ease);
  }
  .row > .bar {
    cursor: col-resize;
  }
  .column > .bar {
    cursor: row-resize;
  }
  .column > .bar::after {
    inset: -4px 0;
  }
  .bar:hover::after,
  .bar:focus-visible::after,
  .dragging > .bar::after {
    background: var(--accent-ring);
  }
  .bar:focus-visible {
    outline: none;
  }
  .dragging {
    user-select: none;
  }
</style>
