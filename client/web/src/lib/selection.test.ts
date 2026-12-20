import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from './api'
import { live } from './live.svelte'
import { selection } from './selection.svelte'
import type { Json, Selected, TreeNode } from './types'

const object = (id: string, text: Json = 'old'): Selected => ({
  id, type: 'QLineEdit', path: '', name: id, query: '', exact: '', window: '', properties: [{ name: 'text', value: text, read_only: false }],
})
const says = (value: Json, of = 'a') =>
  live.apply({ type: 'properties', object: of, changes: [{ op: 'set', name: 'text', value }] })

beforeEach(() => {
  selection.clear()
  vi.spyOn(api, 'methods').mockResolvedValue([])
})

describe('selection', () => {
  it('knows a change that comes before the answer it belongs to', async () => {
    let answer!: (detail: Selected) => void
    vi.spyOn(api, 'select').mockReturnValue(new Promise((resolve) => (answer = resolve)))
    const selecting = selection.select('a')
    says('new')
    says('of another', 'b')
    answer(object('a'))
    await selecting
    expect(selection.detail?.properties[0].value).toBe('new')
    says('newer')
    expect(selection.detail?.properties[0].value).toBe('newer')
  })

  it('does not write a value into the object that was selected since', async () => {
    vi.spyOn(api, 'select').mockImplementation(async (id) => object(id!))
    const write = vi.spyOn(api, 'setProperty').mockResolvedValue(undefined)
    await selection.select('a')
    await selection.select('b')
    expect(await selection.setProperty('a', 'text', 'half')).toBe(false)
    expect(write).not.toHaveBeenCalled()
    expect(await selection.setProperty('b', 'text', 'x')).toBe(false) // the server's answer is undefined here
    expect(write).toHaveBeenCalledExactlyOnceWith('b', 'text', 'x')
  })

  it('lets go of the object pointed at when the pick has ended', async () => {
    const select = vi.spyOn(api, 'select').mockImplementation(async (id) => object(id!))
    live.apply({ type: 'marker', on: true })
    live.apply({ type: 'picked', id: 'a', final: false })
    expect(selection.pointed).toBe('a')
    live.apply({ type: 'marker', on: false })
    live.apply({ type: 'picked', id: 'a', final: true })
    expect(selection.pointed).toBeNull()
    expect(selection.id).toBe('a')
    expect(select).toHaveBeenCalledTimes(1)
  })
})

describe('the first window', () => {
  const node = (id: string, more: Partial<TreeNode> = {}): TreeNode => ({
    id, parent: null, type: 'QMainWindow', name: id, label: '', visible: true, enabled: true, order: 0, widget: true, ...more,
  })
  const tree = (nodes: TreeNode[], reset = false) =>
    live.apply({ type: 'tree', reset, changes: nodes.map((n) => ({ op: 'set', node: n })) })
  const connection = (pid: number) =>
    live.apply({
      type: 'connection',
      connection: { state: 'connected', app: { pid, name: 'a', path: '', port: 1, host: '127.0.0.1', launched: true, elsewhere: false }, message: '' },
    })

  beforeEach(() => {
    vi.spyOn(api, 'select').mockImplementation(async (id) => object(id!))
    live.apply({ type: 'connection', connection: { state: 'idle', app: null, message: '' } })
    tree([], true)
  })

  it('is selected after connecting, once there is one to see', async () => {
    connection(1)
    tree([node('app', { type: 'QApplication', widget: false }), node('hidden', { visible: false }), node('popup', { type: 'QMenu' })])
    expect(selection.id).toBeNull()
    tree([node('main'), node('child', { parent: 'main' })])
    expect(selection.id).toBe('main')
    tree([node('second')])
    expect(selection.id).toBe('main')
  })

  it('comes after a splash screen, but not after what somebody chose', async () => {
    connection(2)
    tree([node('splash')])
    expect(selection.id).toBe('splash')
    live.apply({ type: 'tree', reset: false, changes: [{ op: 'remove', id: 'splash' }, { op: 'set', node: node('main') }] })
    expect(selection.id).toBe('main')
    expect(selection.problem).toBe('')
    tree([node('button', { parent: 'main', type: 'QPushButton' })])
    await selection.select('button')
    live.apply({ type: 'tree', reset: false, changes: [{ op: 'remove', id: 'button' }] })
    expect(selection.id).toBeNull()
    expect(selection.problem).toContain('does not exist')
    tree([node('other')])
    expect(selection.id).toBeNull()
  })
})
