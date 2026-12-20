// The selected object: what is known about it, and picking another one.
import * as api from './api'
import { keep, kept } from './kept'
import { changed, live, onMessage } from './live.svelte'
import type { Json, Method, PropertyChange, Scope, Selected } from './types'
import { attempt, messageOf } from './ui.svelte'

/** Windows that come and go by themselves. */
const PASSING = /^(QMenu|QTipLabel|QComboBoxPrivateContainer|QSplashScreen)$/

class Selection {
  id = $state<string | null>(null)
  detail = $state.raw<Selected | null>(null)
  methods = $state.raw<Method[] | null>(null)
  /** What was known of the object before, until this one is read: so a panel need not be empty meanwhile. */
  before = $state.raw<{ detail: Selected | null; methods: Method[] | null } | null>(null)
  problem = $state('')
  loading = $state(false)
  scope = $state<Scope>(kept<Scope>('scope', 'window') === 'object' ? 'object' : 'window')
  opened = $state.raw<ReadonlySet<string>>(new Set())
  /** The object under the pointer in the application, while picking. */
  pointed = $state<string | null>(null)
  /** Nobody has chosen anything since the connection was made: the first window that can be seen is selected then. */
  #untouched = true
  #asked = 0
  /** Changes that came before the answer they belong to. */
  #early: PropertyChange[] = []

  async select(id: string | null): Promise<void> {
    this.#untouched = false
    const asked = ++this.#asked
    const again = id === this.id
    this.id = id
    this.problem = ''
    if (!again) {
      this.before = { detail: this.detail ?? this.before?.detail ?? null, methods: this.methods ?? this.before?.methods ?? null }
      this.detail = null
      this.methods = null
    }
    if (id !== null) this.reveal(id)
    this.loading = id !== null
    this.#early = []
    try {
      const detail = await api.select(id, this.scope)
      if (asked !== this.#asked) return
      this.detail = detail && { ...detail, properties: changed(detail.properties, this.#early) }
      this.#early = []
      const methods = id === null ? null : await api.methods(id)
      if (asked === this.#asked) this.methods = methods
    } catch (error) {
      if (asked === this.#asked) this.problem = messageOf(error)
    } finally {
      if (asked === this.#asked) {
        this.loading = false
        this.before = null
      }
    }
  }

  setScope(scope: Scope): void {
    this.scope = scope
    keep('scope', scope)
    if (this.id !== null) void this.select(this.id)
  }

  /** Open everything the object is in. */
  reveal(id: string): void {
    const path = live.tree.pathTo(id).slice(0, -1)
    if (path.some((node) => !this.opened.has(node.id)))
      this.opened = new Set([...this.opened, ...path.map((node) => node.id)])
  }

  toggle(id: string, open = !this.opened.has(id)): void {
    const opened = new Set(this.opened)
    if (open) opened.add(id)
    else opened.delete(id)
    this.opened = opened
  }

  /** Change a property of the object `id`; nothing happens when another one was selected since. */
  async setProperty(id: string, name: string, value: Json): Promise<boolean> {
    if (id !== this.id) return false
    return (await attempt(() => api.setProperty(id, name, value))) !== undefined
  }

  /** The application tells about changed properties of the selected object. */
  change(changes: PropertyChange[]): void {
    if (this.loading) this.#early.push(...changes)
    if (this.detail) this.detail = { ...this.detail, properties: changed(this.detail.properties, changes) }
  }

  /** The application is another one. */
  begin(): void {
    this.clear()
    this.opened = new Set()
    this.#untouched = true
  }

  /** Select the first window, when it is for the page to choose: something to look at is better than an empty panel. */
  async lookAtAWindow(): Promise<void> {
    if (!this.#untouched || this.id !== null || !live.connected) return
    const window = live.tree.childrenOf(null).find((node) => node.widget && node.visible && !PASSING.test(node.type))
    if (!window) return
    const selecting = this.select(window.id)
    this.#untouched = true // until somebody chooses: a splash screen goes away, and the real window comes
    await selecting
  }

  /** The selected object is gone. */
  lost(): void {
    this.clear()
    if (!this.#untouched) this.problem = 'The object does not exist any more.'
  }

  clear(): void {
    this.#asked++
    this.id = this.detail = this.methods = this.before = this.pointed = null
    this.problem = ''
    this.loading = false
  }
}

export const selection = new Selection()

let application = 0 // the process the selection belongs to

onMessage((message) => {
  if (message.type === 'properties') {
    if (message.object === selection.id) selection.change(message.changes)
  } else if (message.type === 'picked') {
    selection.pointed = message.final ? null : message.id
    selection.reveal(message.id)
    if (message.final && message.id !== selection.id) void selection.select(message.id)
  } else if (message.type === 'marker' && !message.on) {
    // Ended by hand: what was pointed at last is what was meant. A final pick does the same, and once is enough.
    const id = selection.pointed
    selection.pointed = null
    if (id !== null && id !== selection.id) void selection.select(id)
  } else if (message.type === 'connection') {
    const pid = message.connection.state === 'connected' ? (message.connection.app?.pid ?? 0) : 0
    if (pid !== application) {
      application = pid
      selection.begin()
    }
  } else if (message.type === 'tree') {
    if (selection.opened.size === 0 && live.tree.nodes.size > 0) {
      // the outermost objects are open from the start
      selection.opened = new Set(live.tree.childrenOf(null).map((node) => node.id))
    }
    if (selection.id !== null && !message.reset && message.changes.some((c) => c.op === 'remove' && c.id === selection.id)) {
      selection.lost()
    }
    void selection.lookAtAWindow()
  } else if (message.type === 'ready' && selection.id !== null) {
    // After a lost connection of the page: changes may have been missed.
    void selection.select(live.tree.nodes.has(selection.id) ? selection.id : null)
  }
})
