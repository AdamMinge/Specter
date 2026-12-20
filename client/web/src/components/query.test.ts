import { render, screen, waitFor, within } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { editQuery, fixObject } from '../lib/actions'
import * as api from '../lib/api'
import { live } from '../lib/live.svelte'
import { repairs } from '../lib/repairs.svelte'
import { selection } from '../lib/selection.svelte'
import type { Selected, Shown } from '../lib/types'
import { ui } from '../lib/ui.svelte'
import QueryDialog from './dialogs/QueryDialog.svelte'

const OLD = '{"properties":{"objectName":"okButton","text":"OK"},"type":"^QPushButton$"}'
const none: Shown = { count: 0, ids: [], picture: null, frames: {}, without: [{ part: 'type', count: 0 }, { part: 'objectName', count: 0 }, { part: 'text', count: 1 }] }
const one: Shown = { count: 1, ids: ['7'], picture: { seq: 1, width: 200, height: 100 }, frames: { 7: { x: 10, y: 10, width: 50, height: 20 } }, without: [] }
const saveButton: Selected = {
  id: '7', type: 'QPushButton', path: 'form/saveButton', name: 'saveButton', window: '1', properties: [],
  query: '{"properties":{"objectName":"saveButton"},"type":"^QPushButton$"}',
  exact: '{"order_index":2,"path":"^form/saveButton$","properties":{"enabled":true,"objectName":"saveButton","text":"Save"},"type":"^QPushButton$"}',
}
const dialog = () => screen.getByRole('dialog')
const status = () => within(dialog()).getByRole('status')
const show = () => render(QueryDialog, { query: ui.repair!, ...ui.repairFor })

beforeEach(() => {
  vi.restoreAllMocks()
  vi.spyOn(api, 'names').mockResolvedValue([{ symbol: 'ok', query: OLD, line: 1, uses: 3 }])
  vi.spyOn(api, 'look').mockImplementation(async (query) => (query.includes('"text"') ? none : one))
  vi.spyOn(api, 'changeName').mockResolvedValue({})
  vi.spyOn(api, 'methods').mockResolvedValue([])
  live.apply({ type: 'connection', connection: { state: 'connected', app: { pid: 7, name: 'shop', path: '/shop', port: 5010, host: '127.0.0.1', launched: true, elsewhere: false }, message: '' } })
  live.apply({
    type: 'tree', reset: true,
    changes: [{ op: 'set', node: { id: '7', parent: null, type: 'QPushButton', name: 'saveButton', label: 'Save', visible: true, enabled: true, order: 0 } }],
  })
  selection.clear()
  ui.question = null
  ui.toasts = []
})

describe('an object to be fixed', () => {
  it('says which condition is to blame, and runs the test again once it is left out', async () => {
    const again = vi.fn()
    fixObject(OLD, again)
    show()
    expect(await screen.findByRole('heading', { name: 'Fix ok' })).toBeInTheDocument()
    await waitFor(() => expect(status()).toHaveTextContent('Finds nothing in the application as it is now.'))
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled() // nothing has changed yet
    expect(screen.getAllByText('Leave it out')).toHaveLength(1)
    await userEvent.click(screen.getByRole('button', { name: 'Leave it out' }))
    expect(screen.getByRole('checkbox', { name: 'Text' })).not.toBeChecked()
    await waitFor(() => expect(status()).toHaveTextContent('Finds exactly one object.'))
    await userEvent.click(screen.getByRole('button', { name: 'Save and run again' }))
    await waitFor(() => expect(again).toHaveBeenCalledOnce())
    expect(api.changeName).toHaveBeenCalledExactlyOnceWith('ok', { query: '{"properties":{"objectName":"okButton"},"type":"^QPushButton$"}' })
    expect(ui.repair).toBeNull()
    expect(repairs.has(OLD)).toBe(true)
    ui.toasts.at(-1)?.action?.run()
    await waitFor(() => expect(api.changeName).toHaveBeenLastCalledWith('ok', { query: OLD }))
    await waitFor(() => expect(repairs.has(OLD)).toBe(false))
  })

  it('can run the test again without a connection: an application is started for it', async () => {
    live.apply({ type: 'connection', connection: { state: 'idle', app: null, message: '' } })
    fixObject(OLD, vi.fn())
    show()
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Text' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Save and run again' })).toBeEnabled())
  })

  it('takes the object that is picked, with everything it could be known by', async () => {
    vi.spyOn(api, 'select').mockResolvedValue(saveButton)
    fixObject(OLD)
    show()
    await screen.findByRole('heading', { name: 'Fix ok' })
    live.apply({ type: 'picked', id: '7', final: true })
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Object name is' })).toHaveValue('saveButton'))
    expect(screen.getByRole('checkbox', { name: 'Path' })).not.toBeChecked()
    expect(screen.queryByRole('button', { name: 'Save and run again' })).toBeNull() // nobody said what
    await waitFor(() => expect(status()).toHaveTextContent('Finds exactly one object.'))
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.changeName).toHaveBeenCalledExactlyOnceWith('ok', { query: saveButton.query }))
  })

  it('asks before a name stands for another kind of object', async () => {
    fixObject(OLD)
    show()
    const type = await screen.findByRole('textbox', { name: 'Type is' })
    await userEvent.clear(type)
    await userEvent.type(type, 'QLabel')
    await screen.findByRole('heading', { name: 'Fix ok' })
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(ui.question?.message).toContain('ok is a QPushButton, and this finds a QLabel')
    ui.question?.answer(false)
    await Promise.resolve()
    expect(api.changeName).not.toHaveBeenCalled()
    expect(ui.repair).not.toBeNull()
  })

  it('copies the query of an object that is in no object map', async () => {
    fixObject('{"type":"^QMenu$"}')
    show()
    expect(await screen.findByText(/not in the object map/)).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Fix this object' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Copy the query' })).toBeEnabled()
  })
})

describe('the query of a name', () => {
  it('can be written as a text, which is taken once it is a query', async () => {
    editQuery('ok', OLD)
    show()
    expect(screen.getByRole('heading', { name: 'How ok is found' })).toBeInTheDocument()
    await userEvent.click(screen.getByText('As text'))
    const text = screen.getByRole('textbox', { name: 'The query as text' })
    await userEvent.clear(text)
    await userEvent.paste('{"type":')
    expect(status()).toHaveTextContent('This is not a query yet.')
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
    await userEvent.paste('"Button$"}')
    expect(screen.getByRole('combobox', { name: 'Type: how it is compared' })).toHaveValue('matches')
    expect(screen.getByRole('textbox', { name: 'Type is' })).toHaveValue('Button$')
    expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled()
  })

  it('can be changed without an application', async () => {
    live.apply({ type: 'connection', connection: { state: 'idle', app: null, message: '' } })
    editQuery('ok', OLD)
    show()
    expect(status()).toHaveTextContent('Connect to the application to see what this finds.')
    expect(api.look).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('checkbox', { name: 'Text' }))
    expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled()
  })
})
