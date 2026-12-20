import { expect, type Page, test } from '@playwright/test'
import { connect, open, panel, tab } from './helpers.ts'

/** What `specter mcp` sends for the assistant; that it finds the window and is let in is tested with Python. */
async function use(page: Page, tool: string, args: Record<string, unknown> = {}): Promise<string> {
  const answer = await page.request.post('/api/assistant/call', { data: { session: 's1', name: 'Claude Code', tool, arguments: args } })
  const body = (await answer.json()) as { message?: string; isError?: boolean; content?: { text?: string }[] }
  return body.message ?? `${body.isError ? 'Error: ' : ''}${body.content?.map((part) => part.text ?? '[picture]').join('\n')}`
}

test('an assistant works in the window while one looks on', async ({ page }) => {
  await open(page)
  await connect(page)
  expect(await use(page, 'application_state')).toContain('does not let assistants in')

  const banner = page.getByRole('banner')
  await banner.getByRole('button', { name: 'AI assistants', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'AI assistants' })
  await expect(dialog.getByText(/^claude mcp add specter -- .*mcp$/)).toBeVisible()
  await dialog.getByRole('checkbox', { name: /Let assistants work in this window/ }).check()

  expect(await use(page, 'set_value', { object: 'nameEdit', value: 'Ada' })).not.toContain('Error')
  await expect(dialog.getByRole('status')).toHaveText(/Here now: Claude Code/)
  await dialog.getByRole('button', { name: 'Close' }).click()
  expect(await use(page, 'click', { object: 'addButton' })).not.toContain('Error')
  await expect(banner.getByRole('button', { name: 'AI assistants here: Claude Code' })).toContainText(/addButton/)
  await tab(page, 'Console').click()
  await expect(panel(page, 'Console').getByText('Claude Code works here now')).toBeVisible()
  await expect(panel(page, 'Console').getByRole('log')).toContainText(/nameEdit[\s\S]*addButton/)
  if (process.env.SPECTER_SCREENS) await page.screenshot({ path: `${process.env.SPECTER_SCREENS}/assistant.png` })

  await banner.getByRole('button', { name: 'AI assistants', exact: true }).click()
  if (process.env.SPECTER_SCREENS) await page.screenshot({ path: `${process.env.SPECTER_SCREENS}/assistant-dialog.png` })
  await dialog.getByRole('checkbox', { name: /Let assistants work in this window/ }).uncheck()
  await expect(dialog.getByRole('status')).toHaveCount(0)
  expect(await use(page, 'application_state')).toContain('does not let assistants in')
})
