// What the server tells: one WebSocket for the whole page. It sends the whole state first and then every change, so a
// page that was away (a reload, a sleeping computer) only has to connect again.
import { Tree } from './tree'
import type {
  Assistant,
  Connection,
  ConsoleLine,
  Message,
  NamesSearch,
  PlacedBreakpoint,
  Preview,
  Property,
  RecEvent,
  Recorder,
  Run,
  Script,
  Settings,
  Suite,
} from './types'

const IDLE: Connection = { state: 'idle', app: null, message: '' }
const NO_SCRIPT: Script = {
  state: 'idle',
  name: '',
  file: '',
  line: null,
  stack: [],
  reason: '',
  outcome: '',
  message: '',
  problem: '',
  failures: [],
}
const NO_RECORDING: Recorder = {
  state: 'idle',
  truncated: false,
  problem: '',
  count: 0,
  saved: '',
  held: 0,
  undo: '',
  redo: '',
  replay: null,
}
const NO_SEARCH: NamesSearch = { looking: false, done: 0, total: 0, found: {}, problem: '' }
const NO_ASSISTANT: Assistant = { enabled: false, names: [], last: null }
const MAX_LINES = 5000

class Live {
  /** The WebSocket: `down` from a lost connection until it is there again, `ended` when it never will be: another Specter
   *  answers at this address. */
  link = $state<'connecting' | 'open' | 'down' | 'ended'>('connecting')
  /** The whole state has arrived at least once. */
  ready = $state(false)
  connection = $state.raw<Connection>(IDLE)
  settings = $state.raw<Settings | null>(null)
  suite = $state.raw<Suite | null>(null)
  namesSearch = $state.raw<NamesSearch>(NO_SEARCH)
  preview = $state.raw<Preview | null>(null)
  marking = $state(false)
  recorder = $state.raw<Recorder>(NO_RECORDING)
  events = $state.raw<RecEvent[]>([])
  script = $state.raw<Script>(NO_SCRIPT)
  breakpoints = $state.raw<Record<string, PlacedBreakpoint[]>>({})
  run = $state.raw<Run | null>(null)
  lines = $state.raw<ConsoleLine[]>([])
  /** How many lines there were before these. */
  dropped = $state(0)
  assistant = $state.raw<Assistant>(NO_ASSISTANT)
  /** Grows with every change of `tree`, which is too big to be watched node by node. */
  treeVersion = $state(0)
  readonly tree = new Tree()
  /** Why the tree may be old; empty: it is not. */
  treeProblem = $state('')

  get connected(): boolean {
    return this.connection.state === 'connected'
  }
  /** Something has the application for itself. */
  get busy(): boolean {
    return this.recorder.state === 'recording' || this.script.state !== 'idle' || this.testing
  }
  get testing(): boolean {
    return this.run !== null && this.run.state !== 'finished'
  }

  apply(message: Message): void {
    switch (message.type) {
      case 'connection':
        this.connection = message.connection
        break
      case 'settings':
        this.settings = message.settings
        break
      case 'suite':
        if (message.suite?.path !== this.suite?.path) this.run = null // a run belongs to its suite
        this.suite = message.suite
        break
      case 'names_search':
        this.namesSearch = message.names_search
        break
      case 'tree':
        this.tree.apply(message.reset, message.changes)
        this.treeVersion++
        break
      case 'objects':
        this.treeProblem = message.problem
        break
      case 'preview':
        this.preview = message.preview
        break
      case 'marker':
        this.marking = message.on
        break
      case 'recorder':
        this.recorder = message.recorder
        break
      case 'recorder_events':
        this.events = [...this.events.slice(0, message.start), ...message.events]
        break
      case 'script':
        this.script = message.script
        break
      case 'breakpoints':
        this.breakpoints = message.breakpoints
        break
      case 'run':
        this.run = message.run
        break
      case 'console': {
        const before = message.reset ? [] : this.lines
        const last = before.at(-1)?.id ?? 0 // a line can come twice around a new connection
        const added = message.lines.filter((line) => line.id > last)
        this.dropped = message.dropped
        if (added.length > 0 || message.reset) this.lines = [...before, ...added].slice(-MAX_LINES)
        break
      }
      case 'assistant':
        this.assistant = message.assistant
        break
      case 'ready':
        this.ready = true
        break
    }
    for (const listener of [...listeners]) listener(message)
  }
}

export const live = new Live()

type Listener = (message: Message) => void
const listeners = new Set<Listener>()

/** Hear of every message, after the state has taken it in. */
export function onMessage(listener: Listener): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** The properties after some changes, in the order they were in; new ones come last. */
export function changed(
  properties: Property[],
  changes: Extract<Message, { type: 'properties' }>['changes'],
): Property[] {
  const result = [...properties]
  for (const change of changes) {
    const at = result.findIndex((property) => property.name === change.name)
    if (change.op === 'remove') {
      if (at >= 0) result.splice(at, 1)
    } else if (at >= 0) {
      result[at] = { ...result[at], value: change.value, read_only: change.read_only ?? result[at].read_only }
    } else {
      result.push({ name: change.name, value: change.value, read_only: change.read_only ?? false })
    }
  }
  return result
}

const isRefused = () =>
  fetch('/api/about', { credentials: 'same-origin' }).then(
    (answer) => answer.status === 403,
    () => false,
  )

const RECONNECT_MS = [300, 1000, 2000, 5000]

/** Connect, and connect again whenever the connection is lost; returns what ends it. */
export function connect(): () => void {
  let socket: WebSocket | null = null
  let timer: ReturnType<typeof setTimeout> | undefined
  let retry = 0
  let ended = false

  function open(): void {
    const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const ws = new WebSocket(`${scheme}://${window.location.host}/api/events`)
    socket = ws
    ws.onopen = () => {
      retry = 0
      live.link = 'open'
    }
    ws.onmessage = (event) => {
      if (socket !== ws) return
      const message = JSON.parse(String(event.data)) as Message
      if (message.type === 'resync') ws.close() // messages were lost: get everything anew
      else live.apply(message)
    }
    ws.onclose = async () => {
      if (socket !== ws || ended) return
      live.link = 'down'
      // A browser does not tell why a WebSocket was refused; a request does.
      if (retry > 0 && (await isRefused()) && !ended) {
        live.link = 'ended'
        return
      }
      if (!ended) timer = setTimeout(open, RECONNECT_MS[Math.min(retry++, RECONNECT_MS.length - 1)])
    }
  }

  open()
  return () => {
    ended = true
    clearTimeout(timer)
    socket?.close()
  }
}
