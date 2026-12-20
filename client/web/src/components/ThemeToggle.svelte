<script lang="ts">
  // The theme choice (Auto, Light, Dark) as a small menu; the choice is stored by the `theme` store.
  import { theme, type ThemeChoice } from '../lib/theme'
  import Icon from './icons/Icon.svelte'
  import type { IconName } from './icons/icons'

  const CHOICES: { id: ThemeChoice; label: string; icon: IconName }[] = [
    { id: 'auto', label: 'Auto', icon: 'contrast' },
    { id: 'light', label: 'Light', icon: 'sun' },
    { id: 'dark', label: 'Dark', icon: 'moon' },
  ]

  let open = $state(false)
  let root = $state<HTMLElement>()
  let button = $state<HTMLButtonElement>()

  const current = $derived(CHOICES.find((choice) => choice.id === $theme) ?? CHOICES[0])

  function focusFirst(node: HTMLElement) {
    // the checked choice, so that the arrows and Enter start from where the user is
    ;(node.querySelector<HTMLElement>('[aria-checked="true"]') ?? node.querySelector<HTMLElement>('button'))?.focus()
  }

  function choose(id: ThemeChoice) {
    theme.set(id)
    close()
  }

  function close() {
    if (!open) return
    open = false
    button?.focus()
  }

  function onkeydown(event: KeyboardEvent) {
    if (!open) return
    if (event.key === 'Escape') {
      event.preventDefault()
      close()
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      const items = [...(root?.querySelectorAll<HTMLElement>('[role="menuitemradio"]') ?? [])]
      const at = items.indexOf(document.activeElement as HTMLElement)
      const step = event.key === 'ArrowDown' ? 1 : -1
      items[(at + step + items.length) % items.length]?.focus()
    } else if (event.key === 'Tab') {
      open = false
    }
  }

  function onwindowclick(event: MouseEvent) {
    if (open && root && !root.contains(event.target as Node)) open = false
  }
</script>

<svelte:window onclick={onwindowclick} />

<div class="toggle" bind:this={root} {onkeydown} role="presentation">
  <button
    bind:this={button}
    class="icon-btn"
    type="button"
    aria-haspopup="menu"
    aria-expanded={open}
    aria-label="Theme: {current.label}"
    title="Theme: {current.label}"
    onclick={() => (open = !open)}
  >
    <Icon name={current.icon} />
  </button>
  {#if open}
    <ul class="menu card" role="menu" aria-label="Theme" use:focusFirst>
      {#each CHOICES as choice (choice.id)}
        <li role="none">
          <button
            type="button"
            role="menuitemradio"
            aria-checked={$theme === choice.id}
            class:on={$theme === choice.id}
            onclick={() => choose(choice.id)}
          >
            <Icon name={choice.icon} size={14} />
            {choice.label}
            {#if $theme === choice.id}<Icon name="check" size={14} />{/if}
          </button>
        </li>
      {/each}
    </ul>
  {/if}
</div>

<style>
  .toggle {
    position: relative;
  }
  .menu {
    position: absolute;
    top: calc(100% + var(--space-1));
    right: 0;
    z-index: 5;
    min-width: 9rem;
    margin: 0;
    padding: var(--space-1);
    list-style: none;
    box-shadow: var(--shadow-2), var(--inset-hi);
  }
  .menu button {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    width: 100%;
    padding: 6px 10px;
    border: 0;
    border-radius: var(--radius-s);
    background: transparent;
    color: var(--text);
    text-align: left;
    cursor: pointer;
  }
  .menu button :global(svg:last-child:not(:first-child)) {
    margin-left: auto;
    color: var(--accent);
  }
  .menu button:hover,
  .menu button.on {
    background: var(--surface-2);
  }
</style>
