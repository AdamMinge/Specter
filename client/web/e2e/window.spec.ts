import { expect, type Page, test } from '@playwright/test'
import { cleanUp, connect, editor, open, panel, record, select, show, steps, suite, tab, testOf, tests } from './helpers.ts'

// The daily work in the window: what one is told, what can be taken back, and the keys. Each test has a suite of its own.
test.afterAll(cleanUp)

test.beforeEach(async ({ page }) => {
  await open(page)
  await connect(page)
  await suite(page)
})

const recorder = (page: Page) => panel(page, 'Recorder')
const object = (page: Page) => panel(page, 'Selected object')
const heading = (page: Page) => object(page).getByRole('heading', { level: 2 })
const banner = (page: Page) => page.getByRole('banner')

async function change(page: Page, name: string, property: string, value: string): Promise<void> {
  await select(page, name)
  await object(page).getByRole('searchbox', { name: 'Filter properties by name' }).fill(property)
  await object(page).getByRole('button', { name: new RegExp(`^${property}: `) }).click()
  await page.keyboard.press('Control+a')
  await page.keyboard.type(value)
  await page.keyboard.press('Enter')
  await expect(object(page).getByRole('button', { name: `${property}: ${value}. Change it` })).toBeVisible()
}

/** The dialog for a start, with the fake application and these arguments more. */
async function dialogFor(page: Page, more: string) {
  await banner(page).getByRole('button', { name: 'Connect…' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('textbox', { name: 'Arguments' }).fill(`-m specter_fake --user ${more}`.trim())
  return dialog
}
async function closeApplication(page: Page): Promise<void> {
  await banner(page).getByRole('button', { name: /^Application: / }).click()
  await page.getByRole('menuitem', { name: 'Close the application' }).click()
  await expect(banner(page).getByRole('button', { name: 'Connect…' })).toBeVisible()
}

test('a replay says in the recorder what became of it', async ({ page }) => {
  await record(page, 'Record', 5)
  await steps(page).nth(1).click()
  await select(page, 'nameEdit')
  await object(page).getByRole('searchbox', { name: 'Filter properties by name' }).fill('placeholderText')
  await object(page).getByRole('button', { name: 'Check placeholderText' }).click()
  await expect(steps(page)).toHaveCount(6)

  await change(page, 'nameEdit', 'placeholderText', 'Somebody')
  await page.setViewportSize({ width: 1024, height: 640 }) // where what is said takes most of the panel
  await recorder(page).getByRole('button', { name: 'Replay' }).click()
  await expect(recorder(page).getByRole('status')).toContainText('Replaying') // it waits for the value
  const said = recorder(page).getByRole('alert')
  await expect(said).toContainText('The replay failed at 1 step.')
  await expect(said).toContainText('Full name')
  await expect(said).toContainText('Somebody')
  await expect(page.getByRole('option', { name: /Failed/ })).toBeInViewport({ ratio: 0.9 })
  await steps(page).nth(5).click()
  await said.getByRole('button', { name: /^Step 3: / }).click()
  await expect(steps(page).nth(2)).toHaveAttribute('aria-selected', 'true')
  await expect(steps(page).filter({ has: page.getByTitle(/^Failed/) }).or(steps(page).and(page.getByRole('option', { name: /Failed/ })))).toHaveCount(1)

  await change(page, 'nameEdit', 'placeholderText', 'Full name')
  await recorder(page).getByRole('button', { name: 'Replay' }).click()
  await expect(recorder(page).getByRole('status')).toHaveText(/The replay passed\./)
  await expect(page.getByRole('option', { name: /Failed/ })).toHaveCount(0)
})

test('what was done to a recording can be taken back', async ({ page }) => {
  await record(page, 'Record', 5)
  const all = await steps(page).locator('.line').allTextContents()
  const lines = () => steps(page).locator('.line')
  await steps(page).nth(1).click()
  await page.keyboard.press('Delete')
  await page.keyboard.press('Delete')
  await expect(steps(page)).toHaveCount(3)
  await page.keyboard.press('Control+z')
  await expect(steps(page)).toHaveCount(4)
  await page.keyboard.press('Control+z')
  await expect(lines()).toHaveText(all)
  await page.keyboard.press('Control+Shift+z')
  await expect(steps(page)).toHaveCount(4)
  await recorder(page).getByRole('button', { name: 'Undo: remove the step' }).click()
  await expect(lines()).toHaveText(all)

  // the keys belong to a field while one types in it
  const filter = panel(page, 'Objects').getByRole('searchbox')
  await steps(page).nth(0).click()
  await page.keyboard.press('Delete')
  await expect(steps(page)).toHaveCount(4)
  await filter.fill('name')
  await page.keyboard.press('Control+z')
  await expect(steps(page)).toHaveCount(4)
  await filter.fill('')

  await recorder(page).getByRole('button', { name: 'Discard' }).click()
  await expect(recorder(page).getByText('No recording')).toBeVisible()
  await page.getByRole('button', { name: 'Undo', exact: true }).last().click()
  await expect(steps(page)).toHaveCount(4)
})

test('the console stays at its end, also when pictures come in', async ({ page }) => {
  await suite(page, undefined, { 'test_pictures.py': testOf('for i in range(8):', '    m.log(f"number {i}")', '    m.screenshot(f"picture {i}")', 'm.log("the very end")') })
  await show(page, 'test_pictures.py')
  await tests(page).getByRole('button', { name: 'Run', exact: true }).click()
  await tab(page, 'Console').click()
  const console = panel(page, 'Console')
  await expect(console.getByRole('img', { name: 'Picture: picture 7' })).toBeAttached()
  await expect(console.getByText('test_pictures passed').last()).toBeInViewport()
  await console.getByRole('log').hover()
  await page.mouse.wheel(0, -600)
  await expect(console.getByText('test_pictures passed').last()).not.toBeInViewport()
})

test('the marked line is the one that runs, also after an edit while it stands', async ({ page }) => {
  await show(page, 'test_one.py')
  await editor(page).getByText('m.checkExists').click()
  await page.keyboard.press('F9')
  await tests(page).getByRole('button', { name: 'Run', exact: true }).click()
  const running = tests(page).locator('.cm-running')
  await expect(running).toContainText('m.checkExists')
  await editor(page).getByText('import names').click()
  await page.keyboard.press('End')
  await page.keyboard.type('\n# one\n# two')
  await expect(running).toContainText('m.checkExists')
  await page.getByRole('group', { name: 'Debugger' }).getByRole('button', { name: /^main/ }).click()
  await expect(tests(page).locator('.cm-activeLine')).toContainText('m.checkExists')
  await tests(page).getByRole('button', { name: 'Resume' }).click()
  await expect(tests(page).getByRole('status')).toContainText('Passed')
})

test('a test that fails leads to its line', async ({ page }) => {
  const body = ['m.log("begin")', ...Array.from({ length: 60 }, (_, i) => `x${i} = ${i}`), "m.checkProperty(names.nameEdit, 'placeholderText', 'nothing like it', timeout=0.2)"]
  await suite(page, undefined, { 'test_fails.py': testOf(...body) })
  await show(page, 'test_fails.py')
  await tests(page).getByRole('button', { name: 'Run', exact: true }).click()
  const status = tests(page).getByRole('status')
  await expect(status).toContainText('1 check failed')
  await expect(tests(page).locator('.cm-line.cm-failed')).toBeInViewport()
  await expect(tests(page).getByRole('note')).toContainText('nothing like it')
  await expect(editor(page)).not.toBeFocused()
  await status.getByRole('button', { name: 'line 67' }).click()
  await expect(editor(page)).toBeFocused()
  await expect(tests(page).locator('.cm-activeLine')).toContainText('nothing like it')
})

test('what failed is shown first, with the lines of the suite', async ({ page }) => {
  await suite(page, undefined, { 'test_two.py': testOf('import json', 'json.loads("{")') })
  await banner(page).getByRole('button', { name: 'Run tests' }).click()
  const results = panel(page, 'Results')
  await expect(results.getByRole('radio', { name: 'Failed 1' })).toBeChecked()
  await expect(results.getByRole('article')).toHaveCount(1)
  await expect(results.getByRole('article')).toContainText('test_two')
  await expect(results.getByRole('article').locator('pre').last()).toContainText('File "test_two.py"')
  await expect(results.getByRole('article').locator('pre').last()).not.toContainText('decoder.py')
  await results.getByRole('button', { name: 'Show the whole traceback' }).last().click()
  await expect(results.getByRole('article').locator('pre').last()).toContainText('decoder.py')
  await results.getByRole('radio', { name: 'Failed 1' }).focus()
  await page.keyboard.press('ArrowRight')
  await expect(results.getByRole('article')).toContainText('test_one')
  await expect(results.getByRole('button', { name: 'test_one', exact: true })).toHaveAttribute('aria-expanded', 'false')
})

test('the first window is there at once, and a start can be cancelled', async ({ page }) => {
  await closeApplication(page)
  const dialog = await dialogFor(page, '--start-after 40')
  await dialog.getByRole('button', { name: 'Start', exact: true }).click()
  await expect(banner(page).getByRole('status')).toContainText('Connecting to')
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await expect(dialog.getByRole('button', { name: 'Start', exact: true })).toBeEnabled()
  await expect(dialog.getByRole('alert')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(banner(page).getByRole('button', { name: 'Connect…' })).toBeVisible()

  await (await dialogFor(page, '')).getByRole('button', { name: 'Start', exact: true }).click()
  await expect(heading(page)).toHaveText('personForm')
  await expect(panel(page, 'Preview').getByRole('button', { name: /^Picture of the window/ })).toBeVisible()
})

test('a test runs in the open application, or in a fresh one', async ({ page }) => {
  await show(page, 'test_one.py')
  const where = tests(page).getByRole('button', { name: 'Where to run test_one' })
  await where.click()
  await page.getByRole('menuitem', { name: /In a fresh application/ }).click()
  const dialog = page.getByRole('dialog', { name: 'Settings of the suite' })
  await dialog.getByRole('button', { name: 'Use the connected application' }).click()
  await dialog.getByRole('textbox', { name: 'Arguments' }).fill('-m specter_fake')
  await dialog.getByRole('button', { name: 'Save' }).click()
  await expect(dialog).toHaveCount(0)
  const pid = async () => (await banner(page).getByRole('button', { name: /^Application: / }).getAttribute('aria-label'))!
  const before = await pid()
  await editor(page).click()
  await page.keyboard.press('Control+F5')
  const results = panel(page, 'Results')
  await expect(results.getByText(/^1 passed, .* s, with /)).toBeVisible({ timeout: 30_000 })
  expect(await pid()).toBe(before) // the open one is as it was
})

test('the keys', async ({ page }) => {
  await page.request.post('/api/recorder/clear') // there is nothing to ask about
  await tab(page, 'Recorder').click()
  await page.keyboard.press('F8')
  await expect(steps(page)).toHaveCount(5)
  await page.keyboard.press('F8')
  await expect(recorder(page).getByRole('button', { name: 'Continue' })).toBeVisible()
  await select(page, 'addButton')
  await page.keyboard.press('F7')
  await expect(steps(page).last()).toContainText('m.checkExists(names.addButton')
  await object(page).getByRole('searchbox', { name: 'Filter properties by name' }).fill('toolTip')
  await object(page).getByRole('button', { name: 'Check toolTip' }).focus()
  await page.keyboard.press('F7')
  await expect(steps(page).last()).toContainText("'toolTip'")
  await expect(steps(page)).toHaveCount(7) // one check, not two
  await page.keyboard.press('Shift+F8')
  await expect(recorder(page).getByRole('status')).toContainText('The replay passed')

  await select(page, 'nameEdit')
  await page.keyboard.press('F6')
  await expect(heading(page)).toHaveText('addButton')

  await show(page, 'test_one.py')
  await expect(editor(page)).toContainText('m.checkExists')
  await page.keyboard.press('F5')
  await expect(tests(page).getByRole('status')).toContainText('Passed')
  await tab(page, 'Console').click()
  await page.getByRole('button', { name: 'Clear' }).click()
  await page.keyboard.press('F5') // not from a panel where the test is not in view; and the page is not loaded again
  await page.waitForTimeout(300)
  await expect(panel(page, 'Console').getByText('Nothing yet')).toBeVisible()

  await page.keyboard.press('?')
  const list = page.getByRole('dialog', { name: 'Keys' })
  await expect(list.getByText('Record, or stop recording')).toBeVisible()
  await page.keyboard.press('Escape')
  await banner(page).getByRole('button', { name: 'Keys' }).click()
  await expect(list).toBeVisible()
  await list.getByRole('button', { name: 'Close' }).click()
  await panel(page, 'Objects').getByRole('searchbox').focus()
  await page.keyboard.type('a?')
  await expect(list).toHaveCount(0)
})

test('from the filter to the object, and a position as it is shown', async ({ page }) => {
  const tree = panel(page, 'Objects')
  await tree.getByRole('searchbox').fill('edit')
  await expect(tree.locator('.count')).toHaveText(/^4 of \d+$/)
  await page.keyboard.press('Enter')
  await expect(heading(page)).toHaveText('nameEdit')
  await expect(tree.getByRole('tree')).toBeFocused()
  await page.keyboard.press('ArrowDown')
  await expect(heading(page)).toHaveText('birthEdit')
  await tree.getByRole('searchbox').fill('')

  await object(page).getByRole('searchbox', { name: 'Filter properties by name' }).fill('geometry')
  await object(page).getByRole('button', { name: /^geometry: 104, 124, 120 × 26/ }).click()
  await expect(object(page).getByRole('textbox', { name: 'geometry' })).toHaveValue('104, 124, 120 × 26')
  await page.keyboard.press('Control+a')
  await page.keyboard.type('104 124 130x26')
  await page.keyboard.press('Enter')
  await expect(object(page).getByRole('button', { name: /^geometry: 104, 124, 130 × 26/ })).toBeVisible()
})

test('a recording is saved also when there is no suite yet', async ({ page }) => {
  await record(page, 'Record', 5)
  const folder = await suite(page)
  await banner(page).getByRole('button', { name: `Suite: ${folder}` }).click()
  await page.getByRole('menuitem', { name: 'Close the suite' }).click()
  await expect(banner(page).getByRole('button', { name: 'Suite', exact: true })).toBeVisible()
  await tab(page, 'Recorder').click()
  await recorder(page).getByRole('button', { name: 'Save as test…' }).click()
  await page.getByRole('dialog', { name: 'Open or create a suite' }).getByRole('textbox', { name: 'Folder' }).fill(folder)
  await page.keyboard.press('Enter')
  await page.getByRole('dialog').getByLabel('Name').fill('after_all')
  await page.keyboard.press('Enter')
  await expect(editor(page)).toContainText('m.click(names.addButton)')
})

test('the object map leads to what is broken, and a repair can be taken back', async ({ page }) => {
  const folder = await suite(page, `addButton = '{"properties":{"objectName":"addButton"},"type":"^QPushButton$"}'\nnameEdit = '{"properties":{"objectName":"oldName"},"type":"^QLineEdit$"}'\n`)
  await select(page, 'clearButton')
  await tab(page, 'Object map').click()
  const map = panel(page, 'Object map')
  await expect(map.getByRole('status')).toHaveText('1 query does not find exactly one object now.')
  await expect(map.getByRole('row').nth(1)).toContainText('nameEdit')
  const repair = map.getByRole('button', { name: 'Use the selected object for nameEdit' })
  await expect(repair).toHaveText('Use the selected object')
  await repair.click()
  const question = page.getByRole('dialog')
  await expect(question).toContainText('nameEdit is a QLineEdit, and the selected object is a QPushButton')
  await question.getByRole('button', { name: 'Cancel' }).click()
  await expect(map.getByRole('row').nth(1)).toContainText('oldName')

  await select(page, 'nameEdit')
  await repair.click()
  await expect(map.getByRole('status')).toHaveText('Every query finds exactly one object.')
  await page.getByRole('button', { name: 'Undo', exact: true }).last().click()
  await expect(map.getByRole('status')).toHaveText('1 query does not find exactly one object now.')
  await expect(map.getByRole('row').nth(1)).toContainText('oldName')
  expect(folder).toBeTruthy()
})

test('the window without a mouse', async ({ page }) => {
  await suite(page)
  await select(page, 'addButton')
  const focused = page.locator(':focus')

  // A list is one stop: the arrows go through its rows, and from button to button.
  const properties = panel(page, 'Selected object')
  await properties.getByRole('searchbox').focus()
  await page.keyboard.press('ArrowDown')
  const first = await focused.getAttribute('aria-label')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowRight')
  expect(await focused.getAttribute('aria-label')).not.toBe(first)
  expect(await properties.locator('table [tabindex="0"]').count()).toBe(1)
  let stops = 0
  const inTabs = page.getByRole('tablist', { name: 'Panels' }).locator(':focus')
  while ((await inTabs.count()) === 0 && stops < 20) {
    await page.keyboard.press('Tab')
    stops++
  }
  expect(stops).toBeLessThan(5)

  await page.keyboard.press('Control+2')
  await expect(tab(page, 'Tests')).toHaveAttribute('aria-selected', 'true')
  await expect(tests(page).getByRole('button', { name: 'names.py', exact: true })).toBeFocused() // no file is open yet
  await page.keyboard.press('End')
  await page.keyboard.press('Enter')
  await expect(editor(page)).toContainText('m.log("begin")')
  await page.keyboard.press('Control+4')
  await expect(panel(page, 'Object map').getByRole('button', { name: 'nameEdit', exact: true })).toBeFocused()
  await page.keyboard.press('Control+2')
  await expect(editor(page)).toBeFocused()
  await page.keyboard.press('Control+Shift+O')
  await expect(panel(page, 'Objects').getByRole('searchbox')).toBeFocused()

  // What opened the dialog is not there any more when it closes.
  await record(page, 'Record', 5)
  const save = recorder(page).getByRole('button', { name: 'Save as test…' })
  await save.focus()
  await page.keyboard.press('Enter')
  await page.getByRole('dialog').getByLabel('Name').fill('by keys')
  await page.keyboard.press('Enter')
  await expect(editor(page)).toContainText('m.click(names.addButton)')
  await expect(editor(page)).toBeFocused()
})

test('a small window, and narrow panes', async ({ page }) => {
  const lower = page.getByRole('separator', { name: 'Height of the lower panels' })
  const share = async () => {
    const [bar, main] = [(await lower.boundingBox())!, (await page.locator('main').boundingBox())!]
    return (bar.y - main.y) / main.height
  }
  const before = await share()
  await page.setViewportSize({ width: 1024, height: 600 })
  expect(Math.abs((await share()) - before)).toBeLessThan(0.03)

  const width = page.getByRole('separator', { name: 'Width of the properties' })
  await width.focus()
  for (let i = 0; i < 12; i++) await page.keyboard.press('ArrowRight')
  await select(page, 'nameEdit')
  const methods = (await object(page).getByRole('tab', { name: /Methods/ }).boundingBox())!
  const filter = (await object(page).getByRole('searchbox').boundingBox())!
  const apart = filter.y >= methods.y + methods.height || filter.x >= methods.x + methods.width
  expect(apart).toBe(true)
  for (let i = 0; i < 12; i++) await page.keyboard.press('ArrowLeft')

  // the word that appears in the row one is at covers nothing of the value
  const value = object(page).getByRole('button', { name: /^objectName: / })
  await value.hover()
  const check = object(page).getByRole('button', { name: 'Check objectName' })
  await expect(check).toContainText('Check')
  const [ends, begins] = [(await value.boundingBox())!, (await check.boundingBox())!]
  expect(ends.x + ends.width).toBeLessThanOrEqual(begins.x)

  const long = 'test_' + 'a_rather_long_name_for_what_it_does_'.repeat(4) + 'x'
  await suite(page, undefined, { [`${long}.py`]: testOf('m.failed("this is wrong")') })
  await banner(page).getByRole('button', { name: 'Run tests' }).click()
  const failed = panel(page, 'Results').getByRole('article').filter({ hasText: long }).locator('.badge')
  await expect(failed).toHaveText('Failed')
  await expect(failed).toBeInViewport({ ratio: 1 })
  await expect(panel(page, 'Results').getByText(/ s, with /)).toBeVisible() // the run has written its results
})
