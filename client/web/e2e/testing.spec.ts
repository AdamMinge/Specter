import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { expect, type Page, test } from '@playwright/test'
import { cleanUp, connect, editor, open, panel, show, suite, tab, testOf, tests } from './helpers.ts'

// Writing and debugging tests: warnings before a run, the debugger, and what one does with files.
test.afterAll(cleanUp)

test.beforeEach(async ({ page }) => {
  await open(page)
  await connect(page)
})

// One that fails while a script is paused, or with the debugger open, must not be in the way of the others.
test.afterEach(async ({ page }) => {
  await page.request.post('/api/script/control', { data: { command: 'stop' } })
  await page.request.put('/api/ui/kept', { data: { values: { 'debug.open': false, 'debug.watches': [], 'debug.history': [] } } })
})

const debug = (page: Page) => page.getByRole('group', { name: 'Debugger' })
const run = (page: Page) => tests(page).getByRole('button', { name: 'Run', exact: true })
const status = (page: Page) => tests(page).getByRole('status').first()
const files = (page: Page) => tests(page).getByRole('list', { name: 'Files of the suite' }).getByRole('listitem')
const file = (page: Page, name: string) => files(page).filter({ has: page.getByRole('button', { name: new RegExp(`^${name}`) }) })
/** A breakpoint at the line with this text. */
async function breakAt(page: Page, text: string) {
  await editor(page).getByText(text).first().click()
  await page.keyboard.press('F9')
}

test('what cannot work is marked before a run, and can be put right', async ({ page }) => {
  const folder = await suite(page, undefined, {
    'test_wrong.py': testOf('m.log("begin")', 'm.waitForObjekt(names.addButton)', 'm.click(names.adButton)', 'm.setText(names.nameEdit)'),
  })
  await show(page, 'test_wrong.py')
  const marks = tests(page).locator('.cm-finding')
  await expect(marks).toHaveText(['waitForObjekt', 'adButton', 'setText'])
  const count = tests(page).getByRole('button', { name: '3 warnings in test_wrong.py' })
  await marks.nth(2).hover()
  const note = tests(page).locator('.cm-note')
  await expect(note).toHaveText('setText also needs text: setText(query, text, *, timeout=None)')
  await page.mouse.move(0, 0)
  await expect(note).toHaveCount(0)

  await count.click()
  await expect(note).toContainText('m has no waitForObjekt. Did you mean waitForObject?')
  await page.keyboard.press('Control+.')
  await expect(editor(page)).toContainText('m.waitForObject(names.addButton)')
  await expect(marks).toHaveText(['adButton', 'setText'])
  await page.keyboard.press('F4')
  await note.getByRole('button', { name: 'Write addButton' }).click()
  await expect(editor(page)).toContainText('m.click(names.addButton)')
  await expect(tests(page).getByRole('button', { name: '1 warning in test_wrong.py' })).toBeVisible()

  // A name that is not saved yet is one all the same: it is saved before anything runs.
  await page.keyboard.press('Control+End')
  await page.keyboard.type('\nprint(names.later)')
  await expect(marks).toHaveText(['setText', 'later'])
  await tests(page).getByRole('button', { name: 'names.py', exact: true }).click()
  await editor(page).getByText('addButton =').click()
  await page.keyboard.press('Control+End')
  await page.keyboard.type("later = '{{}'")
  await tests(page).getByRole('button', { name: 'test_wrong.py ●' }).click()
  await expect(marks).toHaveText(['setText'])
  await editor(page).getByText('m.setText').click()
  await page.keyboard.press('End')
  await page.keyboard.type(' +')
  await expect(note).toHaveCount(0)
  await expect(async () => {
    await page.keyboard.press('F4') // it is looked at a moment after one has typed
    await expect(note).toContainText('This is not Python: invalid syntax.', { timeout: 300 })
  }).toPass()
  expect(readFileSync(join(folder, 'names.py'), 'utf-8')).not.toContain('later')
})

