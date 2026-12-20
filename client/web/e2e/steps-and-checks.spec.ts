import { existsSync } from 'node:fs'
import { join } from 'node:path'
import { expect, type Page, test } from '@playwright/test'
import { cleanUp, connect, open, panel, record, select, steps, suite, tab } from './helpers.ts'

// Editing a recording, choosing checks, and the entries of tables and trees. Each test has a suite of its own.
test.afterAll(cleanUp)

let folder = ''
test.beforeEach(async ({ page }) => {
  await open(page)
  await connect(page)
  folder = await suite(page)
  await page.request.post('/api/recorder/clear')
  await tab(page, 'Recorder').click()
  await expect(steps(page)).toHaveCount(0)
})

const recorder = (page: Page) => panel(page, 'Recorder')
const object = (page: Page) => panel(page, 'Selected object')
const lines = (page: Page) => steps(page).locator('.line')
const texts = (page: Page) => lines(page).allTextContents()

test('several steps are chosen, moved and removed, each as one change', async ({ page }) => {
  await record(page, 'Record', 5)
  const [name, age, role, news, plus] = await texts(page)
  await steps(page).nth(1).click()
  await steps(page).nth(2).click({ modifiers: ['Shift'] })
  await page.keyboard.press('Alt+ArrowUp')
  await expect(lines(page)).toHaveText([age, role, name, news, plus])
  await page.keyboard.press('Alt+ArrowDown')
  await page.keyboard.press('Alt+ArrowDown')
  await expect(lines(page)).toHaveText([name, news, age, role, plus])
  await page.keyboard.press('Control+z')
  await expect(lines(page)).toHaveText([name, age, role, news, plus])
  await expect(recorder(page).getByRole('textbox', { name: "The recording's script" })).toContainText(`${age}    ${role}`)

  // dragged below the last one
  await steps(page).nth(0).click({ modifiers: ['Control'] })
  await expect(steps(page).and(page.locator('[aria-selected=true]'))).toHaveCount(3)
  const [from, to] = [(await steps(page).nth(0).boundingBox())!, (await steps(page).nth(4).boundingBox())!]
  await page.mouse.move(from.x + 120, from.y + 10)
  await page.mouse.down()
  await page.mouse.move(to.x + 120, to.y + 4, { steps: 5 })
  await expect(recorder(page).locator('.step.gap')).toContainText('addButton')
  await page.mouse.move(to.x + 120, to.y + 22, { steps: 3 })
  await page.mouse.up()
  await expect(lines(page)).toHaveText([news, plus, name, age, role])
  await expect(steps(page).and(page.locator('[aria-selected=true]'))).toHaveCount(3)

  await page.keyboard.press('Delete')
  await expect(lines(page)).toHaveText([news, plus])
  await recorder(page).getByRole('button', { name: 'Undo: remove 3 steps' }).click()
  await expect(steps(page)).toHaveCount(5)

  await steps(page).nth(4).click({ button: 'right' })
  await page.getByRole('menuitem', { name: 'Move to the beginning' }).click()
  await expect(lines(page)).toHaveText([role, news, plus, name, age])
})

test('a step gets another argument and another object', async ({ page }) => {
  await record(page, 'Record', 5)
  await select(page, 'emailEdit')
  await steps(page).nth(0).click()
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: 'Change step 1' })
  await expect(dialog.getByRole('textbox', { name: 'Text' })).toBeFocused()
  await page.keyboard.press('Control+a')
  await page.keyboard.type('bob@example.org')
  await dialog.getByRole('radio', { name: /The selected object: emailEdit/ }).check()
  await dialog.getByRole('button', { name: 'Change' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(lines(page).nth(0)).toHaveText("m.setText(names.emailEdit, 'bob@example.org')")
  await page.keyboard.press('Control+z') // one change; the focus is in the list again
  await expect(lines(page).nth(0)).toHaveText("m.setText(names.nameEdit, 'Alice')")

  await steps(page).nth(1).dblclick()
  await page.getByRole('dialog').getByRole('textbox', { name: 'Value' }).fill('seven')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog').getByRole('alert')).toHaveText('This has to be a number.')
  await page.getByRole('dialog').getByRole('textbox', { name: 'Value' }).fill('7')
  await page.keyboard.press('Enter')
  await expect(lines(page).nth(1)).toHaveText('m.setValue(names.ageSpin, 7)')
})

