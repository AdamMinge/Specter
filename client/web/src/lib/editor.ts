// The code editor: CodeMirror with Python, breakpoints, the line that runs, and completion of `m.` and `names.`.
import {
  autocompletion,
  closeBrackets,
  closeBracketsKeymap,
  type Completion,
  type CompletionContext,
  completionKeymap,
  type CompletionResult,
} from '@codemirror/autocomplete'
import { defaultKeymap, history, historyKeymap, indentWithTab } from '@codemirror/commands'
import { python } from '@codemirror/lang-python'
import {
  bracketMatching,
  ensureSyntaxTree,
  HighlightStyle,
  indentOnInput,
  indentUnit,
  syntaxHighlighting,
  syntaxTree,
} from '@codemirror/language'
import { highlightSelectionMatches, search, searchKeymap } from '@codemirror/search'
import {
  Annotation,
  ChangeSet,
  Compartment,
  EditorState,
  type Extension,
  RangeSet,
  StateEffect,
  StateField,
  type Text,
} from '@codemirror/state'
import {
  Decoration,
  type DecorationSet,
  drawSelection,
  EditorView,
  gutter,
  GutterMarker,
  highlightActiveLine,
  highlightSpecialChars,
  keymap,
  lineNumbers,
  WidgetType,
} from '@codemirror/view'
import { tags } from '@lezer/highlight'
import { findingKeys, findings, goToFinding, setFindings } from './findings'
import { readable } from './query'
import type { Breakpoint, Evaluated, Finding } from './types'
import { values } from './values'

export interface ScriptCall {
  name: string
  signature: string
  doc: string
}
export interface Hints {
  calls: ScriptCall[]
  names: string[]
}
/** A piece of a line, in characters as one counts them: the other side of Specter counts like that too. */
export interface Word {
  column: number
  length: number
}
export interface EditorOptions {
  readOnly?: boolean
  label: string
  onChange?: (text: string) => void
  onBreakpoints?: (breakpoints: Breakpoint[]) => void
  /** The condition of the breakpoint at a line is wanted: a right click there, or Shift+F9. */
  onCondition?: (line: number, condition: string) => void
  onSave?: () => void
  /** The object a query did not find is to be mended. */
  onFix?: (query: string) => void
  hints?: () => Hints
  /** While the script is paused in this file: the line of its chosen frame, and what an expression is there. */
  paused?: { line: () => number | null; value: (expression: string) => Promise<Evaluated | null> }
}

/** A change that came from outside, which is not told back. */
const external = Annotation.define<boolean>()

// -- breakpoints ----------------------------------------------------------------------
class Dot extends GutterMarker {
  constructor(
    readonly condition = '',
    readonly error = '',
  ) {
    super()
  }
  override eq(other: Dot): boolean {
    return other.condition === this.condition && other.error === this.error
  }
  override toDOM(): Node {
    const dot = document.createElement('span')
    dot.className = `cm-breakpoint${this.condition ? ' conditional' : ''}${this.error ? ' wrong' : ''}`
    dot.title = this.error || (this.condition ? `Stops when ${this.condition}` : 'Stops here. Right click: only when something is so')
    return dot
  }
}
const DOT = new Dot()
type Shown = Breakpoint & { error?: string }
const setBreakpoints = StateEffect.define<Shown[]>()

/** Only lines that exist; each once, in order. */
const valid = (points: Shown[], doc: Text): Shown[] =>
  [...new Map(points.map((point) => [point.line, point])).values()]
    .filter(({ line }) => line >= 1 && line <= doc.lines)
    .sort((a, b) => a.line - b.line)
const told = (points: Shown[]): Breakpoint[] => points.map(({ line, condition }) => ({ line, condition }))
const keyOf = (points: Breakpoint[]) => JSON.stringify(told(points))

