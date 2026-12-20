import { render, screen, waitFor } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '../lib/api'
import { files } from '../lib/files.svelte'
import { live } from '../lib/live.svelte'
import type { Connection, Process } from '../lib/types'
import { ui } from '../lib/ui.svelte'
import AssistantDialog from './dialogs/AssistantDialog.svelte'
import ConnectDialog from './dialogs/ConnectDialog.svelte'
import KeysDialog from './dialogs/KeysDialog.svelte'
import SettingsDialog from './dialogs/SettingsDialog.svelte'
import SuiteDialog from './dialogs/SuiteDialog.svelte'

const idle: Connection = { state: 'idle', app: null, message: '' }

beforeEach(() => {
  vi.restoreAllMocks()
  ui.next = null
  live.apply({
    type: 'settings',
    settings: {
      library: '', library_used: '/lib', library_source: 'found', library_exists: true, host: '127.0.0.1', port: 5010,
      recent_apps: [{ path: '/shop', args: '', subprocess: '', folder: '', environment: {}, start_timeout: 30, close_timeout: 5 }], reached: '', recent_suites: [], assistants: false,
    },
  })
})

describe('ConnectDialog', () => {
  it('can cancel a start, and be used again', async () => {
    let fail!: (error: Error) => void
    vi.spyOn(api, 'launch').mockReturnValue(new Promise((_, reject) => (fail = reject)))
    const disconnect = vi.spyOn(api, 'disconnect').mockImplementation(async () => {
      fail(new api.ApiError(409, 'Connecting to shop was cancelled.', 'cancelled'))
      return idle
    })
    ui.dialog = 'connect'
    render(ConnectDialog)
    await userEvent.click(screen.getByRole('button', { name: 'Start' }))
    expect(screen.getByRole('button', { name: 'Connecting…' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(disconnect).toHaveBeenCalledExactlyOnceWith(false)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Start' })).toBeEnabled())
    expect(screen.queryByRole('alert')).toBeNull()
    expect(ui.dialog).toBe('connect')
    await userEvent.keyboard('{Escape}')
    expect(ui.dialog).toBeNull()
  })

  it('starts the application where and with what is asked for', async () => {
    const launch = vi.spyOn(api, 'launch').mockResolvedValue(idle)
    render(ConnectDialog)
    const folder = screen.getByRole('textbox', { name: 'Runs in the folder', hidden: true })
    expect(folder.closest('details')).not.toHaveAttribute('open')
    await userEvent.click(screen.getByText('Folder, variables, launcher, times'))
    await userEvent.type(folder, '/data')
    const variables = screen.getByRole('textbox', { name: /^Environment variables/ })
    await userEvent.type(variables, 'SHOP{Enter}A=1')
    await userEvent.click(screen.getByRole('button', { name: 'Start' }))
    expect(screen.getByRole('alert')).toHaveTextContent('"SHOP" is no variable')
    expect(launch).not.toHaveBeenCalled()
    await userEvent.clear(variables)
    await userEvent.type(variables, 'A=1')
    await userEvent.click(screen.getByRole('button', { name: 'Start' }))
    expect(launch).toHaveBeenCalledExactlyOnceWith({ path: '/shop', args: '', subprocess: '', folder: '/data', environment: { A: '1' }, start_timeout: 30, close_timeout: 5 })
  })

  it('connects to an address', async () => {
    const reach = vi.spyOn(api, 'reach').mockResolvedValue(idle)
    render(ConnectDialog)
    await userEvent.click(screen.getByRole('tab', { name: 'By its address' }))
    const computer = screen.getByRole('textbox', { name: 'Computer' })
    expect(computer).toHaveValue('127.0.0.1')
    expect(screen.getByRole('spinbutton', { name: 'Port' })).toHaveValue(5010)
    await userEvent.clear(computer)
    expect(screen.getByRole('button', { name: 'Connect' })).toBeDisabled()
    await userEvent.type(screen.getByLabelText(/^Token/), 'secret')
    await userEvent.type(computer, 'device{Enter}')
    expect(reach).toHaveBeenCalledExactlyOnceWith('device', 5010, 'secret')
  })

  it('shows which programs use Qt', async () => {
    vi.spyOn(api, 'processes').mockResolvedValue([
      { pid: 2, name: 'shop', path: '/shop', started: 1, qt: true },
      { pid: 1, name: 'bash', path: '/bash', started: 2, qt: false },
    ])
    render(ConnectDialog)
    await userEvent.click(screen.getByRole('tab', { name: 'Attach to a running one' }))
    const [first, second] = await screen.findAllByRole('listitem')
    expect(first).toHaveTextContent(/shop.*Qt/)
    expect(second).not.toHaveTextContent('Qt')
  })

  it('says that it reads the processes, before it says that there is none', async () => {
    let come!: (processes: Process[]) => void
    vi.spyOn(api, 'processes').mockReturnValue(new Promise((resolve) => (come = resolve)))
    render(ConnectDialog)
    await userEvent.click(screen.getByRole('tab', { name: 'Attach to a running one' }))
    expect(screen.getByText('Reading the processes…')).toBeVisible()
    expect(screen.queryByText('No process matches.')).toBeNull()
    come([])
    expect(await screen.findByText('No process matches.')).toBeVisible()
  })

  it('attaches only to a process that one sees', async () => {
    vi.spyOn(api, 'processes').mockResolvedValue([
      { pid: 2, name: 'shop', path: '/shop', started: 1, qt: true },
      { pid: 1, name: 'bash', path: '/bash', started: 2, qt: false },
    ])
    render(ConnectDialog)
    await userEvent.click(screen.getByRole('tab', { name: 'Attach to a running one' }))
    await userEvent.click(await screen.findByRole('radio', { name: /shop/ }))
    expect(screen.getByRole('button', { name: 'Attach' })).toBeEnabled()
    await userEvent.type(screen.getByRole('searchbox', { name: 'Find a process' }), 'bash')
    expect(screen.getByRole('button', { name: 'Attach' })).toBeDisabled()
    await userEvent.clear(screen.getByRole('searchbox', { name: 'Find a process' }))
    expect(screen.getByRole('button', { name: 'Attach' })).toBeEnabled()
  })
})

describe('SuiteDialog', () => {
  it('goes on with what the suite was wanted for', async () => {
    vi.spyOn(api, 'openSuite').mockResolvedValue(undefined)
    ui.dialog = 'suite'
    ui.next = 'save'
    render(SuiteDialog)
    await userEvent.type(screen.getByRole('textbox', { name: 'Folder' }), '/new{Enter}')
    await waitFor(() => expect(ui.dialog).toBe('save'))
    expect(ui.next).toBeNull()
  })

  it('opens another suite without saving only when the user says so', async () => {
    const open = vi.spyOn(api, 'openSuite').mockResolvedValue(undefined)
    const save = vi.spyOn(files, 'saveAll').mockResolvedValue(false)
    const dirty = vi.spyOn(files, 'dirty', 'get').mockReturnValue(['test_a.py'])
    ui.dialog = 'suite'
    ui.next = null
    render(SuiteDialog)
    await userEvent.type(screen.getByRole('textbox', { name: 'Folder' }), '/new{Enter}')
    await waitFor(() => expect(ui.question?.message).toContain('test_a.py is not saved'))
    ui.question!.answer(false)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Open' })).toBeEnabled())
    expect([open.mock.calls.length, ui.dialog]).toEqual([0, 'suite'])
    await userEvent.click(screen.getByRole('button', { name: 'Open' }))
    await waitFor(() => expect(ui.question).not.toBeNull())
    ui.question!.answer(true)
    await waitFor(() => expect(open).toHaveBeenCalledExactlyOnceWith('/new', true, true))
    expect(save).toHaveBeenCalledTimes(2)
    await waitFor(() => expect(ui.dialog).toBeNull())
    dirty.mockRestore()
    save.mockRestore()
  })

  it('forgets it when it is left', async () => {
    ui.dialog = 'suite'
    ui.next = 'save'
    render(SuiteDialog)
    await userEvent.keyboard('{Escape}')
    expect([ui.dialog, ui.next]).toEqual([null, null])
  })
})

describe('SettingsDialog', () => {
  it('does not keep an old error while it tries again', async () => {
    let finish!: () => void
    vi.spyOn(api, 'saveSettings')
      .mockRejectedValueOnce(new api.ApiError(400, 'x is not an IP address.'))
      .mockReturnValueOnce(new Promise((resolve) => (finish = () => resolve(live.settings!))))
    render(SettingsDialog)
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('not an IP address')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(screen.queryByRole('alert')).toBeNull()
    finish()
  })
})

describe('KeysDialog', () => {
  it('lists the keys', () => {
    render(KeysDialog)
    for (const name of ['Record, or stop recording', 'Pick an object in the application', 'Replay the recording'])
      expect(screen.getByText(name)).toBeInTheDocument()
  })
})

describe('AssistantDialog', () => {
  beforeEach(() => {
    vi.spyOn(api, 'assistantSetup').mockResolvedValue({ claude: 'claude mcp add specter -- /specter mcp', json: '{"mcpServers": {}}' })
    live.apply({ type: 'assistant', assistant: { enabled: false, names: [], last: null } })
  })

  it('lets assistants in, and says how one is connected', async () => {
    const allow = vi.spyOn(api, 'allowAssistants').mockResolvedValue(undefined)
    render(AssistantDialog)
    expect(await screen.findByText('claude mcp add specter -- /specter mcp')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('checkbox', { name: /Let assistants work/ }))
    expect(allow).toHaveBeenCalledExactlyOnceWith(true)
    live.apply({ type: 'assistant', assistant: { enabled: true, names: ['Claude Code'], last: null } })
    expect(await screen.findByRole('status')).toHaveTextContent('Here now: Claude Code')
  })

  it('stays off when they cannot be let in', async () => {
    vi.spyOn(api, 'allowAssistants').mockRejectedValue(new api.ApiError(400, 'assistant.json cannot be written.'))
    render(AssistantDialog)
    await userEvent.click(screen.getByRole('checkbox', { name: /Let assistants work/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent('cannot be written')
    expect(screen.getByRole('checkbox', { name: /Let assistants work/ })).not.toBeChecked()
  })
})
