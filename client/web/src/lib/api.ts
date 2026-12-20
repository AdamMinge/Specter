// The one place the page talks HTTP. Same origin; the launcher's HttpOnly cookie carries the token, so there is no
// token in the code, in storage or in a header.
import type {
  Addition,
  Breakpoint,
  Connection,
  Control,
  Evaluated,
  Finding,
  Found,
  Items,
  Json,
  Method,
  NameEntry,
  PastRun,
  Process,
  Program,
  RunDetail,
  RunSettings,
  RunSummary,
  Scope,
  Selected,
  Settings,
  Shown,
  SuiteApp,
  TestDetail,
} from './types'

export class ApiError extends Error {
  readonly status: number
  /** What the page can act on: "exists", "changed", "not_now" or "cancelled". */
  readonly code: string

  constructor(status: number, message: string, code = '') {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}


export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, credentials: 'same-origin' }
  if (body !== undefined) {
    init.headers = { 'Content-Type': 'application/json' }
    init.body = JSON.stringify(body)
  }
  let response: Response
  try {
    response = await fetch(`/api${path}`, init)
  } catch {
    throw new ApiError(0, "Specter's server does not answer. The window connects again by itself when it does.")
  }
  const raw = await response.text().catch(() => '')
  let data: unknown
  try {
    data = raw.trim() === '' ? undefined : JSON.parse(raw)
  } catch {
    throw new ApiError(response.status, 'Specter sent an answer that cannot be read.')
  }
  if (response.ok) return data as T
  if (response.status === 403) throw new ApiError(403, 'This window belongs to a Specter that has ended. Open Specter again.') // the token is missing or wrong
  const { message, code } = (data && typeof data === 'object' ? data : {}) as { message?: string; code?: string }
  throw new ApiError(response.status, message || `The request failed (${response.status}).`, code)
}

/** The launcher opens `/?token=…`; once the cookie is set the token has no business in the address. */
export function stripTokenFromUrl(): void {
  const url = new URL(window.location.href)
  if (!url.searchParams.has('token')) return
  url.searchParams.delete('token')
  window.history.replaceState(null, '', url.pathname + url.search + url.hash)
}

const get = <T>(path: string) => request<T>('GET', path)
const post = <T = unknown>(path: string, body?: unknown) => request<T>('POST', path, body)
const put = <T = unknown>(path: string, body: unknown) => request<T>('PUT', path, body)
const key = encodeURIComponent

// -- the application ----------------------------------------------------------------
export const processes = () => get<Process[]>('/processes')
export const launch = (program: Program) => post<Connection>('/connection/launch', { ...program })
export const attach = (pid: number) => post<Connection>('/connection/attach', { pid })
/** An application that has the server in it already, also on another computer. */
export const reach = (host: string, port: number, token = '') => post<Connection>('/connection/reach', { host, port, token })
export const disconnect = (stopApp: boolean) => post<Connection>('/connection/disconnect', { stop_app: stopApp })

// -- objects ------------------------------------------------------------------------
export const select = (id: string | null, scope: Scope) => post<Selected | null>('/selection', { id, scope })
export const methods = (id: string) => get<Method[]>(`/objects/${key(id)}/methods`)
export const setProperty = (id: string, name: string, value: Json) =>
  put(`/objects/${key(id)}/properties/${key(name)}`, { value })
export const callMethod = (id: string, method: string, args: Json[]) =>
  post(`/objects/${key(id)}/call`, { method, args })
export const find = (query: string) => post<string[]>('/find', { query })
/** What a query finds, with a picture of where. */
export const look = (query: string) => post<Shown>('/find/shown', { query })
export const foundUrl = (seq: number) => `/api/find/${seq}.png`
/** The entries of a table, list, tree, combo box or tab bar: those below `parent` (an item's `below`), from a row on. */
export const items = (id: string, parent = '', firstRow = 0, rows = 200) =>
  get<Items>(`/objects/${key(id)}/items?parent=${key(parent)}&first_row=${firstRow}&rows=${rows}`)
export const previewUrl = (seq: number) => `/api/preview/${seq}.png`
export const pickAt = (x: number, y: number) => post<{ id: string }>('/preview/pick', { x, y })
export const mark = (on: boolean) => post('/marker', { on })

// -- the recording ------------------------------------------------------------------
export const startRecording = (keep: boolean) => post('/recorder/start', { keep })
export const stopRecording = () => post('/recorder/stop')
export const clearRecording = () => post('/recorder/clear')
/** Several at once are one step to undo. */
export const addToRecording = (additions: Addition[], object: string | null = null, after: number | null = null) =>
  post<{ seqs: number[] }>('/recorder/add', { additions, object, after })
/** Put steps after another one; null: at the beginning. */
export const moveRecorded = (seqs: number[], after: number | null) => post('/recorder/move', { seqs, after })
export const changeRecorded = (seq: number, change: { args?: Record<string, Json>; object?: string }) =>
  put(`/recorder/events/${seq}`, change)
export const removeFromRecording = (seqs: number[]) => post('/recorder/remove', { seqs })
export const undoRecording = () => post('/recorder/undo')
export const redoRecording = () => post('/recorder/redo')
export const renameRecorded = (query: string, name: string) => post('/recorder/rename', { query, name })
export const recordedScript = () => get<{ script: string; names: string }>('/recorder/script')
export const saveRecording = (name: string, overwrite: boolean) =>
  post<{ test: string }>('/recorder/save', { name, overwrite })
export const snippet = () => post<{ text: string }>('/recorder/snippet')
export const runRecording = (stopOnEntry = false) => post('/recorder/run', { stop_on_entry: stopOnEntry })