test('look at values while a test is paused', async ({ page }) => {
  await suite(page, undefined, {
    'test_values.py': testOf('person = {"name": "Alice", "age": 42}', 'text = "line one\\nline two\\n" + "x" * 400', 'for i in range(3):', '    m.log(i)', 'm.log("end")'),
  })
  await show(page, 'test_values.py')
  await breakAt(page, 'm.log(i)')
  await run(page).click()
  await expect(status(page)).toContainText('paused at a breakpoint')
  const field = debug(page).getByRole('textbox', { name: 'Evaluate an expression' })
  await field.fill('person["age"] + i')
  await page.keyboard.press('Enter')
  const answers = debug(page).getByRole('region', { name: 'Answers' })
  await expect(answers.getByRole('listitem')).toHaveText(/person\["age"\] \+ i\s*42/)
  await page.keyboard.type('nobody')
  await page.keyboard.press('Enter')
  await expect(answers.getByRole('listitem').first()).toContainText("NameError: name 'nobody' is not defined")
  await page.keyboard.press('ArrowUp')
  await page.keyboard.press('ArrowUp')
  await expect(field).toHaveValue('person["age"] + i')
  await page.keyboard.press('ArrowDown')
  await expect(field).toHaveValue('nobody')
  await answers.getByRole('button', { name: 'Watch person["age"] + i' }).click()
  const watch = debug(page).getByRole('region', { name: 'Watch' })
  await expect(watch.getByRole('listitem')).toContainText('42')

  // a long text, as it reads
  const variables = debug(page).getByRole('region', { name: 'Variables' })
  await variables.getByRole('button', { name: /^text / }).click()
  await expect(variables.locator('pre')).toHaveText(`line one\nline two\n${'x'.repeat(400)}`)
  await expect(variables).toContainText('str, 418 characters')

  // the pointer on a name in the editor
  await editor(page).getByText('person = ').hover({ position: { x: 55, y: 8 } })
  await expect(tests(page).locator('.cm-value')).toContainText("{'name': 'Alice', 'age': 42}")
  await page.mouse.move(0, 0)

  // the debugger and its buttons stay while the script goes on for a moment
  await page.evaluate(() => {
    const seen = ((window as unknown as { seen: string[] }).seen = [] as string[])
    new MutationObserver((changes) => {
      for (const change of changes)
        for (const node of change.removedNodes)
          if (node instanceof HTMLElement && (node.matches('[aria-label=Debugger], [aria-label="Step over"]') || node.querySelector('[role=group][aria-label=Debugger], [aria-label="Step over"]'))) seen.push(node.outerHTML.slice(0, 80))
    }).observe(document.body, { childList: true, subtree: true })
  })
  const over = tests(page).getByRole('button', { name: 'Step over' })
  await over.focus()
  await page.keyboard.press('Enter')
  await expect(tests(page).locator('.cm-running')).toContainText('for i in')
  await page.keyboard.press('Enter')
  await expect(tests(page).locator('.cm-running')).toContainText('m.log(i)')
  await expect(watch.getByRole('listitem')).toContainText('43')
  await expect(over).toBeFocused()
  expect(await page.evaluate(() => (window as unknown as { seen: string[] }).seen)).toEqual([])

  await page.keyboard.press('F9') // not in the editor: nothing
  await debug(page).getByRole('button', { name: 'Remove test_values.py:9' }).click()
  await tests(page).getByRole('button', { name: 'Resume' }).click()
  await expect(status(page)).toContainText('Passed')
  await expect(debug(page)).toHaveCount(0)

  // what is watched is kept
  await page.waitForResponse((answer) => answer.url().endsWith('/ui/kept'), { timeout: 1000 }).catch(() => {})
  await page.reload()
  await tab(page, 'Tests').click()
  await tests(page).getByRole('button', { name: 'Debugger' }).click()
  await expect(watch.getByRole('listitem')).toContainText('person["age"] + i')
  await watch.getByRole('button', { name: 'Do not watch person["age"] + i' }).click()
  await tests(page).getByRole('button', { name: 'Debugger' }).click()
  await expect(debug(page)).toHaveCount(0)
})