const breakpointField = StateField.define<RangeSet<GutterMarker>>({
  create: () => RangeSet.empty,
  update(dots, transaction) {
    let next = dots.map(transaction.changes) // they stay with their lines while one types
    for (const effect of transaction.effects) {
      if (effect.is(setBreakpoints))
        next = RangeSet.of(
          valid(effect.value, transaction.state.doc).map(({ line, condition, error }) =>
            new Dot(condition, error).range(transaction.state.doc.line(line).from),
          ),
        )
    }
    return next
  },
})
function breakpointsOf(state: EditorState): Shown[] {
  const points = new Map<number, Shown>()
  const dots = state.field(breakpointField).iter()
  for (; dots.value; dots.next()) {
    const line = state.doc.lineAt(dots.from).number
    const { condition, error } = dots.value as Dot
    if (!points.has(line)) points.set(line, { line, condition, error })
  }
  return [...points.values()]
}
function toggled(state: EditorState, line: number): StateEffect<Shown[]> {
  const points = breakpointsOf(state)
  const others = points.filter((point) => point.line !== line)
  return setBreakpoints.of(others.length < points.length ? others : [...points, { line, condition: '' }])
}

// -- the text that runs -----------------------------------------------------------------
/** The text a script was started with, and what was typed since: the debugger speaks of its lines, not of today's. */
const begins = StateEffect.define<null>()
const startField = StateField.define<{ doc: Text; changes: ChangeSet }>({
  create: (state) => ({ doc: state.doc, changes: ChangeSet.empty(state.doc.length) }),
  update(start, transaction) {
    if (transaction.effects.some((effect) => effect.is(begins))) {
      const { doc } = transaction.state
      return { doc, changes: ChangeSet.empty(doc.length) }
    }
    return transaction.docChanged ? { doc: start.doc, changes: start.changes.compose(transaction.changes) } : start
  },
})
/** Where a line of that text begins now; null when it had no such line. */
function placeOf(state: EditorState, line: number): number | null {
  const { doc, changes } = state.field(startField)
  if (line < 1 || line > doc.lines) return null
  return state.doc.lineAt(changes.mapPos(doc.line(line).from, 1)).from
}

// -- the line that runs -----------------------------------------------------------------
const setRunning = StateEffect.define<number | null>()
const runningLine = Decoration.line({ class: 'cm-running' })
const runningField = StateField.define<DecorationSet>({
  create: () => Decoration.none,
  update(lines, transaction) {
    let next = lines.map(transaction.changes)
    for (const effect of transaction.effects) {
      if (!effect.is(setRunning)) continue
      const place = effect.value === null ? null : placeOf(transaction.state, effect.value)
      next = place === null ? Decoration.none : Decoration.set([runningLine.range(place)])
    }
    return next
  },
  provide: (field) => EditorView.decorations.from(field),
})

// -- the lines that failed ----------------------------------------------------------------
export interface LineFailure {
  line: number
  text: string
  detail: string
  /** The query that did not find its object, or found several. */
  missing?: string
}
class FailureNote extends WidgetType {
  constructor(
    readonly failure: LineFailure,
    readonly onFix?: (query: string) => void,
  ) {
    super()
  }
  override eq(other: FailureNote): boolean {
    const [a, b] = [this.failure, other.failure]
    return a.text === b.text && a.detail === b.detail && a.missing === b.missing
  }
  override toDOM(): HTMLElement {
    const note = document.createElement('div')
    note.className = 'cm-failure'
    note.setAttribute('role', 'note')
    const add = (tag: string, text: string) => note.appendChild(document.createElement(tag)).append(text)
    add('strong', readable(this.failure.text))
    const { missing, detail } = this.failure
    if (missing && this.onFix) {
      const button = note.appendChild(document.createElement('button'))
      button.type = 'button'
      button.className = 'btn small'
      button.textContent = 'Fix this object…'
      button.onclick = () => this.onFix?.(missing)
    }
    if (detail) add('pre', detail.trimEnd()) // last: it can be long
    return note
  }
  override ignoreEvent(): boolean {
    return true // its text can be selected
  }
}
const setFailures = StateEffect.define<FailureNote[]>()
const failedLine = Decoration.line({ class: 'cm-failed' })
const failureField = StateField.define<DecorationSet>({
  create: () => Decoration.none,
  update(marks, transaction) {
    let next = marks.map(transaction.changes)
    for (const effect of transaction.effects) {
      if (!effect.is(setFailures)) continue
      const { state } = transaction
      const found = effect.value.flatMap((widget) => {
        const place = placeOf(state, widget.failure.line)
        if (place === null) return []
        const note = Decoration.widget({ widget, block: true, side: 1 })
        return [failedLine.range(place), note.range(state.doc.lineAt(place).to)]
      })
      next = Decoration.set(found, true)
    }
    return next
  },
  provide: (field) => EditorView.decorations.from(field),
})

