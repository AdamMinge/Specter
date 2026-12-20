// What the launcher asks the page when the window is closed (see CloseGuard in specter_app/app.py).
import { recordingUnsaved } from './actions'
import * as api from './api'
import { files } from './files.svelte'
import { folderName, listed } from './format'
import { live, onMessage } from './live.svelte'
import { ui } from './ui.svelte'

declare global {
  interface Window {
    specterBeforeClose?: () => Promise<'quit' | 'stay'>
  }
}

/** What would be lost, as the question names it; "" when nothing would. */
export function unsavedWork(): string {
  const parts = files.dirty.map((name) => `the changes in ${name}`)
  for (const { suite, files: names } of files.away) parts.push(`the changes in ${listed(names)} of ${folderName(suite)}`)
  if (recordingUnsaved()) parts.push('the recording')
  return listed(parts)
}

// An assistant is not let into another suite while something is unsaved here. Only the user can change that.
let heard = 0
onMessage((message) => {
  if (message.type !== 'assistant' || !message.assistant.last?.refused) return
  const { t, refused } = message.assistant.last
  if (t === heard || files.dirty.length === 0) return
  heard = t
  ui.say(`An AI assistant could not open another suite. ${refused}`, 'warning', { label: 'Save all', run: () => void files.saveAll() })
})

export function installCloseHook(target: Window): void {
  target.specterBeforeClose = async () => {
    const unsaved = unsavedWork()
    if (unsaved === '') return 'quit'
    const quit = await ui.ask({
      title: 'Close Specter?',
      message: `This would lose ${unsaved}.`,
      confirm: 'Close without saving',
      cancel: 'Stay',
    })
    return quit ? 'quit' : 'stay'
  }
}

const RETRY_MS = 2000

/** Keep the launcher informed whether closing has to ask, and which files it would lose; a report that fails is made again.
 *  Call it in a component. */
export function reportUnsaved(): void {
  const unsaved = $derived(JSON.stringify([unsavedWork() !== '', files.dirty]))
  // What the launcher knows; watched, as it may change while something is typed or saved. Empty: nobody can say, as there was
  // another page before this one, or is another server now.
  let last = $state('')
  $effect.pre(() => {
    if (live.link === 'down') last = ''
  })
  $effect(() => {
    const now = unsaved
    if (now === last || live.link === 'down') return
    let timer: ReturnType<typeof setTimeout> | undefined
    let over = false
    const report = () => {
      api.setUnsaved(...(JSON.parse(now) as [boolean, string[]])).then(
        () => (last = now),
        () => {
          if (!over) timer = setTimeout(report, RETRY_MS)
        },
      )
    }
    report()
    return () => {
      over = true
      clearTimeout(timer)
    }
  })
}
