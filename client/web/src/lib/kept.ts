// How the page looks (theme, sizes of the panes, the open panel), kept between runs. The server keeps it and sends it
// with the page, so that it is there before anything is drawn. The browser's own storage would lose it: it belongs to
// the address, and Specter's port is another one every time.
import { keep as send } from './api'

const SEND_MS = 300

function given(): Record<string, unknown> {
  try {
    return JSON.parse(document.getElementById('kept')?.textContent ?? '{}') as Record<string, unknown>
  } catch {
    return {}
  }
}

const values = given()
let changed: Record<string, unknown> = {}
let timer: ReturnType<typeof setTimeout> | undefined

export function kept<T>(name: string, fallback: T): T {
  return name in values ? (values[name] as T) : fallback
}

/** Names are small letters and dots. */
export function keep(name: string, value: unknown): void {
  if (values[name] === value) return
  values[name] = changed[name] = value
  clearTimeout(timer)
  timer = setTimeout(() => {
    const now = changed
    changed = {}
    send(now).catch(() => {}) // not kept: it still holds until the window closes
  }, SEND_MS)
}