// -- looks --------------------------------------------------------------------------------
const looks = EditorView.theme({
  '&': { height: '100%', backgroundColor: 'var(--input-bg)', color: 'var(--text)', fontSize: '13px' },
  '&.cm-focused': { outline: 'none' },
  '.cm-scroller': { fontFamily: 'var(--font-mono)', lineHeight: '1.55' },
  '.cm-content': { caretColor: 'var(--text)', padding: '6px 0' },
  '.cm-cursor': { borderLeftColor: 'var(--text)' },
  '.cm-gutters': { backgroundColor: 'var(--input-bg)', color: 'var(--text-muted)', border: 'none' },
  '.cm-activeLine, .cm-activeLineGutter': { backgroundColor: 'transparent' },
  '&.cm-focused .cm-activeLine': { backgroundColor: 'color-mix(in srgb, var(--surface-3) 45%, transparent)' },
  '&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, .cm-selectionBackground': {
    backgroundColor: 'var(--code-selection)',
  },
  '.cm-selectionMatch': { backgroundColor: 'var(--accent-soft)' },
  '.cm-matchingBracket, &.cm-focused .cm-matchingBracket': {
    backgroundColor: 'transparent',
    outline: '1px solid var(--accent-border)',
  },
  '.cm-line.cm-running, &.cm-focused .cm-line.cm-running': { backgroundColor: 'var(--code-line)' },
  '.cm-line.cm-failed, &.cm-focused .cm-line.cm-failed': {
    backgroundColor: 'var(--tone-bad-bg)',
    boxShadow: 'inset 2px 0 0 var(--tone-bad-fg)',
  },
  '.cm-failure': {
    padding: '4px 12px 6px 14px',
    borderBottom: '1px solid var(--tone-bad-border)',
    boxShadow: 'inset 2px 0 0 var(--tone-bad-fg)',
    backgroundColor: 'var(--tone-bad-bg)',
    color: 'var(--tone-bad-fg)',
    fontFamily: 'var(--font-ui)',
    fontSize: 'var(--text-s)',
    whiteSpace: 'pre-wrap',
    overflowWrap: 'anywhere',
  },
  '.cm-failure pre': { margin: '2px 0 0', color: 'var(--text)', fontSize: 'var(--text-xs)', whiteSpace: 'pre-wrap' },
  '.cm-failure .btn': { display: 'flex', margin: '6px 0' },
  // Not the colour of a failed line: nothing has failed yet.
  '.cm-finding': { textDecoration: 'underline wavy var(--tone-attention-fg) 1px', textUnderlineOffset: '3px', textDecorationSkipInk: 'none' },
  '.cm-note, .cm-value': { maxWidth: '34rem', padding: '6px 10px', fontSize: 'var(--text-s)', overflowWrap: 'anywhere' },
  '.cm-note': { fontFamily: 'var(--font-ui)' },
  '.cm-note .btn': { display: 'flex', marginTop: '6px' },
  '.cm-value': { maxHeight: '18rem', overflow: 'auto', fontFamily: 'var(--font-mono)', whiteSpace: 'pre-wrap' },
  '.cm-value small': { display: 'block', marginTop: '2px', color: 'var(--text-muted)', fontSize: 'var(--text-xs)' },
  '.cm-breakpoints': { width: '18px', cursor: 'pointer' },
  '.cm-breakpoints .cm-gutterElement': { display: 'grid', placeItems: 'center' },
  '.cm-breakpoint': {
    display: 'grid',
    placeItems: 'center',
    width: '11px',
    height: '11px',
    borderRadius: '50%',
    backgroundColor: 'var(--tone-bad-fg)',
  },
  '.cm-breakpoint.conditional::after': { content: '"?"', color: 'var(--surface)', fontSize: '9px', fontWeight: '700', lineHeight: '11px' },
  '.cm-breakpoint.wrong': { backgroundColor: 'transparent', boxShadow: 'inset 0 0 0 2px var(--tone-attention-fg)' },
  '.cm-breakpoint.wrong::after': { color: 'var(--tone-attention-fg)' },
  '.cm-panels': { backgroundColor: 'var(--surface-2)', color: 'var(--text)', borderColor: 'var(--border)' },
  '.cm-textfield': { backgroundColor: 'var(--input-bg)', border: '1px solid var(--input-border)' },
  '.cm-button': { backgroundImage: 'none', backgroundColor: 'var(--surface-3)', border: '1px solid var(--border-strong)' },
  '.cm-searchMatch': { backgroundColor: 'var(--code-line)' },
  '.cm-searchMatch-selected': { outline: '1px solid var(--accent)' },
  '.cm-tooltip': {
    backgroundColor: 'var(--surface-2)',
    color: 'var(--text)',
    border: '1px solid var(--border-strong)',
    borderRadius: 'var(--radius-s)',
    boxShadow: 'var(--shadow-2)',
  },
  '.cm-tooltip-autocomplete > ul > li[aria-selected]': { backgroundColor: 'var(--accent-soft)', color: 'var(--text)' },
  '.cm-completionDetail': { color: 'var(--text-muted)', fontStyle: 'normal' },
  '.cm-completionMatchedText': { color: 'var(--accent)', textDecoration: 'none' },
  '.cm-completionInfo': { maxWidth: '28rem', whiteSpace: 'pre-wrap' },
})
const colours = HighlightStyle.define([
  { tag: [tags.keyword, tags.operatorKeyword, tags.modifier], color: 'var(--code-keyword)' },
  { tag: [tags.string, tags.special(tags.string)], color: 'var(--code-string)' },
  { tag: [tags.number, tags.bool, tags.null], color: 'var(--code-number)' },
  { tag: tags.comment, color: 'var(--code-comment)', fontStyle: 'italic' },
  { tag: [tags.function(tags.variableName), tags.function(tags.propertyName)], color: 'var(--code-function)' },
])

