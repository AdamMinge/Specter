import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from './api'
import { files } from './files.svelte'
import { live } from './live.svelte'
import type { Suite } from './types'
import { ui } from './ui.svelte'

const suite = (versions: Record<string, string>, path = '/s'): Suite => ({
  path,
  name: 's',
  tests: [],
  files: Object.entries(versions).map(([name, version]) => ({ name, version })),
  infos: {},
  settings: { timeout: 600, retries: 0, keep_runs: 50 },
  app: { path: '', args: '', subprocess: '', folder: '', environment: {}, start_timeout: 30, close_timeout: 5, restart: true },
  app_path: '', app_folder: '',
  problem: '',
})
const tell = (s: Suite | null) => live.apply({ type: 'suite', suite: s })
const onDisk = (text: string, etag = text) =>
  vi.spyOn(api, 'readFile').mockImplementation(async (name) => ({ name, text, etag }))

describe('files', () => {
  beforeEach(() => {
    for (const name of files.dirty) files.forget(name) // it would wait for this suite
    tell(null)
    tell(suite({ 'test_a.py': '1' }))
  })

  it('takes in a file that changed on the disk, unless it has unsaved changes', async () => {
    onDisk('old')
    await files.open('test_a.py')
    onDisk('new')
    tell(suite({ 'test_a.py': '2' }))
    await vi.waitFor(() => expect(files.buffer?.text).toBe('new'))
    files.edit('test_a.py', 'mine')
    onDisk('newer')
    tell(suite({ 'test_a.py': '3' }))
    await Promise.resolve()
    expect(files.buffer?.text).toBe('mine')
    expect(files.dirty).toEqual(['test_a.py'])
  })

  it('asks before it replaces what another program wrote', async () => {
    onDisk('old')
    await files.open('test_a.py')
    files.edit('test_a.py', 'mine')
    const write = vi.spyOn(api, 'writeFile').mockRejectedValueOnce(new api.ApiError(409, 'changed', 'changed'))
    onDisk('theirs')
    const saving = files.save('test_a.py')
    await vi.waitFor(() => expect(ui.conflict).toMatchObject({ name: 'test_a.py', mine: 'mine', theirs: 'theirs', saving: true }))
    ui.conflict?.answer(null)
    expect(await saving).toBe(false)
    expect(files.isDirty('test_a.py')).toBe(true)

    write.mockRejectedValueOnce(new api.ApiError(409, 'changed', 'changed')).mockResolvedValueOnce({ name: 'test_a.py', etag: 'e' })
    const again = files.save('test_a.py')
    await vi.waitFor(() => expect(ui.conflict).not.toBeNull())
    ui.conflict?.answer('mine')
    expect(await again).toBe(true)
    expect(write).toHaveBeenLastCalledWith('test_a.py', 'mine', 'theirs')
    expect(files.dirty).toEqual([])
  })

  it('can take what another program wrote instead', async () => {
    onDisk('old')
    await files.open('test_a.py')
    files.edit('test_a.py', 'mine')
    onDisk('theirs')
    vi.spyOn(api, 'writeFile').mockRejectedValueOnce(new api.ApiError(409, 'changed', 'changed'))
    const saving = files.save('test_a.py')
    await vi.waitFor(() => expect(ui.conflict).not.toBeNull())
    ui.conflict?.answer('theirs')
    expect(await saving).toBe(true)
    expect(files.buffer).toMatchObject({ text: 'theirs', saved: 'theirs', etag: 'theirs' })
  })

  it('notices at once that a file with unsaved text was changed elsewhere, but not that it was saved from here', async () => {
    const elsewhere = () => files.isChangedElsewhere('test_a.py')
    onDisk('old')
    await files.open('test_a.py')
    files.edit('test_a.py', 'mine')
    tell(suite({ 'test_a.py': '2' })) // another time, the same text
    await vi.waitFor(() => expect(files.buffer?.version).toBe('2'))
    expect(elsewhere()).toBe(false)
    onDisk('theirs')
    tell(suite({ 'test_a.py': '3' }))
    await vi.waitFor(() => expect(elsewhere()).toBe(true))
    expect(files.buffer?.text).toBe('mine')
    files.keepMine('test_a.py')
    expect([elsewhere(), files.isDirty('test_a.py'), files.buffer?.etag]).toEqual([false, true, 'theirs'])
    onDisk('later')
    tell(suite({ 'test_a.py': '4' }))
    await vi.waitFor(() => expect(elsewhere()).toBe(true))
    const looking = files.showDifference('test_a.py')
    expect(ui.conflict).toMatchObject({ mine: 'mine', theirs: 'later', saving: false })
    ui.conflict?.answer('theirs')
    await looking
    expect([elsewhere(), files.buffer?.text, files.dirty]).toEqual([false, 'later', []])
  })

  it('takes the text of the disk when nothing typed is left', async () => {
    onDisk('old')
    await files.open('test_a.py')
    files.edit('test_a.py', 'mine')
    onDisk('theirs')
    tell(suite({ 'test_a.py': '2' }))
    await vi.waitFor(() => expect(files.isChangedElsewhere('test_a.py')).toBe(true))
    files.edit('test_a.py', 'old')
    await vi.waitFor(() => expect(files.buffer?.text).toBe('theirs'))
  })

  it('saves later what cannot be saved without the server', async () => {
    onDisk('old')
    await files.open('test_a.py')
    files.edit('test_a.py', 'mine')
    ui.toasts = []
    const write = vi.spyOn(api, 'writeFile').mockRejectedValueOnce(new api.ApiError(0, 'gone')).mockResolvedValue({ name: 'test_a.py', etag: 'e' })
    expect(await files.save('test_a.py')).toBe(false)
    expect(ui.toasts[0].text).toContain('The text is still here')
    live.apply({ type: 'ready' })
    await vi.waitFor(() => expect(files.dirty).toEqual([]))
    live.apply({ type: 'ready' })
    expect(write).toHaveBeenCalledTimes(2)
  })

  it('keeps what is typed while it is being saved', async () => {
    onDisk('old')
    await files.open('test_a.py')
    files.edit('test_a.py', 'one')
    vi.spyOn(api, 'writeFile').mockImplementation(async (name) => {
      files.edit(name, 'one two')
      return { name, etag: 'e' }
    })
    expect(await files.save('test_a.py')).toBe(true)
    expect(files.buffer?.text).toBe('one two')
    expect(files.isDirty('test_a.py')).toBe(true)
  })

  it('forgets the files of another suite', async () => {
    onDisk('old')
    await files.open('test_a.py')
    tell(suite({ 'test_a.py': '1' }, '/other'))
    expect(files.buffer).toBeNull()
  })

  it('keeps unsaved text of another suite until that one is open again', async () => {
    onDisk('old')
    tell(suite({ 'test_a.py': '1', 'test_b.py': '1' }, '/one'))
    await files.open('test_a.py')
    files.edit('test_a.py', 'mine')
    await files.open('test_b.py')
    ui.toasts = []
    tell(suite({ 'test_a.py': '1' }, '/two'))
    expect([files.current, files.dirty, files.buffer]).toEqual([null, [], null])
    expect(files.away).toEqual([{ suite: '/one', files: ['test_a.py'] }])
    expect(ui.toasts[0].text).toContain('The changes in test_a.py are not saved')
    tell(null)
    tell(suite({ 'test_a.py': '1', 'test_b.py': '1' }, '/one'))
    expect(files.dirty).toEqual(['test_a.py'])
    expect(files.away).toEqual([])
    await files.open('test_a.py')
    expect(files.buffer).toMatchObject({ text: 'mine', saved: 'old', etag: 'old' })
    files.forget('test_a.py')
  })

  it('does not take the answer to a save into another suite', async () => {
    onDisk('old')
    await files.open('test_a.py')
    files.edit('test_a.py', 'mine')
    let written!: () => void
    vi.spyOn(api, 'writeFile').mockReturnValueOnce(new Promise((resolve) => (written = () => resolve({ name: 'test_a.py', etag: 'e' }))))
    const saving = files.save('test_a.py')
    await vi.waitFor(() => expect(api.writeFile).toHaveBeenCalled())
    tell(suite({ 'test_a.py': '1' }, '/two'))
    written()
    await saving
    expect(files.buffers).toEqual({})
    tell(suite({ 'test_a.py': '1' }))
    expect(files.dirty).toEqual([]) // it was saved there
  })

  it('keeps what is typed while the file is read again', async () => {
    onDisk('old')
    await files.open('test_a.py')
    let answer!: () => void
    vi.spyOn(api, 'readFile').mockImplementation((name) => new Promise((resolve) => (answer = () => resolve({ name, text: 'theirs', etag: 'n' }))))
    const loading = files.load('test_a.py')
    files.edit('test_a.py', 'mine')
    answer()
    await loading
    expect(files.buffer?.text).toBe('mine')
    const replacing = files.load('test_a.py', true) // a recording was saved over it
    answer()
    await replacing
    expect(files.buffer?.text).toBe('theirs')
    expect(files.dirty).toEqual([])
  })

  it('shows the file that was chosen last, whichever is read first', async () => {
    tell(suite({ 'test_a.py': '1', 'names.py': '1' }))
    const answers: Record<string, () => void> = {}
    vi.spyOn(api, 'readFile').mockImplementation((name) => new Promise((resolve) => (answers[name] = () => resolve({ name, text: name, etag: '' }))))
    const [first, second] = [files.open('names.py'), files.open('test_a.py')]
    answers['test_a.py']()
    await second
    answers['names.py']()
    await first
    expect(files.current).toBe('test_a.py')
  })

  it('saves one after the other', async () => {
    onDisk('old')
    await files.open('test_a.py')
    files.edit('test_a.py', 'mine')
    const write = vi.spyOn(api, 'writeFile').mockImplementation(async (name) => ({ name, etag: 'e' }))
    expect(await Promise.all([files.save('test_a.py'), files.save('test_a.py')])).toEqual([true, true])
    expect(write).toHaveBeenCalledTimes(1)
  })

  it('gives a test another name, with what is not saved', async () => {
    onDisk('old')
    await files.open('test_a.py')
    files.edit('test_a.py', 'mine')
    const gone: string[][] = []
    files.renamed = vi.fn()
    vi.spyOn(api, 'renameTest').mockImplementation(async () => {
      tell(suite({ 'test_b.py': '1' })) // told before the answer is there
      gone.push(files.gone)
      return { test: 'test_b' }
    })
    expect(await files.rename('test_a', 'b')).toBe('test_b')
    expect(files.renamed).toHaveBeenCalledExactlyOnceWith('test_a.py', 'test_b.py')
    expect(gone).toEqual([[]])
    expect([files.current, files.buffer?.text, files.dirty, files.gone]).toEqual(['test_b.py', 'mine', ['test_b.py'], []])
    files.renamed = null
    const write = vi.spyOn(api, 'writeFile').mockImplementation(async (name) => ({ name, etag: 'e' }))
    await files.save('test_b.py')
    expect(write).toHaveBeenCalledWith('test_b.py', 'mine', 'old') // the file is the same one as before
    expect(files.dirty).toEqual([])
  })

  it('does not close a saved file while it gets another name, nor when that fails', async () => {
    onDisk('old')
    await files.open('test_a.py')
    vi.spyOn(api, 'renameTest').mockImplementationOnce(async () => {
      tell(suite({ 'test_b.py': '1' }))
      expect(files.current).toBe('test_a.py')
      return { test: 'test_b' }
    })
    await files.rename('test_a', 'b')
    expect([files.current, files.buffer?.text]).toEqual(['test_b.py', 'old'])
    vi.spyOn(api, 'renameTest').mockRejectedValue(new api.ApiError(409, 'test_c is already in the suite.', 'exists'))
    await expect(files.rename('test_b', 'c')).rejects.toThrow('already')
    expect(files.current).toBe('test_b.py')
  })

  it('copies a test as the editor has it', async () => {
    onDisk('old')
    await files.open('test_a.py')
    vi.spyOn(api, 'copyTest').mockResolvedValue({ test: 'test_b' })
    const write = vi.spyOn(api, 'writeFile').mockImplementation(async (name) => ({ name, etag: 'e' }))
    expect(await files.copy('test_a', 'b')).toBe('test_b')
    expect(write).not.toHaveBeenCalled()
    files.edit('test_a.py', 'mine')
    await files.copy('test_a', 'b')
    expect(write).toHaveBeenCalledExactlyOnceWith('test_b.py', 'mine', null)
    expect(files.dirty).toEqual(['test_a.py'])
  })

  it('knows unsaved text whose file was deleted, until it is forgotten', async () => {
    onDisk('old')
    await files.open('test_a.py')
    files.edit('test_a.py', 'mine')
    tell(suite({}))
    expect(files.gone).toEqual(['test_a.py'])
    expect(files.buffer?.text).toBe('mine')
    files.forget('test_a.py')
    expect([files.gone, files.dirty, files.current]).toEqual([[], [], null])
  })
})
