<script lang="ts" module>
  import type { IconName } from './icons/icons'
  export interface MenuItem {
    label: string
    icon?: IconName
    detail?: string
    disabled?: boolean
    /** Something that is on or off: the menu stays open for more. */
    checked?: boolean
    /** One of several of which one is on. */
    radio?: boolean
    /** Words above this item, for it and those that follow. */
    group?: string
    action: () => void
  }
</script>

<script lang="ts">
  // A button that drops a menu: arrows move, Escape and a click elsewhere close it.
  import { type Snippet, tick } from 'svelte'
  import Icon from './icons/Icon.svelte'

  let {
    label,
    items,
    align = 'left',
    opener = true,
    children,
  }: {
    label: string
    items: MenuItem[]
    align?: 'left' | 'right'
    /** Without its button it is a context menu: see `openAt`. */
    opener?: boolean
    /** What the button shows beside its arrow. */
    children?: Snippet
  } = $props()

  let open = $state(false)
  let root = $state<HTMLElement>()
  let button = $state<HTMLButtonElement>()
  let at = $state<{ x: number; y: number } | null>(null)
  let before: HTMLElement | null = null // where the focus was

  const GAP = 4
  const choices = () => [...(root?.querySelectorAll<HTMLButtonElement>('[role^="menuitem"]:not(:disabled)') ?? [])]

  /** Where there is room: at the place it was opened at, else above or below its button. In the window, not in the
   *  panel, which would cut it off. */
  function place(menu: HTMLElement) {
    if (at) {
      menu.style.maxHeight = `${window.innerHeight - 2 * GAP}px`
      const { width, height } = menu.getBoundingClientRect()
      menu.style.left = `${Math.max(GAP, Math.min(at.x, window.innerWidth - width - GAP))}px`
      menu.style.top = `${Math.max(GAP, Math.min(at.y, window.innerHeight - height - GAP))}px`
    } else {
      const own = button!.getBoundingClientRect()
      const below = window.innerHeight - own.bottom
      const up = menu.offsetHeight + 2 * GAP > below && own.top > below
      menu.style.maxHeight = `${(up ? own.top : below) - 2 * GAP}px`
      if (up) menu.style.bottom = `${window.innerHeight - own.top + GAP}px`
      else menu.style.top = `${own.bottom + GAP}px`
      const left = align === 'left' ? own.left : own.right - menu.offsetWidth
      menu.style.left = `${Math.max(GAP, Math.min(left, window.innerWidth - menu.offsetWidth - GAP))}px`
    }
    menu.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus()
  }

  /** Open it at a place of the window, as far as there is room for it. */
  export async function openAt(x: number, y: number): Promise<void> {
    if (open) {
      open = false // made anew, so that it is fitted into the window at the other place as well
      await tick()
    } else before = document.activeElement as HTMLElement | null
    at = { x, y }
    open = true
  }

  /** Close it where the focus goes elsewhere by itself. */
  function leave() {
    open = false
    at = null
  }
  function close() {
    open = false
    ;(at ? before : button)?.focus({ preventScroll: true })
    at = null
  }
  function onkeydown(event: KeyboardEvent) {
    if (!open) return
    if (event.key === 'Escape') close()
    else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      const all = choices()
      const at = all.indexOf(document.activeElement as HTMLButtonElement)
      all[(at + (event.key === 'ArrowDown' ? 1 : -1) + all.length) % all.length]?.focus()
    } else if (event.key === 'Tab') {
      leave()
      return
    } else return
    event.preventDefault()
  }
</script>

<svelte:window onresize={leave} onclick={(event) => open && root && !root.contains(event.target as Node) && leave()} />

<div class="menu-root" bind:this={root} {onkeydown} role="presentation">
  {#if opener}
    <button class="btn small opener" class:bare={!children} type="button" bind:this={button} aria-haspopup="menu" aria-expanded={open} aria-label={label} title={label} onclick={() => (open = !open)}>
      {@render children?.()}
      <Icon name="chevron-down" size={12} />
    </button>
  {/if}
  {#if open}
    <ul class="menu card" role="menu" aria-label={label} use:place>
      {#each items as item, i (i)}
        {#if item.group}<li class="group" role="presentation">{item.group}</li>{/if}
        <li role="none">
          <button
            type="button"
            role={item.checked === undefined ? 'menuitem' : item.radio ? 'menuitemradio' : 'menuitemcheckbox'}
            aria-checked={item.checked}
            tabindex="-1"
            disabled={item.disabled}
            onclick={() => {
              if (item.checked === undefined) close()
              item.action()
            }}
          >
            {#if item.checked !== undefined}<span class="box" class:round={item.radio} class:on={item.checked}>{#if item.checked}<Icon name={item.radio ? 'dot' : 'check'} size={12} />{/if}</span>
            {:else if item.icon}<Icon name={item.icon} size={14} />{/if}
            <span>{item.label}</span>
            {#if item.detail}<small class="ellipsis">{item.detail}</small>{/if}
          </button>
        </li>
      {/each}
    </ul>
  {/if}
</div>

<style>
  .menu-root {
    position: relative;
    min-width: 0;
  }
  .opener {
    max-width: 18rem;
  }
  .opener.bare {
    padding: 2px 5px;
  }
  .opener :global(.ellipsis) {
    min-width: 0;
  }
  .menu {
    position: fixed;
    z-index: 5;
    overflow: auto;
    min-width: 14rem;
    max-width: 26rem;
    margin: 0;
    padding: var(--space-1);
    list-style: none;
    box-shadow: var(--shadow-2), var(--inset-hi);
  }
  .group {
    margin-top: var(--space-1);
    padding: var(--space-2) 10px 2px;
    border-top: 1px solid var(--border);
    color: var(--text-muted);
    font-size: var(--text-xs);
    font-weight: 650;
  }
  .box {
    display: inline-grid;
    flex: none;
    place-items: center;
    width: 16px;
    height: 16px;
    border: 1px solid var(--input-border);
    border-radius: 4px;
  }
  .box.round {
    border-radius: 50%;
  }
  .box.on {
    border-color: transparent;
    background: var(--accent-btn);
    color: var(--on-accent);
  }
  .menu button {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    width: 100%;
    padding: 6px 10px;
    border: 0;
    border-radius: var(--radius-s);
    background: none;
    color: var(--text);
    text-align: left;
    white-space: nowrap;
    cursor: pointer;
  }
  .menu button:hover:not(:disabled),
  .menu button:focus-visible {
    background: var(--surface-3);
  }
  .menu button:focus-visible {
    outline-offset: -2px;
  }
  .menu button:disabled {
    color: var(--text-muted);
    cursor: not-allowed;
  }
  small {
    min-width: 0;
    margin-left: auto;
    color: var(--text-muted);
  }
</style>
