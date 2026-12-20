// What several places of the page offer: recording, running, opening a place in a script.
import * as api from './api'
import { files } from './files.svelte'
import { listed } from './format'
import { live } from './live.svelte'
import { runChoices } from './runChoices.svelte'
import { selection } from './selection.svelte'
import { steps } from './steps.svelte'
import type { Addition, Json, RecEvent } from './types'
import { attempt, ui } from './ui.svelte'

/** A recording that is neither saved nor empty. */
export const recordingUnsaved = () => live.recorder.state !== 'idle' && live.recorder.count > 0 && live.recorder.saved === ''

export async function record(keep = false): Promise<void> {
  if (!keep && recordingUnsaved()) {
    const yes = await ui.ask({
      title: 'Start a new recording?',
      message: `The recording with ${live.recorder.count} steps is not saved as a test. A new recording replaces it.`,
      confirm: 'Replace it',
    })
    if (!yes) return
  }
  ui.panel = 'recorder'
  if ((await attempt(() => api.startRecording(keep))) && !keep) steps.choose(null)
}

export const stopRecording = () => attempt(api.stopRecording)

/** Run the recording against the application; the Recorder tells what became of it. */
export async function replay(): Promise<void> {
  if (live.events.length === 0 || !live.connected || live.busy) return
  ui.panel = 'recorder'
  await attempt(() => api.runRecording())
}
export async function undo(): Promise<void> {
  if (!live.busy && live.recorder.undo) await attempt(api.undoRecording)
}
export async function redo(): Promise<void> {
  if (!live.busy && live.recorder.redo) await attempt(api.redoRecording)
}
/** Throw the recording away; it can be taken back until the next one begins. */
export async function discardRecording(): Promise<void> {
  const unsaved = recordingUnsaved()
  steps.choose(null)
  if (!(await attempt(async () => (await api.clearRecording(), true))) || !unsaved) return
  ui.say('The recording is discarded. It was not saved as a test.', 'info', { label: 'Undo', run: () => void undo() })
}

/** Put something into the recording: after the (last) selected step, which the new one then is, so that more come in
 *  order. Throws when it does not work. */
export async function insert(additions: Addition | Addition[], object: string | null = null): Promise<void> {
  const after = live.recorder.state === 'recording' ? null : (steps.chosen.at(-1)?.seq ?? null)
  const { seqs } = await api.addToRecording([additions].flat(), object, after)
  if (after !== null) steps.choose(seqs.at(-1) ?? after)
}
/** The same; what goes wrong is told to the user. */
export const add = async (additions: Addition | Addition[], object: string | null = null): Promise<boolean> =>
  (await attempt(async () => (await insert(additions, object), true))) ?? false

/** Put a check of the selected object into the recording. */
export async function check(property?: { name: string; value: Json }): Promise<void> {
  const object = selection.id
  if (object === null) return
  const done = property
    ? await add({ action: 'checkProperty', args: { name: property.name, expected: property.value } }, object)
    : await add({ action: 'checkExists' }, object)
  if (done) ui.say(property ? `The recording checks ${property.name}.` : 'The recording checks that the object exists.', 'done')
}

/** Put a check into the recording that there is no such object (any more). */
export async function checkMissing(): Promise<void> {
  if (selection.id !== null && (await add({ action: 'checkMissing' }, selection.id)))
    ui.say('The recording checks that the object does not exist.', 'done')
}
/** Choose how properties of the selected object are compared; `property` is the first one of them. */
export function chooseCheck(property: string | null = null): void {
  ;[ui.dialog, ui.property] = ['check', property]
}
/** A check of how the selected object looks. Its picture is kept in the suite. */
export function checkPicture(): void {
  if (live.suite) ui.dialog = 'checkpicture'
  else [ui.dialog, ui.next] = ['suite', 'checkpicture']
}

