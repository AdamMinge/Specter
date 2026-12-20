import { fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '../lib/api'
import { live } from '../lib/live.svelte'
import { selection } from '../lib/selection.svelte'
import type { Connection, Json, Selected, TreeNode } from '../lib/types'
import { ui } from '../lib/ui.svelte'
import Header from './Header.svelte'
import MethodRow from './MethodRow.svelte'
import ObjectTree from './ObjectTree.svelte'
import PreviewPanel from './PreviewPanel.svelte'
import PropertyPanel from './PropertyPanel.svelte'
import PropertyRow from './PropertyRow.svelte'
import Toasts from './Toasts.svelte'

const connected: Connection = {
  state: 'connected',
  app: { pid: 7, name: 'shop', path: '/shop', port: 5010, host: '127.0.0.1', launched: true, elsewhere: false },
  message: '',
}
const node = (id: string, parent: string | null, order = 0): TreeNode => ({
  id, parent, type: 'QWidget', name: id, label: '', visible: true, enabled: true, order,
})

beforeEach(() => {
  live.apply({ type: 'connection', connection: { state: 'idle', app: null, message: '' } })
  live.apply({ type: 'tree', reset: true, changes: [] })
  ui.dialog = null
})

describe('ObjectTree', () => {
  function show(nodes: TreeNode[]) {
    vi.spyOn(api, 'select').mockImplementation(async (id) => ({ id: id!, type: '', path: '', name: '', query: '', exact: '', window: '', properties: [] }))
    vi.spyOn(api, 'methods').mockResolvedValue([])
    live.apply({ type: 'connection', connection: connected })
    live.apply({ type: 'tree', reset: true, changes: nodes.map((n) => ({ op: 'set', node: n })) })
    render(ObjectTree)
  }

  it('offers to connect when there is no application', async () => {
    render(ObjectTree)
    await userEvent.click(screen.getByRole('button', { name: 'Connect…' }))
    expect(ui.dialog).toBe('connect')
  })

  it('can be used with the keys', async () => {
    show([node('w', null), node('a', 'w', 0), node('b', 'w', 1), node('c', 'b', 0)])
    const tree = screen.getByRole('tree')
    tree.focus()
    await userEvent.keyboard('{ArrowDown}{ArrowDown}{ArrowDown}')
    expect(selection.id).toBe('b')
    await userEvent.keyboard('{ArrowRight}{ArrowRight}')
    expect(selection.id).toBe('c')
    await userEvent.keyboard('{ArrowLeft}{ArrowLeft}')
    expect(selection.id).toBe('b')
    expect(screen.queryByRole('treeitem', { name: /^c/ })).toBeNull()
    await userEvent.keyboard('{End}{Home}')
    expect(selection.id).toBe('w')
  })

  it('draws only the rows that can be seen of ten thousand', () => {
    show([node('w', null), ...Array.from({ length: 10_000 }, (_, i) => node(`n${i}`, 'w', i))])
    expect(screen.getByText('10001')).toBeInTheDocument()
    expect(screen.getAllByRole('treeitem').length).toBeLessThan(80)
  })

  it('goes from the filter to the first match, and counts the matches', async () => {
    show([node('w', null), node('a', 'w', 0), node('box', 'w', 1), node('b1', 'box', 0), node('b2', 'box', 1)])
    const filter = screen.getByRole('searchbox')
    await userEvent.type(filter, 'b')
    expect(screen.getByText('3 of 5')).toBeInTheDocument()
    await userEvent.keyboard('{ArrowDown}')
    expect(selection.id).toBe('box') // not the window above it, which is only on the way there
    expect(screen.getByRole('tree')).toHaveFocus()
    await userEvent.keyboard('{ArrowDown}')
    expect(selection.id).toBe('b1')
    await userEvent.type(filter, '2{Enter}')
    expect(selection.id).toBe('b2')
    await userEvent.clear(filter)
    expect(screen.getByText('5')).toBeInTheDocument()
  })

  it('says when the tree may be old', async () => {
    show([node('w', null)])
    live.apply({ type: 'objects', problem: 'The application has stopped telling what is in its object tree.' })
    expect(await screen.findByRole('alert')).toHaveTextContent('stopped telling')
    live.apply({ type: 'objects', problem: '' })
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
  })

  it('says when the selected object is gone', async () => {
    show([node('w', null), node('a', 'w')])
    await selection.select('a')
    live.apply({ type: 'tree', reset: false, changes: [{ op: 'remove', id: 'a' }] })
    expect(selection.id).toBeNull()
    expect(selection.problem).toContain('does not exist')
  })
})

describe('PropertyRow', () => {
  function show(value: Json, read_only = false, onset = vi.fn(async () => true)) {
    render(PropertyRow, { property: { name: 'text', value, read_only }, object: '7', onset, oncheck: vi.fn() })
    return onset
  }

  it('changes a value with Enter, and leaves it with Escape', async () => {
    const onset = show('old')
    await userEvent.click(screen.getByRole('button', { name: /^text: old/ }))
    await userEvent.keyboard('new{Escape}')
    expect(onset).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: /^text: old/ }))
    await userEvent.keyboard('new{Enter}')
    expect(onset).toHaveBeenCalledExactlyOnceWith('7', 'new')
  })

  it('keeps numbers numbers', async () => {
    const onset = show(4)
    await userEvent.click(screen.getByRole('button', { name: /^text: 4/ }))
    await userEvent.keyboard('x{Enter}')
    expect(screen.getByRole('alert')).toHaveTextContent('number')
    await userEvent.clear(screen.getByRole('textbox'))
    await userEvent.keyboard('5{Enter}')
    expect(onset).toHaveBeenCalledExactlyOnceWith('7', 5)
  })

  it('puts a switch back when the application refuses', async () => {
    const onset = show(true, false, vi.fn(async () => false))
    const box = screen.getByRole('checkbox')
    await fireEvent.click(box)
    await waitFor(() => expect(box).toBeChecked())
    expect(onset).toHaveBeenCalledWith('7', false)
  })

  it('cannot change what is read-only', () => {
    show('old', true)
    expect(screen.queryByRole('button', { name: /Change it/ })).toBeNull()
  })
})

