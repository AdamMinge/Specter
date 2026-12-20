import { expect, test } from '@playwright/test'
import { connect, open, panel, select, tab } from './helpers.ts'

// What a tester does with Specter, over the fake application: one story, in order, on one server.
test.describe.configure({ mode: 'serial' })

test('connect, look at objects, change a property', async ({ page }) => {
  await open(page)
  await expect(panel(page, 'Objects').getByText('No application')).toBeVisible()
  await connect(page)

  await select(page, 'nameEdit')
  const object = panel(page, 'Selected object')
  await object.getByRole('searchbox', { name: 'Filter properties by name' }).fill('text')
  await object.getByRole('button', { name: /^text: empty/ }).click()
  await page.keyboard.type('Grace')
  await page.keyboard.press('Enter')
  await expect(object.getByRole('button', { name: /^text: Grace/ })).toBeVisible()

  await object.getByRole('tab', { name: /Methods/ }).click()
  await object.getByRole('searchbox', { name: 'Filter methods by name' }).fill('clear')
  await object.getByRole('button', { name: 'Call clear' }).click()
  await object.getByRole('tab', { name: /Properties/ }).click()
  await object.getByRole('searchbox', { name: 'Filter properties by name' }).fill('text')
  await expect(object.getByRole('button', { name: /^text: empty/ })).toBeVisible()
})

test('find an object by clicking its picture, and by pointing at it in the application', async ({ page }) => {
  await open(page)
  await connect(page)
  await select(page, 'personForm')
  const picture = panel(page, 'Preview').getByRole('button', { name: /^Picture of the window/ })
  await expect(picture).toBeVisible()
  await picture.click({ position: { x: 60, y: 8 } })
  const heading = panel(page, 'Selected object').getByRole('heading', { level: 2 })
  await expect(heading).not.toHaveText('personForm')

  await page.getByRole('banner').getByRole('button', { name: 'Pick' }).click()
  await expect(heading).toHaveText('addButton') // where the fake user rests the pointer
  await expect(page.getByRole('banner').getByRole('button', { name: 'Pick', exact: true })).toBeVisible()
  await expect(panel(page, 'Objects').getByRole('treeitem', { name: /addButton/ })).toBeVisible()
})

test('record with a check, replay, save as a test', async ({ page }) => {
  await open(page)
  await connect(page)
  await page.getByRole('banner').getByRole('button', { name: 'Record', exact: true }).click()
  const recorder = panel(page, 'Recorder')
  await expect(recorder.getByRole('option', { name: /names\.addButton/ })).toBeVisible()
  await page.getByRole('banner').getByRole('button', { name: 'Stop recording' }).click()
  await expect(recorder.getByRole('option')).toHaveCount(5)

  // a check after the first step
  await recorder.getByRole('option').first().click()
  await select(page, 'nameEdit')
  const object = panel(page, 'Selected object')
  await object.getByRole('searchbox', { name: 'Filter properties by name' }).fill('text')
  await object.getByRole('button', { name: 'Check text' }).click()
  await expect(recorder.getByRole('option').nth(1)).toContainText("m.checkProperty(names.nameEdit, 'text'")
  await expect(recorder.getByRole('textbox', { name: "The recording's script" })).toContainText('m.checkProperty(')

  // a step one does not want
  await recorder.getByRole('option', { name: /ageSpin/ }).click()
  await recorder.getByRole('button', { name: 'Remove the step', exact: true }).click()
  await expect(recorder.getByRole('option')).toHaveCount(5)
  await recorder.getByRole('option').nth(1).click()
  await recorder.getByRole('button', { name: 'Remove the step', exact: true }).click()

  await recorder.getByRole('button', { name: 'Replay' }).click()
  await tab(page, 'Console').click()
  await expect(panel(page, 'Console').getByText('Recording passed')).toBeVisible()

  await tab(page, 'Recorder').click()
  await recorder.getByRole('button', { name: 'Save as test…' }).click()
  await page.getByRole('dialog').getByLabel('Name').fill('new: person')
  await expect(page.getByRole('dialog')).toContainText('A name cannot have “:”')
  await page.getByRole('dialog').getByLabel('Name').fill('new person')
  await page.keyboard.press('Enter')
  await expect(panel(page, 'Tests').getByRole('textbox', { name: 'Editor' })).toContainText('m.click(names.addButton)')
})

