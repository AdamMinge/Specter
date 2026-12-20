// How objects are found: the query editor, with what a query finds now, and where.
import { join } from 'node:path'
import { expect, type Page, test } from '@playwright/test'
import { cleanUp, connect, open, panel, suite, tab } from './helpers.ts'

test.describe.configure({ mode: 'serial' })
test.beforeEach(async ({ page }) => {
  await open(page)
  await connect(page)
})
test.afterAll(cleanUp)

const OLD = `'{"properties":{"objectName":"nameEdit"},"type":"^QLineEdit$"}'`
const map = (page: Page) => panel(page, 'Object map')
/** Pictures to look at, when somebody wants them. */
async function picture(page: Page, name: string): Promise<void> {
  const folder = process.env.SPECTER_PICTURES
  if (!folder) return
  await page.screenshot({ path: join(folder, `${name}.png`) })
  const before = page.viewportSize()!
  const theme = await page.evaluate(() => document.documentElement.dataset.theme ?? '')
  await page.setViewportSize({ width: 1024, height: 640 })
  await page.evaluate(() => (document.documentElement.dataset.theme = 'light'))
  await page.screenshot({ path: join(folder, `${name}-small-light.png`) })
  await page.evaluate((was) => (document.documentElement.dataset.theme = was), theme)
  await page.setViewportSize(before)
}

test('a query is made in parts, with what it finds in the picture', async ({ page }) => {
  await suite(page, `nameEdit = ${OLD}\nbutton = '{"properties":{"text":"Plus"},"type":"^QPushButton$"}'\n`)
  await tab(page, 'Object map').click()
  await map(page).getByRole('row', { name: /^button/ }).getByRole('button', { name: /QPushButton/ }).click()
  const dialog = page.getByRole('dialog', { name: 'How button is found' })
  await expect(dialog.getByRole('status')).toContainText('Finds nothing')
  await picture(page, 'query-nothing')
  await dialog.getByRole('checkbox', { name: 'Text' }).uncheck()
  await expect(dialog.getByRole('status')).toContainText(/Finds \d objects/)
  await expect(dialog.getByRole('button', { name: 'Save', exact: true })).toBeEnabled()
  await picture(page, 'query-several')
  await dialog.locator('.picture').getByRole('button', { name: 'Use addButton (QPushButton)' }).click()
  await expect(dialog.getByRole('status')).toContainText('Finds exactly one object.')
  await expect(dialog.getByRole('textbox', { name: 'Object name is' })).toHaveValue('addButton')
  await picture(page, 'query-one')
  await dialog.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(dialog).toHaveCount(0)
  await expect(map(page).getByRole('status')).toHaveText('Every query finds exactly one object.')
  await expect(map(page).getByRole('row', { name: /^button/ })).toContainText('addButton')
  await page.getByRole('button', { name: 'Undo', exact: true }).last().click()
  await expect(map(page).getByRole('row', { name: /^button/ })).toContainText('Plus')
})

test('an object is picked in the application while the query is open', async ({ page }) => {
  await suite(page, `ageSpin = '{"properties":{"objectName":"oldName"},"type":"^QSpinBox$"}'\n`)
  await tab(page, 'Object map').click()
  await map(page).getByRole('row', { name: /^ageSpin/ }).getByRole('button', { name: /QSpinBox/ }).click()
  const dialog = page.getByRole('dialog', { name: 'How ageSpin is found' })
  await dialog.getByRole('button', { name: 'Pick it in the application' }).click()
  await expect(dialog.getByRole('button', { name: 'Pick it in the application' })).toBeVisible({ timeout: 20_000 }) // the fake user pointed
  await expect(dialog.getByRole('textbox', { name: 'Object name is' })).not.toHaveValue('oldName')
  await expect(dialog.getByRole('status')).toContainText('Finds exactly one object.')
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(map(page).getByRole('row', { name: /^ageSpin/ })).toContainText('oldName')
})