test('the breakpoints of the suite, and their conditions', async ({ page }) => {
  await suite(page, undefined, { 'test_rows.py': testOf('for row in range(5):', '    m.log(row)', 'm.log("end")') })
  await show(page, 'test_one.py')
  await breakAt(page, 'm.checkExists')
  await show(page, 'test_rows.py')
  await breakAt(page, 'm.log(row)')
  await tests(page).getByRole('button', { name: 'Debugger' }).click()
  const list = debug(page).getByRole('region', { name: /^Breakpoints/ })
  await expect(list.getByRole('listitem')).toHaveText([/test_one\.py:7/, /test_rows\.py:7/])

  await list.getByRole('button', { name: 'Condition of test_rows.py:7' }).click()
  const dialog = page.getByRole('dialog', { name: 'Breakpoint at line 7' })
  await dialog.getByLabel('Stop only when').fill('row == 3')
  await page.keyboard.press('Enter')
  await expect(list.getByRole('listitem').nth(1)).toContainText('when row == 3')
  await list.getByRole('button', { name: 'Condition of test_one.py:7' }).click() // of a file that is not shown
  await page.getByRole('dialog', { name: 'Breakpoint at test_one.py:7' }).getByLabel('Stop only when').fill('nobody')
  await page.keyboard.press('Enter')
  await expect(list.getByRole('listitem').first()).toContainText('when nobody')

  await run(page).click()
  await expect(debug(page).getByRole('region', { name: 'Variables' })).toContainText(/row\s*3/)
  await tests(page).getByRole('button', { name: 'Resume' }).click()
  await expect(status(page)).toContainText('Passed')

  await list.getByRole('button', { name: /^test_one\.py:7/ }).click()
  await expect(tests(page).locator('.cm-activeLine')).toContainText('m.checkExists')
  await run(page).click()
  await expect(debug(page).getByRole('alert')).toContainText("The condition nobody cannot be answered here. NameError: name 'nobody' is not defined")
  await tests(page).getByRole('button', { name: 'Stop', exact: true }).click()
  await expect(status(page)).toContainText('Stopped')

  await list.getByRole('button', { name: 'Remove all breakpoints' }).click()
  await expect(list.getByRole('listitem')).toHaveText(/Click beside a line number/)
  await page.getByRole('button', { name: 'Undo', exact: true }).last().click()
  await expect(list.getByRole('listitem')).toHaveCount(2)
  await list.getByRole('button', { name: 'Remove test_rows.py:7' }).click()
  await expect(list.getByRole('listitem')).toHaveText([/test_one\.py:7/])
  await tests(page).getByRole('button', { name: 'Debugger' }).click()
})

test('several tests at once, by name and by tag', async ({ page }) => {
  await suite(page, undefined, {
    'test_a.py': `TAGS = ["smoke"]\n${testOf('m.log(1)')}`,
    'test_b.py': `TAGS = ["smoke", "slow"]\nSKIP = "needs a printer"\n${testOf('m.log(1)')}`,
    'test_c.py': testOf('m.log(1)'),
  })
  await tab(page, 'Tests').click()
  await expect(file(page, 'test_b')).toContainText('skipped')
  await expect(file(page, 'test_b').getByTitle('It is not run: needs a printer')).toBeVisible()
  await file(page, 'test_a').getByRole('button', { name: '#smoke' }).click()
  await expect(files(page)).toHaveText([/test_a/, /test_b/])
  await expect(tests(page).getByRole('button', { name: 'Run the 2 tests shown' })).toBeEnabled()
  const filter = tests(page).getByRole('searchbox', { name: /^Filter the files/ })
  await filter.fill('nothing like it')
  await expect(files(page)).toContainText('Nothing is called “nothing like it”.')
  await filter.press('Escape')
  await expect(files(page)).toHaveCount(5)

  const box = (name: string) => file(page, name).getByRole('checkbox')
  await box('test_a').click()
  await box('test_c').click({ modifiers: ['Shift'] })
  await expect(tests(page).getByRole('checkbox', { checked: true })).toHaveCount(3)
  await box('test_b').click()
  await tests(page).getByRole('button', { name: 'Run 2 chosen tests' }).click()
  const results = panel(page, 'Results')
  await expect(results.getByText(/^2 passed, .* s, with /)).toBeVisible({ timeout: 30_000 })
  await expect(results.getByRole('article')).toHaveText([/test_a/, /test_c/])
  await tab(page, 'Tests').click()
  await tests(page).getByRole('button', { name: 'Choose none' }).click()
  await expect(tests(page).getByRole('checkbox', { checked: true })).toHaveCount(0)
})