// -- completion -----------------------------------------------------------------------------
/** What comes after `m.` and `names.`; nothing else, so that Python itself is not in the way. */
export function complete(hints: Hints, context: CompletionContext): CompletionResult | null {
  const word = context.matchBefore(/\b(m|names)\.\w*/)
  if (!word) return null
  const [object] = word.text.split('.')
  const options: Completion[] =
    object === 'm'
      ? hints.calls.map((call) => ({ label: call.name, detail: call.signature, info: call.doc || undefined, type: 'method' }))
      : hints.names.map((name) => ({ label: name, type: 'variable' }))
  return { from: word.from + object.length + 1, options, validFor: /^\w*$/ }
}

// -- where recorded lines go ------------------------------------------------------------------
const indentOf = (line: string) => /^\s*/.exec(line)![0]

/** Before the statement the cursor is at, when that is inside a function; else at the end of `main`, or of the file. */
export function placeForLines(state: EditorState): { at: number; indent: string; where: string } {
  const { doc } = state
  const tree = ensureSyntaxTree(state, doc.length, 1000) ?? syntaxTree(state)
  let line = doc.lineAt(state.selection.main.head)
  if (insideFunction(doc, line.number)) {
    // A statement may go over several lines, and the cursor be in the middle of it.
    let node = tree.resolveInner(line.from + indentOf(line.text).length, 1)
    while (node.parent && node.parent.name !== 'Body' && node.parent.name !== 'Script') node = node.parent
    if (node.parent && node.from < line.from) line = doc.lineAt(node.from)
    return { at: line.from, indent: indentOf(line.text) || '    ', where: 'where the cursor was' }
  }
  for (let node = tree.topNode.firstChild; node; node = node.nextSibling) {
    const name = node.getChild('VariableName')
    const body = node.getChild('Body')
    if (node.name !== 'FunctionDefinition' || !name || !body || doc.sliceString(name.from, name.to) !== 'main') continue
    const end = body.from + doc.sliceString(body.from, body.to).trimEnd().length
    const first = body.firstChild?.nextSibling // after the colon
    const last = doc.lineAt(end)
    const indent = first ? indentOf(doc.lineAt(first.from).text) : ''
    return { at: Math.min(last.to + 1, doc.length), indent: indent || '    ', where: 'at the end of main' }
  }
  return { at: doc.length, indent: '', where: 'at its end' }
}