/** The type of object a step is about, as far as its query says. */
export function typeOf(query: string): string {
  try {
    const { type } = JSON.parse(query) as { type?: unknown }
    return typeof type === 'string' ? type.replace(/^\^|\$$/g, '').replaceAll('\\', '') : ''
  } catch {
    return ''
  }
}
/** Have a step do with the selected object what it did with another one. */
export async function useSelected(step: RecEvent): Promise<void> {
  const object = selection.detail
  if (!object) return
  const was = typeOf(step.query)
  if (was && was !== object.type) {
    const yes = await ui.ask({
      title: 'Use another kind of object?',
      message: `The step is about a ${was}, and the selected object is a ${object.type}. It may not work with that.`,
      confirm: 'Use it',
    })
    if (!yes) return
  }
  if (await attempt(async () => (await api.changeRecorded(step.seq, { object: object.id }), true)))
    ui.say(`The step is about the selected ${object.type} now.`, 'done', { label: 'Undo', run: () => void undo() })
}

export async function pick(): Promise<void> {
  await attempt(() => api.mark(!live.marking))
}

export async function runTest(name: string, stopOnEntry = false): Promise<void> {
  if (!(await files.saveAll())) return
  await attempt(() => api.runTest(name, stopOnEntry))
}

/** Run these tests (null: all) with what is chosen at "Run", and with `more`. */
export async function runTests(tests: string[] | null, more: api.RunOptions = {}): Promise<void> {
  const options = { ...runChoices.options, ...more }
  if (options.update_pictures) {
    const yes = await ui.ask({
      title: 'Renew the pictures?',
      message: 'Every checkPicture in these tests then saves what it sees as the picture to compare with. The pictures of the suite are replaced.',
      confirm: 'Run and replace them',
    })
    if (!yes) return
  }
  if (!(await files.saveAll())) return
  const begun = await attempt(() => (Object.keys(options).length > 0 ? api.runTests(tests, options) : api.runTests(tests)))
  if (!begun) return
  runChoices.renew = false
  ui.timeline = null // it is of an earlier run
  ui.panel = 'results'
}

/** Run a test in an application that is started for it, as a run of the suite does. */
export async function runFresh(name: string): Promise<void> {
  if (live.suite?.app_path) await runTests([name])
  else ui.dialog = 'app' // which one to start, nobody has said yet
}

/** Whether a place named by a script can be shown: only files of the suite can. */
export const canOpen = (file: string) => live.suite?.files.some((f) => f.name === file) ?? false

export async function openPlace(file: string, line: number): Promise<void> {
  if (!canOpen(file)) return
  ui.panel = 'tests'
  await files.open(file, line)
}

/** Mend a query that found no object, or several: what a failure names as `missing`. `again`: run what failed. */
export function fixObject(query: string, again?: () => void): void {
  ui.repairFor = { again }
  ui.repair = query
}
/** Change the query of a name in the object map. */
export function editQuery(symbol: string, query: string): void {
  ui.repairFor = { symbol }
  ui.repair = query
}

/** The first object a query finds, selected in the tree. */
export async function showObject(query: string): Promise<void> {
  const found = await attempt(() => api.find(query))
  if (!found) return
  if (found.length === 0) ui.say('The application has no such object now.', 'warning')
  else {
    await selection.select(found[0])
    if (found.length > 1) ui.say(`The query finds ${found.length} objects; this is the first.`)
  }
}

/** Open a suite, or close the one that is open (null); false: the user stays. */
export async function changeSuite(path: string | null, create = false): Promise<boolean> {
  if (path !== live.suite?.path && !(await files.saveAll())) {
    const names = files.dirty
    const yes = await ui.ask({
      title: path === null ? 'Close the suite without saving?' : 'Open another suite without saving?',
      message: `${listed(names)} ${names.length === 1 ? 'is' : 'are'} not saved. The text stays in this window until Specter is closed: it is there again when you open ${live.suite?.name} again.`,
      confirm: path === null ? 'Close it' : 'Open the other one',
      cancel: 'Stay',
    })
    if (!yes) return false
  }
  await (path === null ? api.closeSuite(true) : api.openSuite(path, create, true))
  return true
}

export async function disconnect(stopApp: boolean): Promise<void> {
  const left = await attempt(() => api.disconnect(stopApp))
  if (left?.state === 'idle' && left.message) ui.say(left.message) // such as that it was asked to quit and still runs
}
