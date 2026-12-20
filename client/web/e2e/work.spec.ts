import { expect, test } from '@playwright/test'
import { cleanUp, connect, editor, open, panel, record, select, show, steps, suite, tab, tests } from './helpers.ts'

// What happens between the steps of the story in specter.spec.ts. Each test has a suite of its own.
test.afterAll(cleanUp)

test.beforeEach(async ({ page }) => {
  await open(page)
  await connect(page)
  await suite(page)
})

test('a recording that goes on, with the mouse and the keys', async ({ page }) => {
  await record(page, 'Record', 5)
  await record(page, 'Continue', 10)
  const recorder = panel(page, 'Recorder')
  await expect(recorder.getByText(/^10 steps\./)).toBeVisible()

  await steps(page).nth(6).click()
  await page.keyboard.press('ArrowDown')
  await expect(steps(page).nth(7)).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('Delete')
  await expect(steps(page)).toHaveCount(9)
  await page.keyboard.press('Delete') // the focus is still in the list
  await expect(steps(page)).toHaveCount(8)

  const row = steps(page).filter({ hasText: 'names.ageSpin' }).first()
  await row.click()
  await page.keyboard.press('F2')
  await page.keyboard.type('other')
  await page.keyboard.press('Escape')
  await expect(row).toContainText('names.ageSpin')
  await page.keyboard.press('F2')
  await page.keyboard.type('age')
  await page.keyboard.press('Enter')
  await expect(steps(page).filter({ hasText: 'names.age,' }).first()).toBeVisible()
})

test('recorded steps go to the end of main of a test that was only opened', async ({ page }) => {
  await record(page, 'Record', 5)
  await show(page, 'test_one.py')
  await tab(page, 'Recorder').click()
  await panel(page, 'Recorder').getByRole('button', { name: 'Insert into test_one.py' }).click()
  await expect(page.getByText('at the end of main')).toBeVisible()
  await expect(editor(page)).toContainText('m.checkExists(names.addButton)    m.setText(names.nameEdit')
  await tests(page).getByRole('button', { name: 'Run', exact: true }).click()
  await expect(tests(page).getByRole('status')).toHaveText('Passed')
})

test('a breakpoint outlives a change of the file; other files can be looked at while it stands', async ({ page }) => {
  await show(page, 'test_one.py')
  await editor(page).getByText('m.checkExists').click()
  await page.keyboard.press('F9')
  await tab(page, 'Object map').click()
  const map = panel(page, 'Object map')
  await map.getByRole('button', { name: 'addButton', exact: true }).click()
  await page.keyboard.type('plus')
  await page.keyboard.press('Enter')
  await show(page, 'test_one.py')
  await expect(editor(page)).toContainText('names.plus')
  await expect(tests(page).locator('.cm-breakpoint').filter({ visible: true })).toHaveCount(1) // the hidden one keeps the column's width
  await tests(page).getByRole('button', { name: 'Run', exact: true }).click()
  await expect(tests(page).getByRole('status')).toContainText('paused at a breakpoint')
  await tests(page).getByRole('button', { name: 'names.py', exact: true }).click()
  await expect(editor(page)).toContainText('nameEdit =')
  await page.waitForTimeout(300) // it used to jump back at once
  await expect(editor(page)).toContainText('nameEdit =')
  await tests(page).getByRole('button', { name: 'Resume' }).click()
  await expect(tests(page).getByRole('button', { name: 'Step through' })).toBeVisible()
})

test('a deleted test with unsaved text is in nobody\'s way', async ({ page }) => {
  await show(page, 'test_one.py')
  await editor(page).getByText('m.log').click()
  await page.keyboard.type('# mine ')
  const item = tests(page).getByRole('listitem').filter({ hasText: 'test_one.py' })
  await item.hover()
  await item.getByRole('button', { name: 'More for test_one' }).click()
  await page.getByRole('menuitem', { name: 'Delete…' }).click()
  await page.getByRole('button', { name: 'Delete it' }).click()
  await expect(item).toHaveCount(0)
  await tests(page).getByRole('button', { name: 'New test' }).click()
  await page.getByRole('dialog').getByLabel('Name').fill('two')
  await page.keyboard.press('Enter')
  await expect(editor(page)).toContainText('Nothing is tested yet')
  await tests(page).getByRole('button', { name: 'Run', exact: true }).click()
  await expect(tests(page).getByRole('status')).toHaveText('Passed')
})

