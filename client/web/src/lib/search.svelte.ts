// A search in all files of the suite, as the editor has them: what is not saved yet is found too.
import * as api from './api'
import { files } from './files.svelte'
import type { Found } from './types'
import { ui } from './ui.svelte'

export interface FoundIn {
  file: string
  places: Found[]
}

/** The lines of a text with these words, whatever their capitals. */
export function findIn(file: string, text: string, wanted: string): Found[] {
  const words = new RegExp(wanted.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'iu')
  return text.split('\n').flatMap((line, index) => {
    const at = words.exec(line)
    return at ? [{ file, line: index + 1, column: [...line.slice(0, at.index)].length, text: line }] : []
  })
}

/** `unsaved`: the texts of files that are not on the disk like this. */
export async function searchAll(wanted: string, unsaved: Record<string, string>): Promise<{ found: FoundIn[]; more: boolean }> {
  const { found, more } = await api.search(wanted)
  const files = new Map<string, Found[]>()
  for (const place of found) files.set(place.file, [...(files.get(place.file) ?? []), place])
  for (const [file, text] of Object.entries(unsaved)) {
    const places = findIn(file, text, wanted)
    if (places.length > 0) files.set(file, places)
    else files.delete(file)
  }
  return { found: [...files].map(([file, places]) => ({ file, places })), more }
}

/** A line around what was found, without the room before it: [before, found, after]. */
export function parts({ text, column }: Found, wanted: string): [string, string, string] {
  const characters = [...text]
  const end = column + [...wanted].length
  return [characters.slice(0, column).join('').trimStart(), characters.slice(column, end).join(''), characters.slice(end).join('')]
}

class Search {
  /** It takes the place of the list of files. */
  open = $state(false)
  text = $state('')
  /** Grows when the field is to have the focus. */
  asked = $state(0)

  /** Look for what is selected in the editor, or go on with what was looked for. */
  show(): void {
    this.text = files.selected?.() || this.text
    ui.panel = 'tests'
    this.open = true
    this.asked++
  }
}
export const search = new Search()