test('a check is chosen before it is added, and holds in a replay', async ({ page }) => {
  await select(page, 'nameLabel')
  await object(page).getByRole('searchbox', { name: 'Filter properties by name' }).fill('text')
  await object(page).getByRole('button', { name: 'Compare text in another way…' }).click()
  const dialog = page.getByRole('dialog', { name: 'Check nameLabel' })
  await expect(dialog.getByRole('textbox', { name: 'text: expected' })).toHaveValue('Name')
  await dialog.getByRole('combobox', { name: 'text: how it is compared' }).selectOption('matches the pattern')
  await dialog.getByRole('textbox', { name: 'text: expected' }).fill('(')
  await dialog.getByRole('searchbox').fill('enab')
  await dialog.getByRole('checkbox', { name: 'enabled' }).check()
  await dialog.getByRole('button', { name: 'Add 2 checks' }).click()
  await expect(dialog.getByRole('alert')).toContainText('not a regular expression')
  await dialog.getByRole('textbox', { name: 'text: expected' }).fill('^N.me$')
  await page.keyboard.press('Enter')
  await expect(lines(page)).toHaveText(["m.checkProperty(names.nameLabel, 'text', '^N.me$', how='matches')", "m.checkProperty(names.nameLabel, 'enabled', True)"])

  const other = object(page).getByRole('button', { name: 'Other checks of this object' })
  for (const overwrite of [false, true]) {
    await other.click()
    await page.getByRole('menuitem', { name: /It looks like this/ }).click()
    const picture = page.getByRole('dialog', { name: 'Check how nameLabel looks' })
    await expect(picture.getByRole('img', { name: 'nameLabel as it looks now' })).toBeVisible()
    await picture.getByRole('textbox', { name: /Name of the picture/ }).fill('the label')
    await page.keyboard.press('Enter')
    if (overwrite) await page.getByRole('button', { name: 'Replace it' }).click()
    await expect(picture).toHaveCount(0)
  }
  await expect(lines(page).last()).toHaveText("m.checkPicture(names.nameLabel, 'the label')")
  expect(existsSync(join(folder, 'pictures', 'the label.png'))).toBe(true)
  await recorder(page).getByRole('button', { name: 'Replay' }).click()
  await expect(recorder(page).getByRole('status')).toContainText('The replay passed')
})

test('the entries of a table are followed and checked', async ({ page }) => {
  await record(page, 'Record', 5) // somebody is in the table after it
  await select(page, 'peopleTable')
  await object(page).getByRole('tab', { name: 'Entries' }).click()
  const alice = object(page).getByRole('gridcell', { name: 'Alice' }).first()
  await expect(alice).toBeVisible()
  const rows = object(page).getByRole('grid').locator('.row:not(.head)')
  const before = await rows.count()
  await object(page).getByRole('checkbox', { name: 'Follow' }).check()
  await recorder(page).getByRole('button', { name: 'Replay' }).click()
  await expect(rows).toHaveCount(before + 1)
  await expect(recorder(page).getByRole('status')).toContainText('The replay passed')
  await object(page).getByRole('checkbox', { name: 'Follow' }).uncheck()

  await steps(page).nth(4).click()
  await object(page).getByRole('gridcell', { name: 'Designer' }).last().click()
  await page.keyboard.press('F7')
  // There are several called Alice, so the row is told by its number.
  await expect(lines(page).nth(5)).toHaveText(`m.checkCell(names.peopleTable, ${before}, 'Role', 'Designer')`)
  await object(page).getByRole('button', { name: 'Name', exact: true }).click()
  await object(page).getByRole('button', { name: 'Role', exact: true }).click()
  await object(page).getByRole('button', { name: 'Check 2 columns' }).click()
  await expect(lines(page).nth(6)).toContainText("columns=['Name', 'Role'])")
})

test('a tree opens level by level', async ({ page }) => {
  await select(page, 'teamTree')
  await object(page).getByRole('tab', { name: 'Entries' }).click()
  const tree = object(page).getByRole('treegrid')
  await expect(tree.getByRole('gridcell', { name: 'Development' })).toBeVisible()
  await expect(tree.getByRole('gridcell', { name: 'Alan' })).toHaveCount(0)
  await tree.getByRole('gridcell', { name: 'Research/Design' }).click()
  await page.keyboard.press('ArrowRight')
  await expect(tree.getByRole('gridcell', { name: 'Alan' })).toBeVisible()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowRight')
  await object(page).getByRole('button', { name: 'Check cell' }).click()
  await expect(lines(page)).toHaveText(["m.checkCell(names.teamTree, 'Research\\\\/Design/Alan', 'Role', 'Designer')"])
  await recorder(page).getByRole('button', { name: 'Replay' }).click()
  await expect(recorder(page).getByRole('status')).toContainText('The replay passed')

  await select(page, 'addButton')
  await expect(object(page).getByRole('tab', { name: 'Entries' })).toHaveCount(0)
  await expect(object(page).getByRole('tab', { name: /Properties/ })).toHaveAttribute('aria-selected', 'true')
})
