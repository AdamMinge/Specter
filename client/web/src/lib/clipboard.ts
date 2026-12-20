/**
 * Copy a text; false when the page may not. For a click or a key only, as the browser wants it.
 *
 * Not `navigator.clipboard`: it asks for a permission, and the question ends the whole program in Specter's window on
 * Linux (pywebview 6 answers Qt in a way that it takes for a fatal error).
 */
export function copyText(text: string): boolean {
  const focused = document.activeElement as HTMLElement | null
  const field = document.createElement('textarea')
  field.value = text
  field.readOnly = true
  field.style.cssText = 'position:fixed;top:0;left:0;opacity:0'
  document.body.append(field)
  field.select()
  try {
    return document.execCommand('copy')
  } finally {
    field.remove()
    focused?.focus()
  }
}
