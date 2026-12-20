import { flushSync } from 'svelte'
import { describe, expect, it, vi } from 'vitest'
import * as api from './api'
import { reportUnsaved, unsavedWork } from './closing.svelte'
import { files } from './files.svelte'
import { live } from './live.svelte'
import type { Suite } from './types'
import { ui } from './ui.svelte'

const file = (text: string) => ({ name: 'a.py', text, saved: 'saved', etag: '', version: '' })
const settle = async () => {
  await Promise.resolve()
  await Promise.resolve()
  flushSync()
}

const suite = (path: string): Suite => ({
  path, name: path.slice(1), tests: [], files: [{ name: 'a.py', version: '1' }], infos: {}, settings: { timeout: 600, retries: 0, keep_runs: 50 },
  app: { path: '', args: '', subprocess: '', folder: '', environment: {}, start_timeout: 30, close_timeout: 5, restart: true }, app_path: '', app_folder: '', problem: '',
})

it('closing names what is not saved in another suite', () => {
  live.apply({ type: 'suite', suite: suite('/one') })
  files.buffers = { 'a.py': file('typed') }
  expect(unsavedWork()).toBe('the changes in a.py')
  live.apply({ type: 'suite', suite: suite('/two') })
  expect(unsavedWork()).toBe('the changes in a.py of one')
  live.apply({ type: 'suite', suite: suite('/one') })
  files.buffers = {}
  expect(unsavedWork()).toBe('')
})

it('the user hears of an assistant that could not open another suite for unsaved text, once', () => {
  const told = (t: number) => live.apply({ type: 'assistant', assistant: { enabled: true, names: ['Claude'], last: { text: 'could not open shop', t, refused: 'The changes in a.py are not saved.' } } })
  ui.toasts = []
  told(1)
  expect(ui.toasts).toEqual([]) // nothing to save here: it was long ago
  files.buffers = { 'a.py': file('typed') }
  told(2)
  told(2)
  expect(ui.toasts.map((toast) => [toast.tone, toast.text, toast.action?.label])).toEqual([['warning', 'An AI assistant could not open another suite. The changes in a.py are not saved.', 'Save all']])
  const save = vi.spyOn(files, 'saveAll').mockResolvedValue(true)
  ui.dismiss(ui.toasts[0].id)
  told(2)
  expect(ui.toasts).toEqual([])
  told(3)
  ui.toasts[0].action!.run()
  expect(save).toHaveBeenCalledOnce()
  files.buffers = {}
})

describe('reportUnsaved', () => {
  it('tells what is true at last, also when it changes while a report is on its way', async () => {
    const answers: (() => void)[] = []
    const report = vi.spyOn(api, 'setUnsaved').mockImplementation(() => new Promise((resolve) => answers.push(() => resolve({}))))
    const stop = $effect.root(() => reportUnsaved())
    flushSync()
    expect(report).toHaveBeenLastCalledWith(false, []) // a page before this one may have had something
    answers.shift()!()
    await settle()
    files.buffers = { 'a.py': file('typed') }
    flushSync()
    expect(report).toHaveBeenLastCalledWith(true, ['a.py'])
    answers.shift()!()
    await settle()

    files.buffers = { 'a.py': file('saved') } // saved …
    flushSync()
    expect(report).toHaveBeenLastCalledWith(false, [])
    files.buffers = { 'a.py': file('typed again') } // … and typed on, before the launcher has answered
    flushSync()
    answers.shift()!()
    await settle()
    expect(report).toHaveBeenLastCalledWith(true, ['a.py'])
    answers.shift()!()
    await settle()
    const before = report.mock.calls.length
    live.link = 'down' // it may be another server that answers next
    flushSync()
    live.link = 'open'
    flushSync()
    expect(report).toHaveBeenCalledTimes(before + 1)
    expect(report).toHaveBeenLastCalledWith(true, ['a.py'])
    stop()
    files.buffers = {}
  })
})
