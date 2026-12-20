// What every modal dialog shares: Escape cancels, Tab stays inside, the first field (or `[data-autofocus]`) gets the
// focus, and the focus goes back to where it was when the dialog closes, or to the lower panel when that is gone.
import { keepFocus } from './focus'

export interface ModalOptions {
  /** Escape. */
  oncancel: () => void
  /**
   * Which modal owns the keyboard when several are open: the highest priority, the latest among equals. The quit
   * question (1) paints above every other dialog (0), so a dialog that opens while it is shown must not take the
   * focus, Escape or Tab from it.
   */
  priority?: number
}

interface Entry {
  dialog: HTMLElement
  priority: number
  order: number
}

/** Open modals; only the owner (see `ModalOptions.priority`) answers the keyboard. */
const open: Entry[] = []
let mounts = 0

const FOCUSABLE = 'button, input, select, textarea, a[href], [tabindex]:not([tabindex="-1"])'

function focusable(dialog: HTMLElement): HTMLElement[] {
  return [...dialog.querySelectorAll<HTMLElement>(FOCUSABLE)].filter(
    (item) => !(item as HTMLButtonElement).disabled && item.getAttribute('aria-hidden') !== 'true',
  )
}

function owner(): Entry | undefined {
  let best: Entry | undefined
  for (const entry of open) {
    if (!best || entry.priority > best.priority || (entry.priority === best.priority && entry.order > best.order)) {
      best = entry
    }
  }
  return best
}

function focusFirst(dialog: HTMLElement): void {
  ;(dialog.querySelector<HTMLElement>('[data-autofocus]') ?? focusable(dialog)[0])?.focus()
}

/** Svelte action for the element that carries `role="dialog"`. */
export function modal(dialog: HTMLElement, initial: ModalOptions) {
  let options = initial
  const self: Entry = { dialog, priority: initial.priority ?? 0, order: ++mounts }
  open.push(self)
  const opener = document.activeElement as HTMLElement | null
  if (owner() === self) focusFirst(dialog) // one that opens beneath another leaves the focus where it is

  function onkeydown(event: KeyboardEvent) {
    if (owner() !== self) return
    if (event.key === 'Escape') {
      event.preventDefault()
      options.oncancel()
      return
    }
    if (event.key !== 'Tab') return
    const items = focusable(dialog)
    if (items.length === 0) {
      event.preventDefault()
      return
    }
    const first = items[0]
    const last = items[items.length - 1]
    const active = document.activeElement
    if (!dialog.contains(active)) {
      event.preventDefault()
      first.focus()
    } else if (event.shiftKey && active === first) {
      event.preventDefault()
      last.focus()
    } else if (!event.shiftKey && active === last) {
      event.preventDefault()
      first.focus()
    }
  }
  window.addEventListener('keydown', onkeydown)

  return {
    update(next: ModalOptions) {
      options = next
    },
    destroy() {
      window.removeEventListener('keydown', onkeydown)
      const owned = owner() === self
      open.splice(open.indexOf(self), 1)
      if (!owned) return // the focus is in the owner, and stays there
      const next = owner()
      if (next) focusFirst(next.dialog) // the dialog beneath takes over, not a control behind the backdrop
      else {
        opener?.focus() // it may be gone or hidden by now
        void keepFocus()
      }
    },
  }
}
