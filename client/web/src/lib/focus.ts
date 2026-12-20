// Where the keyboard goes on when one goes to a part of the window, or when what had the focus is gone.
import { tick } from 'svelte'
import { ui } from './ui.svelte'

/** What one goes to a panel for: its steps, its text, its list. */
const MATTERS = ['[role=listbox]', '.cm-content', '[data-rows] [tabindex="0"]']
const CONTROL = 'button:enabled, input:enabled, select:enabled, textarea:enabled, [tabindex="0"]'

const isSeen = (element: HTMLElement) => element.closest('[hidden], [inert]') === null && (element.checkVisibility?.() ?? true)
/** Nothing has the focus: the keys would begin at the top of the window. */
const isLost = () => document.activeElement === null || document.activeElement === document.body

/** Go to the lower panel that is shown. */
export async function enterPanel(): Promise<void> {
  await tick()
  const panel = document.getElementById('panel')
  for (const what of panel ? [...MATTERS, CONTROL] : []) {
    const place = [...panel!.querySelectorAll<HTMLElement>(what)].find(isSeen)
    if (place) return place.focus()
  }
}
/** Go there only when the focus is nowhere: what had it is not in the window any more. */
export async function keepFocus(): Promise<void> {
  await tick()
  if (isLost()) await enterPanel()
}

/** Go to the field that finds an object in the tree. */
export async function findObject(): Promise<void> {
  ui.tall = false
  await tick()
  const field = document.getElementById('find-object')
  if (field instanceof HTMLInputElement) field.select()
  field?.focus()
}
