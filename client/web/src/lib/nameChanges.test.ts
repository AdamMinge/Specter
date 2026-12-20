import { beforeEach, expect, it, type MockInstance, vi } from 'vitest'
import * as api from './api'
import { files } from './files.svelte'
import { live } from './live.svelte'
import { nameChanges } from './nameChanges.svelte'
import type { Suite } from './types'
import { ui } from './ui.svelte'

const suite = (path: string): Suite => ({
  path, name: 's', tests: [], files: [], infos: {}, settings: { timeout: 600, retries: 0, keep_runs: 50 },
  app: { path: '', args: '', subprocess: '', folder: '', environment: {}, start_timeout: 30, close_timeout: 5, restart: true }, app_path: '', app_folder: '', problem: '',
})
let change: MockInstance<typeof api.changeName>
let turn = 0
beforeEach(() => {
  vi.restoreAllMocks()
  change = vi.spyOn(api, 'changeName').mockResolvedValue({})
  vi.spyOn(files, 'saveAll').mockResolvedValue(true)
  live.apply({ type: 'suite', suite: suite(`/s${++turn}`) }) // each test has a suite of its own, and so no changes yet
  ui.toasts = []
})

it('takes changes back, the last one first', async () => {
  expect(nameChanges.last).toBeUndefined()
  await nameChanges.query('save', 'old', 'new')
  await nameChanges.rename('save', 'saveButton')
  expect(nameChanges.last?.text).toBe('save is called saveButton')
  await nameChanges.undo()
  expect(change).toHaveBeenLastCalledWith('saveButton', { rename: 'save' })
  expect(nameChanges.last?.text).toBe('another query for save')
  await nameChanges.undo()
  expect(change).toHaveBeenLastCalledWith('save', { query: 'old' })
  await nameChanges.undo()
  expect(change).toHaveBeenCalledTimes(4)
})

it('brings a removed name back, but replaces nothing that was written since', async () => {
  vi.spyOn(api, 'readFile').mockResolvedValueOnce({ name: 'names.py', text: 'all', etag: '1' }).mockResolvedValueOnce({ name: 'names.py', text: 'less', etag: '2' })
  vi.spyOn(api, 'removeName').mockResolvedValue(undefined)
  const write = vi.spyOn(api, 'writeFile').mockRejectedValue(new api.ApiError(409, 'names.py has changed.', 'changed'))
  await nameChanges.remove('save')
  await nameChanges.undo()
  expect(write).toHaveBeenCalledExactlyOnceWith('names.py', 'all', '2')
  expect(ui.toasts[0].text).toBe('names.py has changed.')
  expect(nameChanges.last).toBeUndefined()
})

it('belongs to the suite, and a change that failed is none', async () => {
  const done = await nameChanges.query('save', 'old', 'new')
  change.mockRejectedValueOnce(new api.ApiError(400, 'No'))
  await expect(nameChanges.rename('save', 'class')).rejects.toThrow('No')
  expect(nameChanges.last).toBe(done)
  live.apply({ type: 'suite', suite: suite('/other') })
  expect(nameChanges.last).toBeUndefined()
})
