import { beforeEach, expect, it, vi } from 'vitest'
import * as api from './api'
import { applyTheme, storedTheme, theme } from './theme'

beforeEach(() => {
  vi.spyOn(api, 'keep').mockResolvedValue(undefined)
})

it('follows the system until one chooses', () => {
  expect(storedTheme()).toBe('auto')
  theme.set('dark')
  expect(storedTheme()).toBe('dark')
  expect(document.documentElement.dataset.theme).toBe('dark')
})

it('is shown as it is chosen', () => {
  applyTheme('light')
  expect(document.documentElement.dataset.theme).toBe('light')
})