describe('PropertyRow with the keys', () => {
  it('has the focus again after a value was changed or left', async () => {
    render(PropertyRow, { property: { name: 'text', value: 'old', read_only: false }, object: '7', onset: vi.fn(async () => true), oncheck: vi.fn() })
    for (const end of ['x{Enter}', 'x{Escape}']) {
      await userEvent.click(screen.getByRole('button', { name: /^text: / }))
      await userEvent.keyboard(end)
      await waitFor(() => expect(screen.getByRole('button', { name: /^text: / })).toHaveFocus())
    }
  })
})

describe('PropertyPanel', () => {
  const selected = { id: '1', type: 'QLabel', path: '', name: 'label', query: '{}', exact: '{}', window: '1', properties: [] }

  it('lists methods that look the same', async () => {
    vi.spyOn(api, 'select').mockResolvedValue(selected)
    const number = { name: 'setNum', parameters: [{ name: 'arg0', default: 0 }] }
    vi.spyOn(api, 'methods').mockResolvedValue([number, { name: 'clear', parameters: [] }, number])
    await selection.select('1')
    render(PropertyPanel)
    await userEvent.click(screen.getByRole('tab', { name: /Methods/ }))
    expect(screen.getAllByRole('button', { name: 'Call setNum' })).toHaveLength(2)
    await userEvent.type(screen.getByRole('searchbox'), 'clear')
    expect(screen.getAllByRole('button', { name: /^Call/ })).toHaveLength(1)
  })

  it('takes nothing that was typed for one object to the next', async () => {
    const properties = [{ name: 'text', value: 'Hello', read_only: false }]
    vi.spyOn(api, 'select').mockImplementation(async (id) => ({ ...selected, id: id!, properties: [{ ...properties[0], value: `of ${id}` }] }))
    vi.spyOn(api, 'methods').mockImplementation(async (id) => [{ name: 'move', parameters: id === '1' ? [{ name: 'x', default: 0 }] : [{ name: 'to', default: 'left' }, { name: 'y', default: 1 }] }])
    const write = vi.spyOn(api, 'setProperty').mockResolvedValue(undefined)
    await selection.select('1')
    render(PropertyPanel)
    await userEvent.click(screen.getByRole('button', { name: /^text: of 1/ }))
    await userEvent.keyboard('half')
    await selection.select('2')
    expect(await screen.findByRole('button', { name: /^text: of 2/ })).toBeVisible()
    expect(screen.queryByRole('textbox', { name: 'text' })).toBeNull()
    expect(write).not.toHaveBeenCalled()

    await selection.select('1')
    await userEvent.click(screen.getByRole('tab', { name: /Methods/ }))
    await userEvent.type(await screen.findByLabelText('x'), '2')
    await selection.select('2')
    expect(await screen.findByLabelText('to')).toHaveValue('left')
    expect(screen.getByLabelText('y')).toHaveValue('1')
  })

  it('says at once what was selected, and that it is read when that takes a while', async () => {
    const node = (id: string, type: string, name: string): TreeNode => ({ id, parent: null, type, name, label: '', visible: true, enabled: true, order: 0 })
    live.apply({ type: 'tree', reset: true, changes: [{ op: 'set', node: node('1', 'QLabel', 'label') }, { op: 'set', node: node('2', 'QLineEdit', 'nameEdit') }] })
    vi.spyOn(api, 'methods').mockResolvedValue([])
    const properties = [{ name: 'text', value: 'Hello', read_only: false }]
    const select = vi.spyOn(api, 'select').mockResolvedValue({ ...selected, properties })
    await selection.select('1')
    render(PropertyPanel)
    const list = screen.getByRole('tabpanel')
    expect(list.inert).toBeFalsy()

    let answer!: (detail: Selected) => void
    select.mockReturnValue(new Promise((resolve) => (answer = resolve)))
    const selecting = selection.select('2')
    expect(await screen.findByRole('heading', { name: 'nameEdit' })).toBeVisible()
    expect(screen.getByText('QLineEdit')).toBeVisible()
    expect(screen.getByRole('button', { name: /Check exists/ })).toBeDisabled()
    expect(list.inert).toBe(true) // what is in it belongs to the object before
    expect(list).toHaveTextContent('Hello')
    expect(screen.queryByText('Reading…')).toBeNull()
    expect(await screen.findByText('Reading…')).toBeVisible()
    expect(list).not.toBeVisible()

    answer({ ...selected, id: '2', type: 'QLineEdit', name: 'nameEdit', properties: [{ ...properties[0], value: 'Anna' }] })
    await selecting
    await waitFor(() => expect(list).toBeVisible())
    expect(screen.getByRole('tabpanel')).toBe(list) // the same one: it stays where one has scrolled to
    expect(list).toHaveTextContent('Anna')
    expect(list.inert).toBeFalsy()
    expect(screen.queryByText('Reading…')).toBeNull()
  })
})

