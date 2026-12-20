// The files of the suite that are open in the editor, with what is not saved yet.
import * as api from './api'
import { live, onMessage } from './live.svelte'
import { folderName, listed } from './format'
import { attempt, ui } from './ui.svelte'
import type { Word } from './editor'

export interface Buffer {
  name: string
  text: string
  /** The text on the disk, as far as known. */
  saved: string
  etag: string
  version: string
}

export interface Jump {
  /** The line is one of the text that was started, which may have been edited since. */
  ofRun?: boolean
  /** Only have it in view: the cursor and the focus stay. */
  quiet?: boolean
  /** What to select in the line. */
  word?: Word
}

class Files {
  buffers = $state.raw<Record<string, Buffer>>({})
  current = $state<string | null>(null)
  /** A place to show: the editor goes there when this changes. */
  jump = $state.raw<({ file: string; line: number; n: number } & Jump) | null>(null)
  #jumps = 0
  #suite = ''
  #opening = 0
  #loads = 0
  #latest: Record<string, number> = {}
  #saving: Record<string, Promise<boolean>> = {}
  /** A file that gets another name now: for a moment only one of both is on the disk. */
  #moving = $state<string | null>(null)
  /** What is on the disk now of files that have unsaved text here. */
  #theirs = $state.raw<Record<string, { text: string; etag: string; version: string }>>({})
  /** What could not be saved because there was no server: it is tried again when there is one. */
  #later = new Set<string>()
  /** Unsaved text of suites that are not open now, by their paths: somebody else may have opened another one. */
  #away = $state.raw<Record<string, { buffers: Record<string, Buffer>; current: string | null }>>({})

  get buffer(): Buffer | null {
    return this.current === null ? null : (this.buffers[this.current] ?? null)
  }
  get dirty(): string[] {
    return Object.values(this.buffers)
      .filter((buffer) => buffer.text !== buffer.saved)
      .map((buffer) => buffer.name)
  }
  isDirty(name: string): boolean {
    const buffer = this.buffers[name]
    return buffer !== undefined && buffer.text !== buffer.saved
  }

