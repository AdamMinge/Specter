import { ensureSyntaxTree } from '@codemirror/language'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Editor } from './editor'
import { goToFinding, marksOf } from './findings'
import type { Finding } from './types'
import { functionAt, nameAt } from './values'

const finding = (line: number, column: number, end: number, message = 'wrong', proposal = ''): Finding => ({
  line, column, end_line: line, end_column: end, message, proposal,
})

describe('findings', () => {
  let editor: Editor
  afterEach(() => editor.destroy())
  const TEXT = "m.log('😀', m.clik)\nm.logg(1)\n"
  function make(onChange = vi.fn()) {
    editor = new Editor(document.body, { label: 'Editor', onChange })
    editor.show('a.py', TEXT)
    editor.setFindings([finding(1, 13, 17, 'm has no clik.', 'click'), finding(2, 2, 6, 'm has no logg.')])
    return onChange
  }
  const marked = () => marksOf(editor.view.state).map(({ from, to }) => editor.view.state.sliceDoc(from, to))
  const press = (key: string, more: KeyboardEventInit = {}) =>
    editor.view.contentDOM.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...more }))
  const head = () => editor.view.state.selection.main.head

  it('marks what is wrong, and the marks stay with their text', () => {
    const onChange = make()
    expect(marked()).toEqual(['clik', 'logg'])
    expect([...document.querySelectorAll('.cm-finding')].map((e) => e.textContent)).toEqual(['clik', 'logg'])
    editor.view.dispatch({ changes: { from: 0, insert: '# more\n' } })
    expect(marked()).toEqual(['clik', 'logg'])
    editor.setFindings([])
    expect(marked()).toEqual([])
    expect(onChange).toHaveBeenCalledOnce() // only what was typed
  })

  it('leads from one to the next with F4, and says what is wrong there', () => {
    make()
    press('F4')
    expect(head()).toBe(TEXT.indexOf('clik'))
    expect(document.querySelector('.cm-note')).toHaveTextContent('m has no clik.')
    press('F4')
    expect(head()).toBe(TEXT.indexOf('logg'))
    expect([...document.querySelectorAll('.cm-note')].map((n) => n.textContent)).toEqual(['m has no logg.'])
    press('F4')
    expect(head()).toBe(TEXT.indexOf('clik'))
    press('F4', { shiftKey: true })
    expect(head()).toBe(TEXT.indexOf('logg'))
    press('Escape')
    expect(document.querySelector('.cm-note')).toBeNull()
    editor.setFindings([])
    expect(goToFinding(editor.view)).toBe(false)
  })

  it('does not go on saying what is no longer so', () => {
    make()
    press('F4')
    editor.setFindings([finding(1, 13, 17, 'm has no clik.', 'click'), finding(2, 2, 6, 'm has no logg.')]) // the same, looked at again
    expect(document.querySelector('.cm-note')).toHaveTextContent('m has no clik.')
    editor.setFindings([finding(1, 13, 17, 'This is not Python.')])
    expect(document.querySelector('.cm-note')).toBeNull()
  })

  it('writes what was probably meant', () => {
    const onChange = make()
    editor.goToFirstFinding()
    press('.', { ctrlKey: true })
    expect(onChange).toHaveBeenLastCalledWith(TEXT.replace('clik', 'click'))
    editor.setFindings([finding(2, 2, 6, 'm has no logg.', 'log')])
    editor.goToFirstFinding()
    document.querySelector<HTMLButtonElement>('.cm-note button')!.click()
    expect(onChange).toHaveBeenLastCalledWith("m.log('😀', m.click)\nm.log(1)\n")
  })

  it('does not fail on places that are not there', () => {
    make()
    editor.setFindings([finding(99, 4, 9), finding(1, 400, 500)])
    expect(marked()).toEqual([])
  })
})

describe('names and their values', () => {
  const TEXT = 'import names\ndef main(m):\n    person = make(name=1)\n    m.log(person.address.city, names.a)\n    f().x\ndef other(m):\n    person\n'
  const state = () => {
    const editor = new Editor(document.createElement('div'), { label: 'Editor' })
    editor.show('a.py', TEXT)
    const { state } = editor.view
    ensureSyntaxTree(state, TEXT.length, 1000)
    return state
  }
  const at = (text: string) => nameAt(state(), TEXT.indexOf(text) + 1)?.text ?? null

  it('are variables, with what is before the dot', () => {
    expect(at('person = ')).toBe('person')
    expect(at('address')).toBe('person.address')
    expect(at('city')).toBe('person.address.city')
    expect(at('names.a)')).toBe('names')
    expect(at('name=1')).toBeNull()
    expect(at('def main')).toBeNull()
    expect(at('x\ndef')).toBeNull() // of something that would have to be called
  })

  it('belong to a function', () => {
    const s = state()
    const of = (text: string, from = 0) => functionAt(s, TEXT.indexOf(text, from))
    expect(of('person = ')).toBe(of('m.log'))
    expect(of('person', TEXT.indexOf('def other'))).not.toBe(of('m.log'))
    expect(of('import')).toBe(-1)
  })
})
