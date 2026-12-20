import { describe, expect, it } from 'vitest'
import { ownPart } from './traceback'

const SUITE = '/home/me/suite'
const text = `Traceback (most recent call last):
  File "/home/me/suite/test_a.py", line 7, in main
    m.click(names.button)
    ~~~~~~~^^^^^^^^^^^^^^
  File "/opt/specter/scripts/module.py", line 388, in _action
    self.perform(query, name)
  File "/home/me/suite/helper.py", line 3, in <lambda>
  File "/opt/specter/scripts/module.py", line 341, in perform
    raise ActionFailed(text)
specter.ActionFailed: click on button:
    it is disabled
`

describe('ownPart', () => {
  it('keeps the lines of the suite and the error', () => {
    const { own, left } = ownPart(text, SUITE)
    expect(left).toBe(2)
    expect(own).toBe(`Traceback (most recent call last):
  File "test_a.py", line 7, in main
    m.click(names.button)
    ~~~~~~~^^^^^^^^^^^^^^
  File "helper.py", line 3, in <lambda>
specter.ActionFailed: click on button:
    it is disabled`)
  })

  it('leaves out what happened before in the library alone', () => {
    const chained = `Traceback (most recent call last):
  File "/opt/grpc/channel.py", line 1, in call
    raise it
grpc.RpcError: UNAVAILABLE

During handling of the above exception, another exception occurred:

${text}`
    const { own, left } = ownPart(chained, SUITE)
    expect(left).toBe(3)
    expect(own.startsWith('Traceback')).toBe(true)
    expect(own).not.toContain('grpc')
  })

  it('knows the recording, and the paths of Windows', () => {
    const recorded = 'Traceback (most recent call last):\n  File "<recording>", line 8, in main\nE: x'
    expect(ownPart(recorded, '')).toEqual({ own: recorded, left: 0 })
    const windows = 'Traceback (most recent call last):\n  File "c:\\\\suite\\\\test_a.py", line 8, in main\nE: x'.replaceAll('\\\\', '\\')
    expect(ownPart(windows, 'C:/Suite').own).toContain('File "test_a.py"')
  })

  it('shows everything when nothing is of the suite, and leaves other texts alone', () => {
    const foreign = 'Traceback (most recent call last):\n  File "/opt/x.py", line 8, in main\nE: x'
    expect(ownPart(foreign, SUITE)).toEqual({ own: foreign, left: 0 })
    expect(ownPart('expected: 1\nactual:   2', SUITE)).toEqual({ own: 'expected: 1\nactual:   2', left: 0 })
  })
})