describe('PreviewPanel', () => {
  it('says what to do while one picks, and what one points at', async () => {
    live.apply({ type: 'connection', connection: connected })
    live.apply({ type: 'tree', reset: true, changes: [{ op: 'set', node: { id: '7', parent: null, type: 'QPushButton', name: 'addButton', label: 'Add', visible: true, enabled: true, order: 0 } }] })
    render(PreviewPanel)
    expect(screen.queryByText(/Point at an object/)).toBeNull()
    live.apply({ type: 'marker', on: true })
    expect(await screen.findByText(/Point at an object in the application and hold still/)).toBeVisible()
    live.apply({ type: 'picked', id: '7', final: false })
    expect(await screen.findByText('addButton (QPushButton)')).toBeVisible()
    const mark = vi.spyOn(api, 'mark').mockResolvedValue(undefined)
    await userEvent.click(screen.getByRole('button', { name: 'Stop picking' }))
    expect(mark).toHaveBeenCalledExactlyOnceWith(false)
    vi.spyOn(api, 'select').mockResolvedValue({ ...({} as Selected), id: '7', type: 'QPushButton', properties: [] })
    live.apply({ type: 'marker', on: false })
    await waitFor(() => expect(screen.queryByText(/Point at an object/)).toBeNull())
  })
})