test('rename, duplicate and delete a test that is not saved', async ({ page }) => {
  const folder = await suite(page)
  await show(page, 'test_one.py')
  await breakAt(page, 'm.checkExists')
  await editor(page).getByText('m.log').click()
  await page.keyboard.press('Home')
  await page.keyboard.type('# mine')
  await page.keyboard.press('Enter')

  await file(page, 'test_one').click({ button: 'right' })
  await page.getByRole('menuitem', { name: 'Rename…' }).click()
  const rename = page.getByRole('dialog', { name: 'Rename test_one' })
  await expect(rename.getByRole('button', { name: 'Rename' })).toBeDisabled()
  await page.keyboard.type('first') // the old name is selected
  await page.keyboard.press('Enter')
  await expect(rename).toHaveCount(0)
  await expect(file(page, 'test_first')).toContainText('●')
  await expect(editor(page)).toContainText('# mine')
  await expect(tests(page).locator('.cm-breakpoint').filter({ visible: true })).toHaveCount(1)
  expect(readFileSync(join(folder, 'test_first.py'), 'utf-8')).not.toContain('mine')
  await editor(page).getByText('m.log').click()
  await page.keyboard.press('Control+z') // the new line
  await page.keyboard.press('Control+z')
  await expect(editor(page)).not.toContainText('# mine')
  await page.keyboard.press('Control+y')
  await page.keyboard.press('Control+y')
  await expect(editor(page)).toContainText('# mine')

  await file(page, 'test_first').hover()
  await file(page, 'test_first').getByRole('button', { name: 'More for test_first' }).click()
  await page.getByRole('menuitem', { name: 'Duplicate…' }).click()
  await page.getByRole('dialog', { name: 'Duplicate test_first' }).getByLabel('Name').fill('first')
  await page.keyboard.press('Control+a')
  await page.keyboard.type('wrong: a name')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog')).toContainText('A name cannot have “:”')
  await page.keyboard.press('Control+a')
  await page.keyboard.type('second')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(tests(page).getByRole('button', { name: 'test_second.py', exact: true })).toHaveAttribute('aria-current', 'true')
  expect(readFileSync(join(folder, 'test_second.py'), 'utf-8')).toContain('# mine')
  await expect(file(page, 'test_first')).toContainText('●')

  await tests(page).getByRole('button', { name: 'test_second.py', exact: true }).press('Delete')
  await page.getByRole('button', { name: 'Delete it' }).click()
  await expect(files(page)).toHaveCount(2)
})

test('find in all files', async ({ page }) => {
  await suite(page, undefined, { 'test_two.py': testOf('m.log("Begin again")', 'm.log("end")') })
  await show(page, 'test_one.py')
  await editor(page).getByText('m.checkExists').click()
  await page.keyboard.press('Home')
  await page.keyboard.type('# begin here')
  await page.keyboard.press('Enter')
  await page.keyboard.press('Control+Shift+F')
  const search = tests(page).getByRole('search')
  await expect(search.getByRole('searchbox')).toBeFocused()
  await page.keyboard.type('begin')
  await expect(search.getByRole('status')).toHaveText('3 lines in 2 files')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  await expect(tests(page).locator('.cm-activeLine')).toContainText('m.log("Begin again")')
  await expect(editor(page)).toBeFocused()
  await search.getByRole('button', { name: /# begin here/ }).click()
  await expect(tests(page).locator('.cm-activeLine')).toContainText('# begin here')
  await search.getByRole('searchbox').fill('nothing like it')
  await expect(search.getByRole('status')).toHaveText('Nothing has “nothing like it”.')
  await search.getByRole('searchbox').press('Escape')
  await expect(files(page)).toHaveCount(3)
})

test('the settings of the suite', async ({ page }) => {
  const folder = await suite(page)
  await page.getByRole('banner').getByRole('button', { name: /^Suite: / }).click()
  await page.getByRole('menuitem', { name: 'Settings of the suite…' }).click()
  const dialog = page.getByRole('dialog', { name: 'Settings of the suite' })
  await dialog.getByRole('spinbutton', { name: 'Time for one test' }).fill('90')
  await dialog.getByRole('spinbutton', { name: 'Try again' }).fill('2')
  await dialog.getByRole('spinbutton', { name: 'Runs to keep' }).fill('0')
  await expect(dialog).toContainText('All of them are kept.')
  await page.keyboard.press('Enter')
  await expect(dialog).toHaveCount(0)
  expect(JSON.parse(readFileSync(join(folder, 'suite.json'), 'utf-8'))).toMatchObject({ timeout: 90, retries: 2, keep_runs: 0 })
})

test('an object that was not found can be fixed from where it failed', async ({ page }) => {
  await suite(page, undefined, { 'test_gone.py': testOf('m.click(\'{"type":"^NoSuchThing$"}\', timeout=0.2)') })
  await show(page, 'test_gone.py')
  await run(page).click()
  await expect(tests(page).getByRole('note').getByRole('button', { name: 'Fix this object…' })).toBeVisible()
  await expect(tests(page).getByRole('button', { name: 'Fix this object…' })).toHaveCount(2)
})