function insideFunction(doc: Text, number: number): boolean {
  const { text } = doc.line(number)
  if (text.trim() !== '' && indentOf(text) === '') return false
  for (let n = number - 1; n >= 1; n--) {
    const above = doc.line(n).text
    if (above.trim() !== '' && indentOf(above) === '' && !/^[)\]}#]/.test(above)) return /^(async\s+)?def\b/.test(above)
  }
  return false
}

// -- the editor -------------------------------------------------------------------------------
export class Editor {
  readonly view: EditorView
  private name = ''
  /** The files that were open before, with their history and cursor. */
  private readonly states = new Map<string, EditorState>()
  private readonly extensions: Extension
  private readonly writable = new Compartment()
  private points: Shown[] = []

  constructor(
    parent: HTMLElement,
    private readonly options: EditorOptions,
  ) {
    this.extensions = this.setup()
    this.view = new EditorView({ parent, state: this.fresh('') })
  }

  private setup(): Extension {
    const { options } = this
    return [
      options.onBreakpoints
        ? [
            breakpointField,
            gutter({
              class: 'cm-breakpoints',
              markers: (view) => view.state.field(breakpointField),
              initialSpacer: () => DOT,
              domEventHandlers: {
                mousedown: (view, line, event) => {
                  if ((event as MouseEvent).button !== 0) return false
                  view.dispatch({ effects: toggled(view.state, view.state.doc.lineAt(line.from).number) })
                  return true
                },
                contextmenu: (view, line, event) => {
                  event.preventDefault()
                  this.askCondition(view.state.doc.lineAt(line.from).number)
                  return true
                },
              },
            }),
          ]
        : [],
      startField,
      runningField,
      failureField,
      findings,
      options.paused ? values((view) => this.pausedAt(view.state), options.paused.value) : [],
      lineNumbers(),
      highlightSpecialChars(),
      history(),
      drawSelection(),
      indentOnInput(),
      indentUnit.of('    '),
      bracketMatching(),
      closeBrackets(),
      highlightActiveLine(),
      highlightSelectionMatches(),
      search({ top: true }),
      python(),
      syntaxHighlighting(colours),
      looks,
      this.writable.of(EditorState.readOnly.of(options.readOnly ?? false)),
      EditorView.contentAttributes.of({ 'aria-label': options.label }),
      options.hints ? autocompletion({ override: [(context) => complete(options.hints!(), context)] }) : [],
      keymap.of([
        {
          key: 'Mod-s',
          preventDefault: true,
          run: () => {
            options.onSave?.()
            return true
          },
        },
        {
          key: 'F9',
          run: (view) => {
            if (!options.onBreakpoints) return false
            view.dispatch({ effects: toggled(view.state, view.state.doc.lineAt(view.state.selection.main.head).number) })
            return true
          },
          shift: (view) => {
            if (!options.onCondition) return false
            this.askCondition(view.state.doc.lineAt(view.state.selection.main.head).number)
            return true
          },
        },
        ...findingKeys,
        ...closeBracketsKeymap,
        ...defaultKeymap,
        ...searchKeymap,
        ...historyKeymap,
        ...completionKeymap,
        indentWithTab,
      ]),
      EditorView.updateListener.of((update) => {
        const fromOutside = update.transactions.some((transaction) => transaction.annotation(external))
        if (update.docChanged && !fromOutside) options.onChange?.(update.state.doc.toString())
        if (options.onBreakpoints && !fromOutside) {
          const points = breakpointsOf(update.state)
          if (keyOf(points) !== keyOf(this.points)) {
            this.points = points
            options.onBreakpoints(told(points))
          }
        }
      }),
    ]
  }