describe('MethodRow', () => {
  it('calls with arguments of the right kinds', async () => {
    const oncall = vi.fn()
    render(MethodRow, {
      method: { name: 'move', parameters: [{ name: 'x', default: 0 }, { name: 'to', default: '' }, { name: 'now', default: false }] },
      oncall,
    })
    await userEvent.clear(screen.getByLabelText('x'))
    await userEvent.type(screen.getByLabelText('x'), '12')
    await userEvent.type(screen.getByLabelText('to'), 'left')
    await userEvent.click(screen.getByLabelText('now'))
    await userEvent.click(screen.getByRole('button', { name: 'Call move' }))
    expect(oncall).toHaveBeenCalledWith([12, 'left', true])
  })
})

describe('Header', () => {
  it('offers only what is possible now', async () => {
    render(Header)
    expect(screen.getByRole('button', { name: /Record/ })).toBeDisabled()
    expect(screen.getByRole('button', { name: /Run tests/ })).toBeDisabled()
    live.apply({ type: 'connection', connection: connected })
    await waitFor(() => expect(screen.getByRole('button', { name: /Record/ })).toBeEnabled())
    expect(screen.getByRole('button', { name: /^Application: shop/ })).toBeInTheDocument()
  })

  it('can cancel a start', async () => {
    const disconnect = vi.spyOn(api, 'disconnect').mockResolvedValue(connected)
    live.apply({ type: 'connection', connection: { state: 'connecting', app: null, message: 'Connecting to shop…' } })
    render(Header)
    expect(screen.getByText('Connecting to shop…')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(disconnect).toHaveBeenCalledExactlyOnceWith(false)
  })
})

describe('An assistant in the window', () => {
  it('is in the header with what it did last', async () => {
    render(Header)
    expect(screen.queryByRole('button', { name: /^AI assistants here/ })).toBeNull()
    live.apply({ type: 'assistant', assistant: { enabled: true, names: ['Claude Code'], last: { text: 'clicked saveButton', t: 1 } } })
    const chip = await screen.findByRole('button', { name: 'AI assistants here: Claude Code' })
    expect(chip).toHaveTextContent('clicked saveButton')
    await userEvent.click(chip)
    expect(ui.dialog).toBe('assistant')
    live.apply({ type: 'assistant', assistant: { enabled: true, names: [], last: null } })
  })
})

describe('Toasts', () => {
  it('has a check mark only for what was done', async () => {
    render(Toasts)
    const mark = () => screen.getByText(/./, { selector: 'p' }).closest('.toast')!.className
    ui.say('The application has no such object now.', 'warning')
    await waitFor(() => expect(mark()).toContain('warning'))
    ui.toasts = []
    ui.say('The query finds 3 objects; this is the first.')
    await waitFor(() => expect(mark()).toContain('info'))
    ui.toasts = []
    ui.say('The query is copied.', 'done')
    await waitFor(() => expect(mark()).toContain('done'))
    ui.toasts = []
  })

  it('keeps errors until they are dismissed, and the others while one is at them', async () => {
    vi.useFakeTimers()
    try {
      render(Toasts)
      ui.say('It could not be saved.', 'error')
      ui.say('The query is copied.', 'done')
      const box = document.querySelector('.toasts')!
      await fireEvent.pointerEnter(box)
      vi.advanceTimersByTime(60_000)
      expect(ui.toasts.map((toast) => toast.text)).toEqual(['It could not be saved.', 'The query is copied.'])
      await fireEvent.focusIn(box)
      await fireEvent.pointerLeave(box)
      vi.advanceTimersByTime(60_000)
      expect(ui.toasts).toHaveLength(2)
      await fireEvent.focusOut(box)
      vi.advanceTimersByTime(3000)
      expect(ui.toasts.map((toast) => toast.text)).toEqual(['It could not be saved.'])
      ui.say('The query is copied.', 'done')
      vi.advanceTimersByTime(5000)
      expect(ui.toasts).toHaveLength(1)
      ui.toasts = []
    } finally {
      vi.useRealTimers()
    }
  })

  it('can offer to take something back', async () => {
    const run = vi.fn()
    render(Toasts)
    ui.say('nameEdit has another query now.', 'done', { label: 'Undo', run })
    await userEvent.click(await screen.findByRole('button', { name: 'Undo' }))
    expect(run).toHaveBeenCalledOnce()
    expect(ui.toasts).toEqual([])
  })
})