// -- scripts ------------------------------------------------------------------------
export const runTest = (test: string, stopOnEntry = false) =>
  post('/script/run', { test, stop_on_entry: stopOnEntry })
export const control = (command: Control) => post('/script/control', { command })
/** `text`: what the editor has, when it is not saved. */
export const setBreakpoints = (file: string, breakpoints: Breakpoint[], text?: string) =>
  put('/script/breakpoints', { file, breakpoints, text })
/** Where the script is paused; `frame` counts from the innermost one. */
export const evaluate = (expression: string, frame: number) => post<Evaluated>('/script/evaluate', { expression, frame })
export const scriptApi = () => get<{ name: string; signature: string; doc: string }[]>('/script/api')
export const clearConsole = () => post('/console/clear')
export const consolePictureUrl = (id: number) => `/api/console/pictures/${id}.png`

// -- the suite ----------------------------------------------------------------------
export interface FileText {
  name: string
  text: string
  etag: string
}
/** `anyway`: also while a file of the suite that is open now has unsaved text. The page has asked about that itself. */
export const openSuite = (path: string, create: boolean, anyway: boolean) => post('/suite/open', { path, create, anyway })
export const closeSuite = (anyway: boolean) => post('/suite/close', { anyway })
export const setSuiteApp = (app: SuiteApp) => put('/suite/app', app)
export const addTest = (name: string) => post<{ test: string }>(`/suite/tests/${key(name)}`)
export const copyTest = (name: string, to: string) => post<{ test: string }>(`/suite/tests/${key(name)}/copy`, { name: to })
export const renameTest = (name: string, to: string) => post<{ test: string }>(`/suite/tests/${key(name)}/rename`, { name: to })
export const saveRunSettings = (settings: RunSettings) => put('/suite/settings', settings)
/** The lines of all files with this text, whatever its capitals. */
export const search = (text: string) => get<{ found: Found[]; more: boolean }>(`/suite/search?text=${key(text)}`)
/** What cannot work in this text of a file; `unsaved` are the texts the editor has of other files. */
export const checkFile = (file: string, text: string, unsaved: Record<string, string> = {}) =>
  post<Finding[]>('/suite/check', { file, text, unsaved })
export const deleteTest = (name: string) => request('DELETE', `/suite/tests/${key(name)}`)
export const readFile = (name: string) => get<FileText>(`/suite/files/${key(name)}`)
export const writeFile = (name: string, text: string, etag: string | null) =>
  put<{ name: string; etag: string }>(`/suite/files/${key(name)}`, { text, etag })
export const names = () => get<NameEntry[]>('/suite/names')
/** Look for every name in the application; what is found comes as messages. `again`: also when nothing has changed. */
export const checkNames = (again: boolean) => post('/suite/names/check', { again })
export const stopCheckingNames = () => post('/suite/names/check/stop')
export const changeName = (symbol: string, change: { query?: string; rename?: string }) =>
  put(`/suite/names/${key(symbol)}`, change)
export const removeName = (symbol: string) => request('DELETE', `/suite/names/${key(symbol)}`)
export interface RunOptions {
  /** Only tests with one of these, and without those that begin with ~. */
  tags?: string[]
  trace?: boolean
  retries?: number
  update_pictures?: boolean
}
export const runTests = (tests: string[] | null, options: RunOptions = {}) =>
  post<{ id: string }>('/suite/run', { tests, ...options })
export const stopTests = () => post('/suite/stop')
export const results = () => get<RunSummary[]>('/suite/results')
export const history = () => get<Record<string, PastRun[]>>('/suite/history')
/** Take how it looked then as right: `entry` is its place in the entries of the test. */
export const acceptPicture = (run: string, test: string, entry: number) =>
  post<{ picture: string }>(`/suite/results/${key(run)}/accept`, { test, entry })
/** What the application printed during a test. */
export const output = (run: string, test: string) => get<{ text: string }>(`/suite/results/${key(run)}/output/${key(test)}`)
export const result = (id: string) => get<RunDetail>(`/suite/results/${key(id)}`)
/** One test of a run; it is there as soon as the test has ended. */
export const testResult = (run: string, test: string) => get<TestDetail>(`/suite/results/${key(run)}/test/${key(test)}`)
export const resultImageUrl = (run: string, image: string) => `/api/suite/results/${key(run)}/${key(image)}`
/** Into a file the user chooses; the answer is its path, or null when they cancel. */
export const saveReport = (run: string, form: 'xml' | 'html') =>
  post<{ path: string | null }>(reportUrl(run, form).slice('/api'.length))
/** JUnit XML for a CI server, or a page to send to somebody. */
export const reportUrl = (run: string, form: 'xml' | 'html') => `/api/suite/results/${key(run)}/report.${form}`

// -- Specter itself -----------------------------------------------------------------
export const about = () => get<{ version: string; fake: boolean; dialogs: boolean }>('/about')
export const saveSettings = (settings: { library: string; host: string; port: number }) =>
  put<Settings>('/settings', settings)
/** How an AI assistant is connected: the command for Claude Code, and the entry for other programs. */
export const assistantSetup = () => get<{ claude: string; json: string }>('/assistant')
export const allowAssistants = (on: boolean) => put('/assistant', { on })
export const choose = (kind: 'app' | 'library' | 'folder', start = '') =>
  post<{ path: string | null }>('/dialog', { kind, start })
export const keep = (values: Record<string, unknown>) => put('/ui/kept', { values })
/** `files`: those of the suite with text that is not saved; a recording can be unsaved too. */
export const setUnsaved = (unsaved: boolean, files: string[]) => post('/ui/unsaved', { unsaved, files })
export const openFolder = () => post('/ui/open-folder')