test('a pick ends with the object it chose, and what was half typed goes nowhere', async ({ page }) => {
  await select(page, 'nameEdit')
  const object = panel(page, 'Selected object')
  await object.getByRole('searchbox', { name: 'Filter properties by name' }).fill('objectName')
  await page.getByRole('banner').getByRole('button', { name: 'Pick' }).click()
  await object.getByRole('button', { name: /^objectName: / }).click()
  await page.keyboard.type('half typed')
  await expect(object.getByRole('heading', { name: 'addButton' })).toBeVisible()
  await expect(page.getByRole('banner').getByRole('button', { name: 'Pick', exact: true })).toBeVisible()
  await expect(object.getByRole('button', { name: /^objectName: addButton/ })).toBeVisible()
  const tree = panel(page, 'Objects')
  await tree.getByRole('treeitem', { name: /ageSpin/ }).click()
  await expect(tree.locator('.row.selected')).toContainText('ageSpin')
  await page.keyboard.press('ArrowDown') // a click leaves the keys with the tree
  await expect(tree.locator('.row.selected')).not.toContainText('ageSpin')
})

test('the query can be copied', async ({ page }) => {
  await select(page, 'nameEdit')
  await panel(page, 'Selected object').getByRole('button', { name: 'Copy the query' }).click()
  await expect(page.getByText('The query is copied.')).toBeVisible()
  const filter = panel(page, 'Objects').getByRole('searchbox')
  await filter.click()
  await page.keyboard.press('Control+v')
  await expect(filter).toHaveValue(/"objectName":"nameEdit"/)
})

test('the newest run is shown, with pictures as large as one likes', async ({ page }) => {
  const header = page.getByRole('banner').getByRole('button', { name: 'Run tests' })
  const results = panel(page, 'Results')
  const runs = results.getByRole('list', { name: 'Runs' }).getByRole('button')
  await header.click()
  await expect(results.getByText('Passed').first()).toBeVisible()
  await runs.first().click()
  await show(page, 'test_one.py')
  await editor(page).getByText('m.log').click()
  await page.keyboard.press('End')
  await page.keyboard.press('Enter')
  await page.keyboard.type('m.failed("on purpose"')
  await header.click()
  await expect(runs).toHaveCount(2)
  await expect(runs.first()).toHaveAttribute('aria-current', 'true')
  await expect(results.getByText('on purpose')).toBeVisible()
  await results.getByRole('button', { name: /^Picture/ }).click()
  const dialog = page.getByRole('dialog', { name: 'on purpose' })
  await expect(dialog.getByRole('img')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)

  await suite(page) // another suite has no results
  await tab(page, 'Results').click()
  await expect(results.getByText('No results yet')).toBeVisible()
})

test('the files of two suites stay apart', async ({ page }) => {
  await show(page, 'names.py')
  await expect(editor(page)).toContainText('nameEdit')
  await suite(page, 'other = "1"\n')
  await show(page, 'names.py')
  await expect(editor(page)).toContainText('other')
  await editor(page).click()
  await page.keyboard.press('Control+z')
  await expect(editor(page)).not.toContainText('nameEdit')
  await expect(tests(page).getByRole('button', { name: 'Save' })).toBeDisabled()
})

test('the window looks as one left it', async ({ page, context }) => {
  const kept = page.waitForResponse((response) => response.url().endsWith('/api/ui/kept') && response.ok())
  await page.getByRole('banner').getByRole('button', { name: /^Theme/ }).click()
  await page.getByRole('menuitemradio', { name: 'Light' }).click()
  await kept
  const again = await context.newPage()
  await open(again)
  await expect(again.locator('html')).toHaveAttribute('data-theme', 'light')
  const back = again.waitForResponse((response) => response.url().endsWith('/api/ui/kept') && response.ok())
  await again.getByRole('banner').getByRole('button', { name: /^Theme/ }).click()
  await again.getByRole('menuitemradio', { name: 'Dark' }).click()
  await back
})
