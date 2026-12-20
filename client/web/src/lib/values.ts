// The value of a name in the editor, while the script is paused: when the pointer rests on it.
import { syntaxTree } from '@codemirror/language'
import type { EditorState, Extension } from '@codemirror/state'
import { type EditorView, hoverTooltip } from '@codemirror/view'
import type { Evaluated } from './types'

type SyntaxNode = ReturnType<ReturnType<typeof syntaxTree>['resolveInner']>

/** What nobody wants to know the value of. */
const DULL = new Set(['method', 'function', 'builtin_function_or_method', 'module', 'type'])

/** The name at a place, with what is before its dots (`person.name`), but nothing that would have to be called. */
export function nameAt(state: EditorState, pos: number, side: -1 | 1 = 1): { from: number; to: number; text: string } | null {
  let node: SyntaxNode = syntaxTree(state).resolveInner(pos, side)
  if (node.name === 'PropertyName' && node.parent?.name === 'MemberExpression') {
    let left = node.parent.firstChild
    while (left?.name === 'MemberExpression') left = left.firstChild
    if (left?.name !== 'VariableName') return null
    node = node.parent
  } else if (node.name !== 'VariableName' || (node.parent?.name === 'ArgList' && node.nextSibling?.name === 'AssignOp')) {
    return null // in f(name=1) it is no variable
  }
  return { from: node.from, to: node.to, text: state.sliceDoc(node.from, node.to) }
}

/** Where the function around a place begins; -1 outside of all. A name means something else in another function. */
export function functionAt(state: EditorState, pos: number): number {
  let node: SyntaxNode | null = syntaxTree(state).resolveInner(pos, 1)
  while (node && node.name !== 'FunctionDefinition') node = node.parent
  return node ? node.from : -1
}

/** `place` is where the script is paused in this text, or null; `valueOf` asks for a value there. */
export function values(
  place: (view: EditorView) => number | null,
  valueOf: (expression: string) => Promise<Evaluated | null>,
): Extension {
  return hoverTooltip(async (view, pos, side) => {
    const here = place(view)
    const name = here === null ? null : nameAt(view.state, pos, side)
    if (here === null || !name || functionAt(view.state, name.from) !== functionAt(view.state, here)) return null
    const value = await valueOf(name.text)
    if (!value?.ok || DULL.has(value.type)) return null
    const create = () => {
      const dom = document.createElement('div')
      dom.className = 'cm-value'
      dom.append(value.plain ?? value.text)
      dom.appendChild(document.createElement('small')).append(value.type)
      return { dom }
    }
    return { pos: name.from, end: name.to, above: true, create }
  })
}
