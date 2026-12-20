import { render, screen, waitFor } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import { createRawSnippet } from 'svelte'
import { expect, it, vi } from 'vitest'
import { live } from '../../lib/live.svelte'
import Guard from './Guard.svelte'

it('says that a part of the window cannot be shown, and tries again when asked or when the suite has changed', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  let broken = true
  const children = createRawSnippet(() => ({
    render: () => {
      if (broken) throw new Error('two of the same')
      return '<p>All is well</p>'
    },
  }))
  render(Guard, { name: 'Tests', children })
  expect(screen.getByRole('alert')).toHaveTextContent('“Tests” cannot be shown')
  expect(screen.getByRole('alert')).toHaveTextContent('two of the same')
  await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
  expect(screen.getByRole('alert')).toBeVisible()
  broken = false
  live.apply({ type: 'suite', suite: null })
  live.apply({ type: 'suite', suite: { path: '/s', name: 's', tests: [], infos: {}, files: [], app: { path: '', args: '', subprocess: '', folder: '', environment: {}, start_timeout: 30, close_timeout: 5, restart: true }, app_path: '', app_folder: '', problem: '', settings: { timeout: 0, retries: 0, keep_runs: 0 } } })
  await waitFor(() => expect(screen.getByText('All is well')).toBeVisible())
  expect(screen.queryByRole('alert')).toBeNull()
})
