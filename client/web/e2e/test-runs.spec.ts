import { readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { expect, type Page, test } from '@playwright/test'
import { cleanUp, connect, open, panel, show, tests } from './helpers.ts'
import { earlier, suiteWithResults } from './runs.ts'

// The results of the tests: their history, their steps in time, their pictures, and running them again.
test.afterAll(cleanUp)

let folder = ''
test.beforeEach(async ({ page }) => {
  await open(page)
  await connect(page)
  folder = await suiteWithResults(page)
})

const banner = (page: Page) => page.getByRole('banner')
const results = (page: Page) => panel(page, 'Results')
const row = (page: Page, name: string) => results(page).locator(`#result-${name}`)
const runs = (page: Page) => results(page).getByRole('list', { name: 'Runs' }).getByRole('button')
const picture = (page: Page) => page.getByRole('dialog').getByRole('img', { name: /^The application/ })

/** Start these tests without the page, and wait until it shows their results. */
async function run(page: Page, tests: string[], options: Record<string, unknown> = {}): Promise<string> {
  const answer = await page.request.post('/api/suite/run', { data: { tests, ...options } })
  expect(answer.ok(), await answer.text()).toBe(true)
  await page.getByRole('tab', { name: /^Results/ }).click()
  await ended(page)
  return ((await answer.json()) as { id: string }).id
}
const ended = (page: Page) => expect(results(page).getByText(/ s, with /)).toBeVisible({ timeout: 40_000 })

test('the last runs of a test, and the way to them', async ({ page }) => {
  earlier(folder, { test_people: 'PFPPP', test_save: 'PPEEE' })
  await run(page, ['test_people', 'test_save'])
  await expect(row(page, 'test_people')).toContainText('Unsteady. It passed in 4 of the last 6 runs.')
  await expect(row(page, 'test_save')).toContainText('Failed 4 times in a row')
  const marks = row(page, 'test_people').getByRole('toolbar').getByRole('button')
  await expect(marks).toHaveCount(6)
  await marks.last().focus()
  await page.keyboard.press('ArrowLeft')
  await expect(marks.nth(4)).toHaveAccessibleName(/^Passed, /)
  await page.keyboard.press('Enter')
  await expect(runs(page).nth(1)).toHaveAttribute('aria-current', 'true')
  await expect(row(page, 'test_people').getByRole('button', { name: 'test_people', exact: true })).toHaveAttribute('aria-expanded', 'true')
  await expect(row(page, 'test_people')).not.toContainText('Unsteady') // it was not, then
  await expect(marks.nth(4)).toBeFocused()
})

test('a test step by step, with a picture for every step', async ({ page }) => {
  await run(page, ['test_people'], { trace: true })
  await results(page).getByRole('button', { name: 'Timeline of test_people' }).click()
  const dialog = page.getByRole('dialog', { name: 'Timeline of test_people' })
  const chosen = dialog.getByRole('option', { selected: true })
  await expect(chosen).toContainText("statusLabel.text is not 'Added Bob'")
  await expect(dialog.getByRole('listbox')).toBeFocused()
  await expect(dialog.getByText('Added Grace')).toBeVisible()
  const last = await picture(page).getAttribute('src')
  await page.keyboard.press('ArrowUp')
  await expect(chosen).toContainText('click addButton')
  await page.keyboard.press('ArrowUp')
  await expect(chosen).toContainText('setValue ageSpin')
  const after = await picture(page).getAttribute('src')
  expect(after).not.toBe(last)
  await page.keyboard.press('ArrowLeft')
  await expect(picture(page)).toHaveAccessibleName(/^The application before/)
  await expect(picture(page)).not.toHaveAttribute('src', after!)
  await page.keyboard.press('Home')
  await expect(chosen).toContainText('Add people')
  await page.keyboard.press('F8') // nothing behind the dialog hears the keys
  await expect(banner(page).getByRole('button', { name: 'Record', exact: true })).toBeVisible()
  await picture(page).or(dialog.getByText('No picture')).first().waitFor()
  await page.keyboard.press('End')
  await picture(page).click()
  await expect(page.getByRole('dialog', { name: 'All of them were tried' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(dialog).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
})

test('without pictures of the steps, a run with them is one click away', async ({ page }) => {
  await run(page, ['test_save'])
  await results(page).getByRole('button', { name: 'Timeline of test_save' }).click()
  const dialog = page.getByRole('dialog', { name: 'Timeline of test_save' })
  await expect(dialog.getByRole('button', { name: 'Fix this object…' })).toBeVisible()
  await page.keyboard.press('Home')
  await expect(dialog.getByText('Only failures have a picture in this run.')).toBeVisible()
  await dialog.getByRole('button', { name: 'Run it again with pictures' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(runs(page)).toHaveCount(2)
  await ended(page)
  await results(page).getByRole('button', { name: 'Timeline of test_save' }).click()
  await page.keyboard.press('Home')
  await expect(picture(page)).toBeVisible()
})

test('a picture is taken as the new one, and compared with the next', async ({ page }) => {
  await run(page, ['test_picture'])
  const article = row(page, 'test_picture')
  const file = join(folder, 'pictures', 'the form (empty).png')
  await article.getByRole('button', { name: 'Take this picture…' }).first().click()
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click()
  expect(() => statSync(file)).toThrow()
  await article.getByRole('button', { name: 'Take this picture…' }).first().click()
  await page.getByRole('dialog').getByRole('button', { name: 'Take it' }).click()
  await expect(article.getByText('This is the picture to compare with now.')).toBeVisible()
  const before = readFileSync(file)

  const text = ((await (await page.request.get('/api/suite/files/test_picture.py')).json()) as { text: string }).text
  await page.request.put('/api/suite/files/test_picture.py', { data: { text: text.replace('"Alice"', '"Roberta"') } })
  await article.getByRole('button', { name: 'Run test_picture again' }).last().click()
  await expect(runs(page)).toHaveCount(2)
  await ended(page)
  await expect(article.getByRole('img', { name: /the form/ })).toHaveCount(3)
  await article.getByRole('img', { name: /^Picture, now: the form/ }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('img')).toHaveCount(3)
  for (const width of [1024, 1025, 1026, 1440]) {
    await page.setViewportSize({ width, height: 900 })
    // nothing of the last picture is cut off
    await expect.poll(() => dialog.locator('.room').evaluate((room) => room.scrollWidth - room.clientWidth)).toBe(0)
  }
  await dialog.getByRole('button', { name: 'One over the other' }).click()
  const line = dialog.getByRole('slider', { name: /^Line between/ })
  await line.focus()
  await page.keyboard.press('Home')
  await expect(line).toHaveValue('0')
  const old = (await dialog.getByRole('img', { name: /^Expected/ }).boundingBox())!
  const now = (await dialog.getByRole('img', { name: /^Now/ }).boundingBox())!
  expect(now).toEqual(old) // one exactly over the other
  await dialog.getByRole('button', { name: 'Take the new picture…' }).click()
  await page.getByRole('button', { name: 'Replace it' }).click()
  await expect(dialog).toHaveCount(0)
  expect(readFileSync(file).equals(before)).toBe(false)
  await page.getByRole('button', { name: 'Run it again', exact: true }).click()
  await expect(runs(page)).toHaveCount(3)
  await ended(page)
})

test('what to run, and how, is chosen at Run and stays visible', async ({ page }) => {
  await run(page, ['test_save', 'test_printer'])
  await expect(row(page, 'test_save').getByRole('button', { name: 'What the application printed' })).toBeVisible()
  await row(page, 'test_save').getByRole('button', { name: 'What the application printed' }).click()
  await expect(row(page, 'test_save')).toContainText('Hello from the form')
  await results(page).getByText(/^Skipped/).first().click()
  await expect(row(page, 'test_printer')).toContainText('needs a printer')
  await results(page).getByRole('button', { name: 'Before and after the tests' }).click()
  await expect(results(page)).toContainText('The database is filled')

  const choose = banner(page).getByRole('button', { name: /^Which tests to run/ })
  await choose.click()
  await page.getByRole('menuitemcheckbox', { name: /^A picture for every step/ }).click()
  await page.getByRole('menuitemradio', { name: 'Once', exact: true }).click()
  await expect(choose).toHaveAccessibleName(/On: A picture for every step, Failed tests are tried again once$/)
  await page.getByRole('menuitem', { name: /^people 1 test/ }).click()
  await expect(runs(page)).toHaveCount(2)
  await ended(page)
  await expect(results(page).getByRole('article')).toHaveCount(1)
  await expect(row(page, 'test_people').getByRole('button', { name: 'Attempt 1, 1 problem' })).toBeVisible()
  await expect(runs(page).first().getByRole('img', { name: 'with a picture for every step' })).toBeVisible()
  for (const choice of ['A picture for every step', 'Failed tests are tried again once']) {
    await results(page).getByRole('button', { name: `Turn off: ${choice}` }).click()
  }
  await expect(choose).toHaveAccessibleName('Which tests to run, and how')
})

test('the reports, and a run that was cut off', async ({ page }) => {
  const id = await run(page, ['test_save'])
  for (const [item, ending, begin] of [['As a page', 'html', '<!DOCTYPE html>'], ['As JUnit XML', 'xml', '<?xml']]) {
    await results(page).getByRole('button', { name: 'Report of this run' }).click()
    const download = page.waitForEvent('download')
    await page.getByRole('menuitem', { name: item }).click()
    const file = await download
    expect(file.suggestedFilename()).toBe(`${id}.${ending}`)
    expect(readFileSync(await file.path(), 'utf8')).toMatch(new RegExp(`^${begin.replace('?', '\\?')}`))
  }
  earlier(folder, { test_people: 'S', test_save: 'P' }, 'interrupted')
  await page.reload()
  await page.getByRole('tab', { name: /^Results/ }).click()
  await runs(page).last().click()
  await expect(results(page).getByText('This run was cut off')).toBeVisible()
  await results(page).getByRole('button', { name: 'Run 1 test now' }).click()
  await expect(runs(page)).toHaveCount(3)
  await ended(page)
  await expect(results(page).getByRole('article')).toHaveCount(1)
})

test('an object that was not found is fixed, and the test runs again', async ({ page }) => {
  const dialog = page.getByRole('dialog', { name: 'Fix saveButton' })
  const other = async (name: string) => {
    await dialog.getByRole('textbox', { name: 'Object name is' }).fill(name)
    await expect(dialog.getByRole('status')).toContainText('Finds exactly one object.')
  }
  // from the results: first the repair, then the test
  await run(page, ['test_save'])
  await results(page).getByRole('button', { name: 'Timeline of test_save' }).click()
  await page.getByRole('dialog', { name: 'Timeline of test_save' }).getByRole('button', { name: 'Fix this object…' }).click()
  await other('clearButton')
  await dialog.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(dialog).toHaveCount(0)
  await expect(page.getByRole('dialog', { name: 'Timeline of test_save' })).toContainText('The object map has changed.') // one stays where one was
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(row(page, 'test_save')).toContainText('The object map has changed.')
  await row(page, 'test_save').locator('.fix').getByRole('button', { name: 'Run test_save again' }).click()
  await expect(runs(page)).toHaveCount(2)
  await ended(page)
  await expect(row(page, 'test_save')).toContainText('Passed')

  // from the editor: both at once
  await page.request.put('/api/suite/names/saveButton', { data: { query: '{"properties":{"objectName":"saveButton"},"type":"^QPushButton$"}' } })
  await show(page, 'test_save.py')
  await tests(page).getByRole('button', { name: 'Run', exact: true }).click()
  await expect(tests(page).getByRole('status').first()).toContainText('saveButton was not found')
  await tests(page).locator('.panel-bar').getByRole('button', { name: 'Fix this object…' }).click()
  await other('clearButton')
  await dialog.getByRole('button', { name: 'Save and run again' }).click()
  await expect(tests(page).getByRole('status').first()).toContainText('Passed')
})