  /** Files with unsaved text that are not on the disk any more. */
  get gone(): string[] {
    return this.dirty.filter((name) => !this.#exists(name) && name !== this.#moving)
  }

  /** The files with unsaved text in suites that were open before. */
  get away(): { suite: string; files: string[] }[] {
    return Object.entries(this.#away).map(([suite, { buffers }]) => ({ suite, files: Object.keys(buffers) }))
  }

  /** Another program has written this file since the text here was opened, and that text is not saved. */
  isChangedElsewhere(name: string): boolean {
    const theirs = this.#theirs[name]
    return theirs !== undefined && this.isDirty(name) && theirs.etag !== this.buffers[name].etag
  }
  #settled(name: string): void {
    const { [name]: _settled, ...rest } = this.#theirs
    this.#theirs = rest
  }
  /** Look at what another program has written; `version` is that of the file now. */
  async #compare(name: string, version: string): Promise<void> {
    if (this.#theirs[name]?.version === version) return
    const suite = this.#suite
    const file = await api.readFile(name).catch(() => null) // saving finds out as well
    const buffer = this.buffers[name]
    if (!file || !buffer || suite !== this.#suite) return
    if (file.etag === buffer.etag) this.#put({ ...buffer, version }) // it was saved from here
    else if (file.text === buffer.text) this.#put({ ...buffer, saved: file.text, etag: file.etag, version })
    else this.#theirs = { ...this.#theirs, [name]: { text: file.text, etag: file.etag, version } }
  }
  /** Keep the text of the editor: saving it replaces what is on the disk now. */
  keepMine(name: string): void {
    const [buffer, theirs] = [this.buffers[name], this.#theirs[name]]
    if (buffer && theirs) this.#put({ ...buffer, saved: theirs.text, etag: theirs.etag, version: theirs.version })
    this.#settled(name)
  }
  /** Take what is on the disk; the editor can undo that. */
  async takeTheirs(name: string): Promise<boolean> {
    const taken = await this.load(name, true)
    if (taken) this.#settled(name)
    return taken
  }
  async showDifference(name: string): Promise<void> {
    const [buffer, theirs] = [this.buffers[name], this.#theirs[name]]
    if (!buffer || !theirs) return
    const keep = await ui.decide({ name, mine: buffer.text, theirs: theirs.text, saving: false })
    if (keep === 'mine') this.keepMine(name)
    else if (keep === 'theirs') await this.takeTheirs(name)
  }

  #exists(name: string): boolean {
    return live.suite?.files.some((file) => file.name === name) ?? false
  }
  #version(name: string): string {
    return live.suite?.files.find((file) => file.name === name)?.version ?? ''
  }
  #put(buffer: Buffer): void {
    this.buffers = { ...this.buffers, [buffer.name]: buffer }
  }

  /** Read a file from the disk. What was typed into it stays, unless it is to be replaced. */
  async load(name: string, replace = false): Promise<boolean> {
    const version = this.#version(name)
    const load = (this.#latest[name] = ++this.#loads)
    const suite = this.#suite
    const file = await attempt(() => api.readFile(name))
    if (!file || suite !== this.#suite) return false
    const typed = this.isDirty(name) && !replace // also while it was read
    if (load === this.#latest[name] && !typed) this.#put({ name, text: file.text, saved: file.text, etag: file.etag, version })
    return true
  }

  /** Show a file in the editor, at a line when there is one to show. */
  async open(name: string, line?: number, how: Jump = {}): Promise<void> {
    const opening = ++this.#opening
    if (!this.buffers[name] && !(await this.load(name))) return
    if (opening !== this.#opening) return // another one was chosen meanwhile
    this.current = name
    if (line) this.jump = { file: name, line, n: ++this.#jumps, ...how }
  }

  edit(name: string, text: string): void {
    const buffer = this.buffers[name]
    if (!buffer || buffer.text === text) return
    this.#put({ ...buffer, text })
    if (text === buffer.saved && this.#theirs[name]) void this.takeTheirs(name) // nothing typed is left to be kept
  }

  /** Forget the text of a file that was deleted. */
  forget(name: string): void {
    const { [name]: _gone, ...rest } = this.buffers
    this.buffers = rest
    if (this.current === name) this.current = null
  }

  /** Give a test another name. What is not saved yet stays that, under the new name; the answer is that name. */
  async rename(test: string, to: string): Promise<string> {
    const old = `${test}.py`
    await this.#saving[old] // it would write the old file once more
    this.#moving = old
    try {
      const { test: renamed } = await api.renameTest(test, to)
      const name = `${renamed}.py`
      const { [old]: buffer, ...rest } = this.buffers
      if (buffer && name !== old) {
        this.renamed?.(old, name)
        this.buffers = { ...rest, [name]: { ...buffer, name, version: this.#version(name) || buffer.version } }
        if (this.current === old) this.current = name
      }
      return renamed
    } finally {
      this.#moving = null
    }
  }

  /** Make a second test like this one, as the editor has it; the answer is its name. */
  async copy(test: string, to: string): Promise<string> {
    const buffer = this.buffers[`${test}.py`]
    const { test: copy } = await api.copyTest(test, to)
    if (buffer && buffer.text !== buffer.saved) await api.writeFile(`${copy}.py`, buffer.text, null)
    return copy
  }

  /** True when the file is saved (also when there was nothing to save). One at a time: each needs the etag of the last. */
  save(name: string): Promise<boolean> {
    const saving = (this.#saving[name] ?? Promise.resolve(true)).then(() => this.#save(name))
    this.#saving[name] = saving
    return saving
  }

  async #save(name: string): Promise<boolean> {
    const buffer = this.buffers[name]
    if (!buffer || buffer.text === buffer.saved) return true
    const suite = this.#suite
    const write = async (etag: string | null) => {
      const answer = await api.writeFile(name, buffer.text, etag)
      if (suite !== this.#suite) {
        this.#saved(suite, name, buffer.text)
        return true
      }
      const now = this.buffers[name] ?? buffer // typing goes on while it is written
      this.#put({ ...now, saved: buffer.text, etag: answer.etag, version: this.#version(name) })
      this.#settled(name)
      return true
    }
    const result = await attempt(async () => {
      try {
        return await write(buffer.etag)
      } catch (error) {
        if (error instanceof api.ApiError && error.status === 0) {
          this.#later.add(name)
          throw new api.ApiError(0, `${name} is not saved: Specter's server does not answer. The text is still here, and is saved when the server is there again.`)
        }
        if (!(error instanceof api.ApiError) || error.code !== 'changed') throw error
        if (!this.#exists(name)) {
          const again = await ui.ask({
            title: `${name} was deleted`,
            message: 'The file is not in the suite any more. Save the text in the editor as a new one?',
            confirm: 'Save it',
          })
          return again ? await write(null) : false
        }
        const theirs = await api.readFile(name)
        const keep = theirs.text === buffer.text ? 'mine' : await ui.decide({ name, mine: buffer.text, theirs: theirs.text, saving: true })
        if (keep === 'theirs') return await this.takeTheirs(name)
        return keep === 'mine' ? await write(theirs.etag) : false // it may be changed once more while one looks
      }
    })
    return result ?? false
  }

  /** A file was saved when its suite was open no more: what is kept of that text needs no keeping. */
  #saved(suite: string, name: string, text: string): void {
    const { [suite]: kept, ...rest } = this.#away
    if (kept?.buffers[name]?.text !== text) return
    const { [name]: _saved, ...buffers } = kept.buffers
    this.#away = Object.keys(buffers).length > 0 ? { ...rest, [suite]: { ...kept, buffers } } : rest
  }

  /** The server is there again: save what could not be saved without it. */
  saveLater(): void {
    const names = [...this.#later]
    this.#later.clear()
    for (const name of names) if (this.isDirty(name)) void this.save(name)
  }

  async saveAll(): Promise<boolean> {
    for (const name of this.dirty) if (!(await this.save(name))) return false
    return true
  }

  /** Puts recorded lines into the file that is shown and says where; the editor sets it while it is there. */
  inserter: ((lines: string) => string) | null = null

  /** The editor moves what it has of a file to its new name; and the text that is selected there. Set like `inserter`. */
  renamed: ((old: string, name: string) => void) | null = null
  selected: (() => string) | null = null

  /** The texts that are not saved, without this file's. */
  unsaved(but = ''): Record<string, string> {
    return Object.fromEntries(this.dirty.filter((name) => name !== but).map((name) => [name, this.buffers[name].text]))
  }

  /** Put recorded lines into an open file; the answer says where they are. */
  insert(name: string, lines: string): string {
    if (this.inserter && this.current === name) return this.inserter(lines)
    if (this.buffers[name]) this.edit(name, `${this.buffers[name].text.trimEnd()}\n${lines}`)
    return 'at its end'
  }

  /** Another suite is open, whoever opened it. What was typed into the files of the last one waits for it. */
  #change(path: string): void {
    const unsaved = this.dirty
    if (unsaved.length > 0) {
      this.#away = { ...this.#away, [this.#suite]: { buffers: Object.fromEntries(unsaved.map((name) => [name, this.buffers[name]])), current: this.current } }
      ui.say(`The changes in ${listed(unsaved)} are not saved. They are there again when ${folderName(this.#suite)} is open.`, 'warning')
    }
    this.#theirs = {}
    this.#later.clear()
    const { [path]: back, ...rest } = this.#away
    this.#away = rest
    this.#suite = path
    this.buffers = back?.buffers ?? {}
    this.current = back?.current && back.buffers[back.current] ? back.current : null
  }

  /** The suite's files on the disk have changed: take them in, except where there is something unsaved. */
  refresh(): void {
    const suite = live.suite
    if ((suite?.path ?? '') !== this.#suite) this.#change(suite?.path ?? '')
    if (suite === null) return
    const there = new Map(suite.files.map((file) => [file.name, file.version]))
    for (const buffer of Object.values(this.buffers)) {
      const version = there.get(buffer.name)
      const unsaved = buffer.text !== buffer.saved
      if (version === undefined && buffer.name === this.#moving) continue
      if (version === undefined && !unsaved) {
        this.forget(buffer.name)
      } else if (version !== undefined && version !== buffer.version && !unsaved) {
        void this.load(buffer.name)
      } else if (version !== undefined && version !== buffer.version) {
        void this.#compare(buffer.name, version)
      }
    }
  }
}

export const files = new Files()

onMessage((message) => {
  if (message.type === 'suite') files.refresh()
  else if (message.type === 'ready') files.saveLater()
})
