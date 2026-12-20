<script lang="ts">
  import { ui } from '../lib/ui.svelte'
  import Icon from './icons/Icon.svelte'
  import type { IconName } from './icons/icons'

  const ICONS: Record<string, IconName> = { done: 'check', error: 'alert', warning: 'alert', info: 'info' }

  // Over the lower end of the preview: that hides a part of a picture for a moment, where elsewhere it would be what one
  // works with. Without the preview, or over a dialog, in the corner of the window.
  const GAP = 12
  const WIDE = 320
  let place = $state('')
  const some = $derived(ui.toasts.length > 0)
  $effect(() => {
    const pane = some && !ui.modal && !ui.tall ? document.getElementById('preview') : null
    if (!pane) {
      place = ''
      return
    }
    const put = () => {
      const { left, width, bottom, height } = pane.getBoundingClientRect()
      const fits = width >= WIDE && height >= WIDE / 2
      place = fits ? `right: ${window.innerWidth - left - width + GAP}px; bottom: ${window.innerHeight - bottom + GAP}px; width: ${Math.min(width - 2 * GAP, 416)}px` : ''
    }
    put()
    const observer = new ResizeObserver(put)
    observer.observe(pane)
    window.addEventListener('resize', put)
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', put)
    }
  })
  let pointer = false
  let focus = false
  const at = (now: { pointer?: boolean; focus?: boolean }) => {
    ;({ pointer, focus } = { pointer, focus, ...now })
    ui.hold(pointer || focus)
  }
  // The last one was dismissed under the pointer, or with the focus in it: nothing tells that both have left.
  $effect(() => {
    if (!some) at({ pointer: false, focus: false })
  })
</script>

<!-- svelte-ignore a11y_no_static_element_interactions (nothing is done here: the messages only wait) -->
<div class="toasts" aria-live="polite" style={place} onpointerenter={() => at({ pointer: true })} onpointerleave={() => at({ pointer: false })} onfocusin={() => at({ focus: true })} onfocusout={() => at({ focus: false })}>
  {#each ui.toasts as toast (toast.id)}
    <div class="toast card {toast.tone}" role={toast.tone === 'error' ? 'alert' : undefined}>
      <Icon name={ICONS[toast.tone]} size={14} />
      <p>{toast.text}</p>
      {#if toast.action}
        {@const { label, run } = toast.action}
        <button class="link" type="button" onclick={() => (ui.dismiss(toast.id), run())}>{label}</button>
      {/if}
      <button class="icon-btn" type="button" aria-label="Dismiss" onclick={() => ui.dismiss(toast.id)}><Icon name="x" size={12} /></button>
    </div>
  {/each}
</div>

<style>
  .toasts {
    position: fixed;
    z-index: 20;
    right: var(--space-4);
    bottom: var(--space-4);
    display: grid;
    gap: var(--space-2);
    width: min(26rem, calc(100vw - 2rem));
  }
  .toast {
    display: grid;
    grid-template-columns: auto 1fr auto auto;
    gap: var(--space-2);
    align-items: start;
    padding: var(--space-2) var(--space-2) var(--space-2) var(--space-3);
    border-color: var(--border-strong);
    box-shadow: var(--shadow-2);
    font-size: var(--text-s);
    overflow-wrap: anywhere;
  }
  .toast :global(svg) {
    margin-top: 3px;
    color: var(--text-muted);
  }
  .toast .link {
    font-weight: 600;
  }
  .toast .icon-btn {
    grid-column: 4;
  }
  .toast.done :global(svg) {
    color: var(--tone-done-fg);
  }
  .toast.warning {
    border-color: var(--tone-attention-border);
    background: var(--tone-attention-bg);
  }
  .toast.warning :global(svg) {
    color: var(--tone-attention-fg);
  }
  .toast.error {
    border-color: var(--tone-bad-border);
    background: var(--tone-bad-bg);
  }
  .toast.error :global(svg) {
    color: var(--tone-bad-fg);
  }
  .toast .icon-btn {
    width: 20px;
    height: 20px;
  }
  .toast .icon-btn :global(svg) {
    margin: 0;
    color: inherit;
  }
</style>
