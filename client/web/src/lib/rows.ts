// The keys of a list whose rows have several controls. Tab comes to the list once and then leaves it; the arrow keys go from row to
// row, and in a row from one control to the next.
import { isTyping } from './keys'

export interface RowsOptions {
  /** What a row is. */
  row: string
  /** The control of a row one comes to; without it, the first one. */
  main?: string
  /** The control Tab comes to, as long as one is not in the list; without it, the one where one was. */
  begin?: string
}
/** Where a control is in its row: the table's cell or the part marked with `data-cell`, and which of those in it. */
interface Place {
  cell: string
  at: number
}

const CONTROLS = 'button, input, select'
const PAGE = 10
const VERTICAL: Record<string, number> = { ArrowDown: 1, ArrowUp: -1, PageDown: PAGE, PageUp: -PAGE, Home: -Infinity, End: Infinity }
const SIDEWAYS: Record<string, number> = { ArrowRight: 1, ArrowLeft: -1 }

const controlsIn = (part: ParentNode) => [...part.querySelectorAll<HTMLElement>(CONTROLS)].filter((control) => !control.matches(':disabled'))
const cellOf = (control: Element) => control.closest<HTMLElement>('td, th, [data-cell]')
const nameOf = (cell: HTMLElement) => cell.dataset.cell ?? String((cell as HTMLTableCellElement).cellIndex)
const inCell = (cell: HTMLElement) => (cell.matches(CONTROLS) ? [cell] : controlsIn(cell))

const entrances = new WeakMap<HTMLElement, () => void>()
/** Go to the first row of a list that has these keys: from the filter above it. */
export const enterRows = (list: HTMLElement | undefined) => list && entrances.get(list)?.()

/** Svelte action for the element around the rows. */
export function rows(list: HTMLElement, options: RowsOptions) {
  /** The control that stands for the list in the order of Tab. */
  let current: HTMLElement | null = null
  let row: HTMLElement | null = null
  /** What one keeps to on the way up and down, also past rows that have nothing there. */
  let way: Place | null = null
  let moving = false

  const all = () => [...list.querySelectorAll<HTMLElement>(options.row)]
  const mainOf = (one: HTMLElement) => {
    const controls = controlsIn(one)
    return controls.find((control) => options.main !== undefined && control.matches(options.main)) ?? controls[0]
  }
  function placeOf(control: HTMLElement): Place | null {
    const cell = cellOf(control)
    return cell && list.contains(cell) ? { cell: nameOf(cell), at: inCell(cell).indexOf(control) } : null
  }
  function at(one: HTMLElement, place: Place | null): HTMLElement | undefined {
    const cell = place && [...one.querySelectorAll<HTMLElement>('td, th, [data-cell]')].find((part) => nameOf(part) === place.cell)
    const controls = cell ? inCell(cell).filter((control) => !control.matches(':disabled')) : []
    return controls[Math.min(place?.at ?? 0, controls.length - 1)] ?? mainOf(one)
  }

  /** The list changes under the one who uses it: rows come and go, a value becomes a field and a value again. */
  function settle() {
    const inside = list.contains(document.activeElement)
    const begin = !inside && options.begin ? list.querySelector<HTMLElement>(options.begin) : null
    if (begin) current = begin
    else if (!current || !list.contains(current) || current.matches(':disabled')) {
      const there = row && list.contains(row) ? at(row, way) : undefined
      current = there ?? all().map(mainOf).find(Boolean) ?? null
    }
    for (const one of all())
      for (const control of one.querySelectorAll<HTMLElement>(CONTROLS)) {
        const index = control === current ? '0' : '-1'
        if (control.getAttribute('tabindex') !== index) control.setAttribute('tabindex', index)
      }
  }
  function onfocusin(event: FocusEvent) {
    const control = event.target as HTMLElement
    const one = control.closest<HTMLElement>(options.row)
    if (!one || !control.matches(CONTROLS)) return
    current = control
    row = one
    if (!moving) way = placeOf(control)
    settle()
  }
  function go(control: HTMLElement | undefined) {
    moving = true
    control?.focus()
    moving = false
  }
  function onkeydown(event: KeyboardEvent) {
    const control = event.target as HTMLElement
    const one = control.closest<HTMLElement>(options.row)
    if (!one || event.defaultPrevented || event.ctrlKey || event.altKey || event.metaKey || event.shiftKey || isTyping(control)) return
    if (event.key in VERTICAL) {
      const there = all().filter((other) => other === one || mainOf(other) !== undefined)
      const to = Math.max(0, Math.min(there.indexOf(one) + VERTICAL[event.key], there.length - 1))
      go(at(there[to], way))
    } else if (event.key in SIDEWAYS) {
      const controls = controlsIn(one)
      controls[controls.indexOf(control) + SIDEWAYS[event.key]]?.focus()
    } else return
    event.preventDefault()
  }

  const observer = new MutationObserver(settle)
  observer.observe(list, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled', 'aria-current'] })
  list.addEventListener('focusin', onfocusin)
  list.addEventListener('keydown', onkeydown)
  list.dataset.rows = ''
  entrances.set(list, () => {
    way = null
    go(all().map(mainOf).find(Boolean))
  })
  settle()
  return {
    destroy() {
      observer.disconnect()
      list.removeEventListener('focusin', onfocusin)
      list.removeEventListener('keydown', onkeydown)
    },
  }
}
