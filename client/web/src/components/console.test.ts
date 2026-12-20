import { fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, it, vi } from 'vitest'
import * as clipboard from '../lib/clipboard'
import { live } from '../lib/live.svelte'
import type { ConsoleLine } from '../lib/types'
import { ui } from '../lib/ui.svelte'
import ConsolePanel from './ConsolePanel.svelte'

let id = 0
const line = (stream: string, text: string, more: Partial<ConsoleLine> = {}): ConsoleLine => ({ id: ++id, stream, text, detail: '', file: '', line: 0, t: 0, image: null, case: '', test: '', ...more })
const say = (lines: ConsoleLine[], dropped = 0) => live.apply({ type: 'console', reset: true, lines, dropped })
const shown = () => [...document.querySelectorAll('.entry .text:not(.inline)')].map((text) => text.textContent)

beforeEach(() => {
  vi.restoreAllMocks()
  ui.toasts = []
  say([
    line('info', 'test_a runs against shop', { test: 'test_a' }),
    line('step', 'click addButton', { test: 'test_a' }),
    line('fail', 'No label', { detail: 'expected: Added', test: 'test_a' }),
    line('stdout', 'hello', { test: 'test_b' }),
    line('assistant', 'Claude works here now'),
  ])
})

it('shows the lines of one test, and those with a text', async () => {
  render(ConsolePanel)
  expect(shown()).toHaveLength(5)
  await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Lines of' }), 'test_a')
  expect(shown()).toEqual(['test_a runs against shop', 'click addButton', 'No label'])
  await userEvent.type(screen.getByRole('searchbox', { name: 'Filter the lines' }), 'added')
  await waitFor(() => expect(shown()).toEqual(['No label']))
  await userEvent.keyboard('{Escape}')
  await waitFor(() => expect(shown()).toHaveLength(3))
  say([line('stdout', 'hello', { test: 'test_b' })]) // what was chosen is gone
  await waitFor(() => expect(shown()).toEqual(['hello']))
})

it('copies what is shown', async () => {
  const copy = vi.spyOn(clipboard, 'copyText').mockReturnValue(true)
  render(ConsolePanel)
  await userEvent.click(screen.getByRole('checkbox', { name: 'Problems only' }))
  await userEvent.click(screen.getByRole('button', { name: 'Copy' }))
  expect(copy).toHaveBeenCalledExactlyOnceWith(expect.stringMatching(/^\S.* {2}No label\nexpected: Added$/))
  expect(ui.toasts[0].text).toBe('1 line copied.')
})

it('says what is not kept: lines, and pictures', async () => {
  say([line('screenshot', 'the form', { image: 7 })], 15000)
  render(ConsolePanel)
  expect(screen.getByText('15,000 earlier lines are not kept.')).toBeVisible()
  await fireEvent.error(screen.getByRole('img', { name: 'Picture: the form' }))
  expect(screen.getByText('This picture is not kept any more.')).toBeVisible()
  expect(screen.queryByRole('img', { name: 'Picture: the form' })).toBeNull()
})

it('leads back to the end', async () => {
  render(ConsolePanel)
  const box = screen.getByRole('log', { name: 'Output' })
  Object.defineProperty(box, 'clientHeight', { get: () => 100 })
  Object.defineProperty(box, 'scrollHeight', { get: () => 1000 })
  const scroll = async (to: number) => ((box.scrollTop = to), await fireEvent.scroll(box))
  await scroll(900)
  expect(screen.queryByRole('button', { name: 'To the end' })).toBeNull()
  await fireEvent.wheel(box, { deltaY: -50 })
  await scroll(500)
  await userEvent.click(screen.getByRole('button', { name: 'To the end' }))
  expect(box.scrollTop).toBe(1000)
  expect(screen.queryByRole('button', { name: 'To the end' })).toBeNull()
})
