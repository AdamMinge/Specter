// Marks in the editor for what cannot work (see `specter/suite/check.py`): under the text, with what is wrong when the
// pointer rests there, and from one to the next with a key.
import { type EditorState, type Extension, RangeSet, StateEffect, StateField, type Text, type Transaction } from '@codemirror/state'
import { activateHover, closeHoverTooltip, Decoration, type DecorationSet, EditorView, hoverTooltip, type KeyBinding } from '@codemirror/view'
import type { Finding } from './types'

interface Mark {
  from: number
  to: number
  finding: Finding
}

export const setFindings = StateEffect.define<Finding[]>()
const of = (decoration: Decoration) => (decoration.spec as { finding: Finding }).finding

/** Python counts characters, the editor the halves of those that need two. */
function placeIn(doc: Text, line: number, column: number): number {
  const { from, text } = doc.line(Math.max(1, Math.min(line, doc.lines)))
  let at = 0
  for (const character of text) {
    if (column-- <= 0) break
    at += character.length
  }
  return from + at
}

const field = StateField.define<DecorationSet>({
  create: () => Decoration.none,
  update(marks, transaction) {
    let next = marks.map(transaction.changes) // they stay with the text until it is looked at again
    for (const effect of transaction.effects) {
      if (!effect.is(setFindings)) continue
      const { doc } = transaction.state
      const found = effect.value.flatMap((finding) => {
        const from = placeIn(doc, finding.line, finding.column)
        const to = placeIn(doc, finding.end_line, finding.end_column)
        return from < to ? [Decoration.mark({ class: 'cm-finding', finding }).range(from, to)] : []
      })
      next = RangeSet.of(found, true)
    }
    return next
  },
  provide: (f) => EditorView.decorations.from(f),
})

export function marksOf(state: EditorState): Mark[] {
  const marks: Mark[] = []
  for (const cursor = state.field(field).iter(); cursor.value; cursor.next())
    marks.push({ from: cursor.from, to: cursor.to, finding: of(cursor.value) })
  return marks
}
/** Those at a place; of several the one that begins last, as it says the most about it. */
const markAt = (state: EditorState, pos: number) => marksOf(state).filter((m) => m.from <= pos && pos <= m.to).at(-1)

function correct(view: EditorView, { from, to, finding }: Mark): void {
  view.dispatch({
    changes: { from, to, insert: finding.proposal },
    selection: { anchor: from + finding.proposal.length },
    userEvent: 'input.correct',
  })
  view.focus()
}

function noteOf(view: EditorView, mark: Mark): HTMLElement {
  const note = document.createElement('div')
  note.className = 'cm-note'
  note.append(mark.finding.message)
  if (mark.finding.proposal && !view.state.readOnly) {
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'btn small'
    button.textContent = `Write ${mark.finding.proposal}`
    button.title = 'Ctrl+.'
    button.onclick = () => {
      const now = marksOf(view.state).find((other) => other.finding === mark.finding) // the text may have moved
      if (now) correct(view, now)
    }
    note.append(button)
  }
  return note
}

/** A note goes when the text changes or the cursor is moved, or when something else is found now. */
function outdated({ docChanged, selection, effects, startState }: Transaction): boolean {
  const before = JSON.stringify(marksOf(startState).map((mark) => mark.finding))
  return docChanged || !!selection || effects.some((effect) => effect.is(setFindings) && JSON.stringify(effect.value) !== before)
}

const hover = hoverTooltip(
  (view, pos) => {
    const mark = markAt(view.state, pos)
    return mark ? { pos: mark.from, end: mark.to, above: true, create: () => ({ dom: noteOf(view, mark) }) } : null
  },
  { hideOn: outdated },
)

/** Go to the next mark after the cursor, or the one before it, and around; with what is wrong there. */
export function goToFinding(view: EditorView, way: 'first' | 'next' | 'previous' = 'next'): boolean {
  const marks = marksOf(view.state)
  if (marks.length === 0) return false
  const { head } = view.state.selection.main
  const mark =
    way === 'first'
      ? marks[0]
      : way === 'next'
        ? (marks.find((m) => m.from > head) ?? marks[0])
        : (marks.findLast((m) => m.from < head) ?? marks[marks.length - 1])
  view.dispatch({
    selection: { anchor: mark.from },
    effects: [EditorView.scrollIntoView(mark.from, { y: 'center' }), EditorView.announce.of(mark.finding.message)],
  })
  view.focus()
  activateHover(view, mark.from, 1, { tooltip: hover, until: outdated })
  return true
}

export const findingKeys: KeyBinding[] = [
  { key: 'F4', run: (view) => goToFinding(view), shift: (view) => goToFinding(view, 'previous'), preventDefault: true },
  {
    key: 'Mod-.',
    run: (view) => {
      const mark = markAt(view.state, view.state.selection.main.head)
      if (!mark?.finding.proposal || view.state.readOnly) return false
      correct(view, mark)
      return true
    },
  },
  {
    key: 'Escape',
    run: (view) => {
      if (view.state.field(hover.active, false)?.length) {
        view.dispatch({ effects: closeHoverTooltip(hover) })
        return true
      }
      return false
    },
  },
]

export const findings: Extension = [field, hover]
