import { CompletionContext } from '@codemirror/autocomplete'
import { redo, undo } from '@codemirror/commands'
import { EditorState } from '@codemirror/state'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { complete, Editor } from './editor'

const points = (...lines: number[]) => lines.map((line) => ({ line, condition: '' }))

const hints = { calls: [{ name: 'click', signature: '(query)', doc: 'Click it.' }], names: ['addButton', 'nameEdit'] }
const at = (text: string) => complete(hints, new CompletionContext(EditorState.create({ doc: text }), text.length, true))

describe('completion', () => {
  it('knows the names of the suite and what a script can do', () => {
    expect(at('m.click(names.na')?.options.map((o) => o.label)).toEqual(['addButton', 'nameEdit'])
    expect(at('m.click(names.na')?.from).toBe('m.click(names.'.length)
    expect(at('    m.')?.options[0]).toMatchObject({ label: 'click', detail: '(query)' })
  })
  it('stays away from everything else', () => {
    expect(at('form.')).toBeNull()
    expect(at('x = nam')).toBeNull()
  })
})

describe('Editor', () => {
  let editor: Editor
  afterEach(() => editor.destroy())

  function make() {
    const onChange = vi.fn()
    const onBreakpoints = vi.fn()
    editor = new Editor(document.body, { label: 'Editor', onChange, onBreakpoints })
    return { onChange, onBreakpoints }
  }
  const type = (from: number, insert: string) => editor.view.dispatch({ changes: { from, insert } })
  const text = () => editor.view.state.doc.toString()

  it('tells what is typed, but not what it is given', () => {
    const { onChange } = make()
    editor.show('a.py', 'one\n')
    expect(onChange).not.toHaveBeenCalled()
    type(0, 'x')
    expect(onChange).toHaveBeenLastCalledWith('xone\n')
  })

  it('moves breakpoints with their lines and tells where they are', () => {
    const { onBreakpoints } = make()
    editor.show('a.py', 'one\ntwo\nthree')
    editor.setBreakpoints(points(2, 99, 2))
    expect(onBreakpoints).not.toHaveBeenCalled()
    type(0, 'zero\n')
    expect(onBreakpoints).toHaveBeenLastCalledWith(points(3))
  })

  it('takes the condition of a breakpoint along, and shows what is wrong in it', () => {
    const { onBreakpoints } = make()
    editor.show('a.py', 'one\ntwo\nthree')
    editor.setBreakpoints([{ line: 2, condition: 'i ==', error: 'It is not an expression.' }])
    const dot = () => [...editor.view.dom.querySelectorAll<HTMLElement>('.cm-breakpoint')].at(-1) // the first one keeps the room
    expect(dot()?.className).toBe('cm-breakpoint conditional wrong')
    expect(dot()?.title).toBe('It is not an expression.')
    editor.setCondition(2, ' i == 3 ')
    expect(onBreakpoints).toHaveBeenLastCalledWith([{ line: 2, condition: 'i == 3' }])
    expect(dot()?.title).toBe('Stops when i == 3')
    type(0, 'zero\n')
    expect(onBreakpoints).toHaveBeenLastCalledWith([{ line: 3, condition: 'i == 3' }])
    editor.show('a.py', 'new\nzero\none\ntwo\nthree')
    expect(onBreakpoints).toHaveBeenLastCalledWith([{ line: 4, condition: 'i == 3' }])
  })

  it('keeps each file apart', () => {
    const { onChange, onBreakpoints } = make()
    editor.show('a.py', 'a')
    editor.setBreakpoints(points(1))
    editor.show('b.py', 'b')
    editor.setBreakpoints([])
    expect(text()).toBe('b')
    editor.show('a.py', 'a changed on the disk')
    expect(text()).toBe('a changed on the disk')
    expect(onChange).not.toHaveBeenCalled()
    expect(onBreakpoints).not.toHaveBeenCalled()
  })

  it('puts recorded lines before the line of the cursor, with its indentation', () => {
    make()
    editor.show('a.py', 'def main(m):\n    first()\n    last()\n')
    editor.view.dispatch({ selection: { anchor: 'def main(m):\n    first()\n    la'.length } })
    editor.insertLines('m.click(a)\nm.click(b)\n')
    expect(text()).toBe('def main(m):\n    first()\n    m.click(a)\n    m.click(b)\n    last()\n')
  })

  it('goes to a word and selects it', () => {
    make()
    editor.show('a.py', "one\n  x = '😀 here'\n")
    editor.goTo(2, { column: 9, length: 4 })
    const { from, to } = editor.view.state.selection.main
    expect(editor.view.state.sliceDoc(from, to)).toBe('here')
    editor.goTo(2, { column: 90, length: 4 }) // the line is another one by now
    expect(editor.view.state.selection.main.head).toBe("one\n  x = '😀 here'".length)
  })

  it('does not fail on lines that are not there', () => {
    make()
    editor.show('a.py', 'one')
    editor.setRunning(50)
    editor.goTo(50)
    expect(text()).toBe('one')
  })

  it('keeps breakpoints and cursor when the text is changed elsewhere, and tells where they are now', () => {
    const { onChange, onBreakpoints } = make()
    editor.show('a.py', 'one\ntwo\nthree\nfour')
    editor.setBreakpoints(points(1, 3))
    editor.view.dispatch({ selection: { anchor: 'one\ntwo\nth'.length } })
    editor.show('a.py', 'one\ntwo changed\nthree\nfour')
    expect(onBreakpoints).not.toHaveBeenCalled()
    editor.view.dispatch({ effects: [] })
    expect(onBreakpoints).not.toHaveBeenCalled()
    expect(editor.view.state.selection.main.head).toBe('one\ntwo changed\nth'.length)
    editor.show('a.py', 'one\nnew\nnewer\ntwo changed\nthree\nfour')
    expect(onBreakpoints).toHaveBeenLastCalledWith(points(1, 5))
    editor.show('a.py', 'one')
    expect(onBreakpoints).toHaveBeenLastCalledWith(points(1))
    expect(text()).toBe('one')
    expect(onChange).not.toHaveBeenCalled()
  })

  it('has no history of a file of another suite', () => {
    make()
    editor.show('names.py', 'old suite')
    editor.show('a.py', 'x')
    editor.forget()
    editor.show('names.py', 'new suite')
    undo(editor.view)
    expect(text()).toBe('new suite')
  })

  const SCRIPT = `import names


def helper(m):
    m.log("x")


def main(m):
    m.click(
        names.a,
    )
    if True:
        m.click(names.b)


if __name__ == "__main__":
    run(main)
`
  function insertedAt(anchor: number, script = SCRIPT): [string, string] {
    make()
    editor.show('a.py', script)
    editor.view.dispatch({ selection: { anchor } })
    const where = editor.insertLines('NEW\n')
    return [text(), where]
  }

  it('puts recorded lines at the end of main when the cursor is in no function', () => {
    const expected = SCRIPT.replace('names.b)\n', 'names.b)\n    NEW\n')
    for (const place of [0, SCRIPT.indexOf('def main'), SCRIPT.indexOf('run(main)')]) {
      expect(insertedAt(place)).toEqual([expected, 'at the end of main'])
      editor.destroy()
    }
    expect(insertedAt(0, 'def main(m):\n  pass')).toEqual(['def main(m):\n  pass\n  NEW\n', 'at the end of main'])
    editor.destroy()
    expect(insertedAt(0, 'x = 1\n')).toEqual(['x = 1\nNEW\n', 'at its end'])
  })

  it('does not put them into the middle of a statement', () => {
    expect(insertedAt(SCRIPT.indexOf('names.a'))[0]).toBe(SCRIPT.replace('    m.click(\n', '    NEW\n    m.click(\n'))
    editor.destroy()
    expect(insertedAt(SCRIPT.indexOf('names.b'))[0]).toBe(SCRIPT.replace('        m.click(names.b)', '        NEW\n        m.click(names.b)'))
    editor.destroy()
    expect(insertedAt(SCRIPT.indexOf('m.log'))[0]).toBe(SCRIPT.replace('    m.log', '    NEW\n    m.log'))
  })

  const marked = (kind: string) => [...document.querySelectorAll(`.cm-line.${kind}`)].map((line) => line.textContent)

  it('keeps the mark at the line that runs, whatever is typed above it', () => {
    make()
    editor.show('a.py', 'one\ntwo\nthree\nfour')
    editor.scriptBegins()
    editor.setRunning(3)
    expect(marked('cm-running')).toEqual(['three'])
    type(0, 'zero\n')
    expect(marked('cm-running')).toEqual(['three'])
    editor.setRunning(3) // said again by the server, which knows the text that runs
    expect(marked('cm-running')).toEqual(['three'])
    editor.setRunning(4)
    expect(marked('cm-running')).toEqual(['four'])
    editor.show('b.py', 'other')
    editor.show('a.py', 'zero\none\ntwo\nthree\nfour')
    editor.setRunning(1)
    expect(marked('cm-running')).toEqual(['one'])
    editor.scriptBegins() // the text of now runs
    editor.setRunning(1)
    expect(marked('cm-running')).toEqual(['zero'])
  })

  it('marks the lines that failed, with the whole message under them', () => {
    make()
    editor.show('a.py', 'one\ntwo\nthree')
    editor.scriptBegins()
    type(0, 'zero\n')
    editor.setFailures([
      { line: 2, text: 'it is not so', detail: 'expected: 1\nactual:   2' },
      { line: 2, text: 'nor so', detail: '' },
      { line: 99, text: 'nowhere', detail: '' },
    ])
    expect(marked('cm-failed')).toEqual(['two'])
    const notes = [...document.querySelectorAll('.cm-failure')].map((note) => note.textContent)
    expect(notes).toHaveLength(2)
    expect(notes[0]).toContain('it is not so')
    expect(notes[0]).toContain('actual:   2')
    editor.setFailures([])
    expect(marked('cm-failed')).toEqual([])
  })

  it('offers to mend an object that was not found', () => {
    const onFix = vi.fn()
    editor = new Editor(document.body, { label: 'Editor', onFix })
    editor.show('a.py', 'one\ntwo')
    editor.setFailures([{ line: 1, text: 'wrong', detail: '', missing: '' }, { line: 2, text: 'not found', detail: '', missing: '{"type":"^A$"}' }])
    const buttons = document.querySelectorAll<HTMLButtonElement>('.cm-failure button')
    expect([...buttons].map((b) => b.textContent)).toEqual(['Fix this object…'])
    buttons[0].click()
    expect(onFix).toHaveBeenCalledExactlyOnceWith('{"type":"^A$"}')
  })

  it('keeps history and cursor of a file that gets another name', () => {
    const { onChange } = make()
    editor.show('a.py', 'one')
    type(3, ' more')
    editor.rename('a.py', 'b.py')
    editor.show('b.py', 'one more')
    undo(editor.view)
    expect(onChange).toHaveBeenLastCalledWith('one')
    editor.show('c.py', 'x')
    editor.rename('b.py', 'd.py')
    editor.show('d.py', 'one')
    redo(editor.view)
    expect(onChange).toHaveBeenLastCalledWith('one more')
  })
})