  private pausedAt(state: EditorState): number | null {
    const line = this.options.paused?.line() ?? null
    return line === null ? null : placeOf(state, line)
  }

  private fresh(text: string): EditorState {
    return EditorState.create({ doc: text, extensions: this.extensions })
  }

  /** Show a file. One that was shown before has its cursor and its undo history back. */
  show(name: string, text: string): void {
    if (name !== this.name) {
      if (this.name) this.states.set(this.name, this.view.state)
      this.name = name
      this.points = []
      this.view.setState(this.states.get(name) ?? this.fresh(text))
    }
    const now = this.view.state.doc.toString()
    if (now !== text) this.replace(now, text)
  }

  /** The text was changed elsewhere: only what differs is exchanged, so cursor and breakpoints stay with their lines. */
  private replace(now: string, text: string): void {
    const shorter = Math.min(now.length, text.length)
    let start = 0
    while (start < shorter && now[start] === text[start]) start++
    let same = 0
    while (same < shorter - start && now[now.length - 1 - same] === text[text.length - 1 - same]) same++
    const to = now.length - same
    const insert = text.slice(start, text.length - same)
    const lineOf = (at: number) => this.view.state.doc.lineAt(at).number
    const [first, last] = [lineOf(start), lineOf(to)]
    const more = text.split('\n').length - this.view.state.doc.lines
    const lineThen = (l: number) => (l <= first ? l : l >= last ? l + more : Math.min(l, Math.max(first, last + more)))
    const before = keyOf(this.points)
    const moved = this.points.map((point) => ({ ...point, line: lineThen(point.line) }))
    this.points = moved.filter((point, at) => moved.findIndex((other) => other.line === point.line) === at)
    this.view.dispatch({
      changes: { from: start, to, insert },
      effects: this.options.onBreakpoints ? setBreakpoints.of(this.points) : [],
      annotations: external.of(true),
    })
    if (keyOf(this.points) !== before) this.options.onBreakpoints?.(told(this.points))
  }

  /** The file that is shown, or was, has another name now; its history and cursor stay. */
  rename(old: string, name: string): void {
    const state = this.states.get(old)
    this.states.delete(old)
    if (this.name === old) this.name = name
    else if (state) this.states.set(name, state)
  }

  /** Another suite is open: its files may have the same names, but not the history of these. */
  forget(): void {
    this.states.clear()
    this.name = ''
    this.points = []
  }

  setBreakpoints(points: Shown[]): void {
    if (!this.options.onBreakpoints) return
    this.points = valid(points, this.view.state.doc)
    if (JSON.stringify(this.points) !== JSON.stringify(breakpointsOf(this.view.state)))
      this.view.dispatch({ effects: setBreakpoints.of(this.points), annotations: external.of(true) })
  }

  private askCondition(line: number): void {
    this.options.onCondition?.(line, this.points.find((point) => point.line === line)?.condition ?? '')
  }

