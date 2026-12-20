// What cannot work in the file that is open, told a moment after one has typed. It is a help: when it cannot be had,
// nothing is said.
import * as api from './api'
import { files } from './files.svelte'
import { live } from './live.svelte'
import type { Finding } from './types'

const WAIT_MS = 500

export interface Checks {
  /** The file that was looked at last, and what is wrong there; null: it was not looked at yet. */
  readonly file: string
  readonly found: Finding[] | null
}

/** For a component: it looks at the open file as long as that is there. */
export function checkWhileTyping(): Checks {
  let answer = $state.raw<Checks>({ file: '', found: null })
  let shown = ''
  const name = $derived(files.buffer?.name)
  const text = $derived(files.buffer?.text)
  // What other files say counts too: the names of the object map.
  const others = $derived(JSON.stringify(files.unsaved(name)))
  const versions = $derived(JSON.stringify(live.suite?.files))
  $effect(() => {
    void versions
    const [file, now, unsaved] = [name, text, others]
    if (file === undefined || now === undefined) return
    const wait = file === shown ? WAIT_MS : 0
    shown = file
    let wanted = true
    const timer = setTimeout(() => {
      api.checkFile(file, now, JSON.parse(unsaved)).then(
        (found) => wanted && (answer = { file, found }),
        () => {},
      )
    }, wait)
    return () => {
      wanted = false
      clearTimeout(timer)
    }
  })
  return {
    get file() {
      return answer.file
    },
    get found() {
      return answer.found
    },
  }
}