test('edit, break, step and finish a test', async ({ page }) => {
  await open(page)
  await connect(page)
  await tab(page, 'Tests').click()
  const tests = panel(page, 'Tests')
  await tests.getByRole('button', { name: 'test_add_person.py', exact: true }).click()
  const editor = tests.getByRole('textbox', { name: 'Editor' })
  await expect(editor).toContainText('m.section("Add a person")')

  // completion knows the names of the suite
  await editor.getByText('m.section("Add a person")').click()
  await page.keyboard.press('End')
  await page.keyboard.press('Enter')
  await page.keyboard.type('m.log(names.statusL')
  await expect(page.getByRole('option', { name: 'statusLabel' })).toBeVisible()
  await page.waitForTimeout(100) // for 75 ms after the list has opened, CodeMirror leaves the keys to the text
  await page.keyboard.press('Enter')
  await expect(editor).toContainText('m.log(names.statusLabel)')
  await page.keyboard.press('F9') // a breakpoint on this line
  await page.keyboard.press('Control+s')
  await expect(tests.getByRole('button', { name: 'Save' })).toBeDisabled()

  await tests.getByRole('button', { name: 'Run', exact: true }).click()
  const debug = page.getByRole('group', { name: 'Debugger' })
  await expect(debug).toBeVisible()
  await expect(tests.getByRole('status')).toContainText('paused at a breakpoint')
  await expect(debug.getByRole('button', { name: /^main test_add_person\.py:7/ })).toBeVisible()
  await tests.getByRole('button', { name: 'Step over' }).click()
  await expect(debug.getByRole('button', { name: /^main test_add_person\.py:8/ })).toBeVisible()
  await tests.getByRole('button', { name: 'Resume' }).click()
  await expect(tests.getByRole('button', { name: 'Run', exact: true })).toBeEnabled()
})

test('run the suite and look at what failed', async ({ page }) => {
  await open(page)
  await tab(page, 'Tests').click()
  const tests = panel(page, 'Tests')
  await tests.getByRole('button', { name: 'New test' }).click()
  await page.getByRole('dialog').getByLabel('Name').fill('wrong')
  await page.keyboard.press('Enter')
  const editor = tests.getByRole('textbox', { name: 'Editor' })
  await editor.getByText('m.log("Nothing is tested yet")').click()
  await page.keyboard.press('End')
  await page.keyboard.press('Enter')
  await page.keyboard.type("m.checkProperty(names.statusLabel, 'text', 'something else', timeout=0.3")
  await page.getByRole('banner').getByRole('button', { name: 'Run tests' }).click()

  const results = panel(page, 'Results')
  await expect(results.getByRole('article')).toHaveCount(3)
  await expect(results.getByText('Failed', { exact: true }).first()).toBeVisible({ timeout: 40_000 })
  const wrong = results.getByRole('article').filter({ hasText: 'test_wrong' })
  await expect(wrong).toContainText('1 check failed')
  await expect(wrong.getByRole('img', { name: /^Picture/ })).toBeVisible()
  await tab(page, 'Console').click()
  await expect(panel(page, 'Console').getByText(/^The run has finished/)).toBeInViewport() // the end of a long list
  await tab(page, 'Results').click()
  await wrong.getByRole('button', { name: 'test_wrong.py:7' }).first().click()
  await expect(tests.getByRole('textbox', { name: 'Editor' })).toContainText('something else')
})

test('the object map', async ({ page }) => {
  await open(page)
  await connect(page)
  await tab(page, 'Object map').click()
  const map = panel(page, 'Object map')
  await map.getByRole('button', { name: 'Find all in the application' }).click()
  await expect(map.getByRole('status')).toContainText('exactly one object')
  await map.getByRole('button', { name: 'statusLabel', exact: true }).click()
  await map.getByRole('textbox', { name: 'Name of statusLabel' }).fill('status')
  await page.keyboard.press('Enter')
  await expect(map.getByRole('button', { name: 'status', exact: true })).toBeVisible()
  await tab(page, 'Tests').click()
  await panel(page, 'Tests').getByRole('button', { name: 'test_add_person.py', exact: true }).click()
  await expect(panel(page, 'Tests').getByRole('textbox', { name: 'Editor' })).toContainText('names.status,')
})

test('a reload shows the same state; unsaved text asks before it is lost', async ({ page }) => {
  await open(page)
  await connect(page)
  const count = await panel(page, 'Objects').locator('.count').textContent()
  await page.reload()
  await expect(panel(page, 'Objects').locator('.count')).toHaveText(count!)
  await tab(page, 'Tests').click()
  await panel(page, 'Tests').getByRole('button', { name: 'names.py', exact: true }).click()
  await panel(page, 'Tests').getByRole('textbox', { name: 'Editor' }).click()
  await page.keyboard.type('# mine')
  const answer = page.evaluate(() => window.specterBeforeClose?.())
  await expect(page.getByRole('dialog')).toContainText('the changes in names.py')
  await page.getByRole('button', { name: 'Stay' }).click()
  expect(await answer).toBe('stay')
})

declare global {
  interface Window {
    specterBeforeClose?: () => Promise<string>
  }
}