  /** Stop at a line only when this is true; empty: always. Without a breakpoint there, there is one then. */
  setCondition(line: number, condition: string): void {
    const others = breakpointsOf(this.view.state).filter((point) => point.line !== line)
    this.view.dispatch({ effects: setBreakpoints.of([...others, { line, condition: condition.trim() }]) })
  }

  /** A script starts with the texts as they are now: from here on `setRunning` and `setFailures` speak of their lines. */
  scriptBegins(): void {
    const effects = begins.of(null)
    this.view.dispatch({ effects, annotations: external.of(true) })
    for (const [name, state] of this.states) this.states.set(name, state.update({ effects }).state)
  }

  /** What is selected, when that is within a line. */
  get selected(): string {
    const { state } = this.view
    const { from, to } = state.selection.main
    const text = state.sliceDoc(from, to)
    return text.includes('\n') ? '' : text
  }

  get text(): string {
    return this.view.state.doc.toString()
  }

  /** Where a line of the text that was started is now. */
  lineNow(line: number): number {
    const place = placeOf(this.view.state, line)
    return place === null ? line : this.view.state.doc.lineAt(place).number
  }

  /** Mark the line that runs, and have it in view. */
  setRunning(line: number | null): void {
    this.view.dispatch({ effects: setRunning.of(line), annotations: external.of(true) })
    if (line !== null) this.scrollTo(line)
  }

  /** Mark the lines that failed, with what they say under them. */
  setFailures(failures: LineFailure[]): void {
    if (failures.length === 0 && this.view.state.field(failureField).size === 0) return
    const notes = failures.map((failure) => new FailureNote(failure, this.options.onFix))
    this.view.dispatch({ effects: setFailures.of(notes), annotations: external.of(true) })
  }

  /** Mark what cannot work; the marks stay with their text until the next ones come. */
  setFindings(found: Finding[]): void {
    this.view.dispatch({ effects: setFindings.of(found), annotations: external.of(true) })
  }

  /** The cursor goes to the first mark, with what is wrong there. */
  goToFirstFinding(): void {
    goToFinding(this.view, 'first')
  }

  /** Have a line in view, and leave the cursor and the focus where they are. */
  reveal(line: number): void {
    const { doc } = this.view.state
    const at = doc.line(Math.max(1, Math.min(line, doc.lines))).from
    this.view.dispatch({ effects: EditorView.scrollIntoView(at, { y: 'center' }) })
  }

  private scrollTo(line: number): void {
    const place = placeOf(this.view.state, line)
    if (place !== null) this.view.dispatch({ effects: EditorView.scrollIntoView(place, { y: 'nearest', yMargin: 60 }) })
  }

  /** The cursor goes to a line, or to a word in it, which is then selected. */
  goTo(line: number, word?: Word): void {
    const { doc } = this.view.state
    const at = doc.line(Math.max(1, Math.min(line, doc.lines)))
    const place = (characters: number) => at.from + [...at.text].slice(0, characters).join('').length
    this.view.dispatch({
      selection: word
        ? { anchor: place(word.column), head: place(word.column + word.length) }
        : { anchor: at.from + (/^\s*/.exec(at.text)?.[0].length ?? 0) },
      effects: EditorView.scrollIntoView(at.from, { y: 'center' }),
    })
    this.view.focus()
  }

  /** Put recorded lines into the script, see `placeForLines`; the answer says where. */
  insertLines(text: string): string {
    const { doc } = this.view.state
    const { at, indent, where } = placeForLines(this.view.state)
    const lines = text
      .trimEnd()
      .split('\n')
      .map((l) => `${indent}${l}\n`)
      .join('')
    const start = at > 0 && doc.sliceString(at - 1, at) !== '\n' ? '\n' : '' // the last line may have no end
    this.view.dispatch({
      changes: { from: at, insert: start + lines },
      selection: { anchor: at + start.length + lines.length },
      scrollIntoView: true,
    })
    this.view.focus()
    return where
  }

  destroy(): void {
    this.view.destroy()
  }
}
