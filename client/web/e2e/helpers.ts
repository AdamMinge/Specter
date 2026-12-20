import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, type Page } from '@playwright/test'
import { TOKEN } from './settings.ts'

export async function open(page: Page): Promise<void> {
  await page.goto(`/?token=${TOKEN}`)
  await expect(page.getByRole('banner').getByText('Specter', { exact: true })).toBeVisible()
}

/** Start the fake application, which the dialog proposes, unless it runs already. */
export async function connect(page: Page): Promise<void> {
  const banner = page.getByRole('banner')
  const application = banner.getByRole('button', { name: /^Application: / })
  const start = banner.getByRole('button', { name: 'Connect…' })
  await expect(application.or(start)).toBeVisible()
  if (await start.isVisible()) {
    await start.click()
    await page.getByRole('dialog').getByRole('button', { name: 'Start', exact: true }).click()
  }
  await expect(application).toBeVisible()
  await expect(page.getByRole('treeitem', { name: /personForm/ })).toBeVisible()
}

export const panel = (page: Page, name: string) => page.getByRole('region', { name, exact: true })
export const tab = (page: Page, name: string) =>
  page.getByRole('tablist', { name: 'Panels' }).getByRole('tab', { name: new RegExp(`^${name}`) })

/** Find an object by its name and select it. */
export async function select(page: Page, name: string): Promise<void> {
  const tree = panel(page, 'Objects')
  await tree.getByRole('searchbox').fill(name)
  await tree.getByRole('treeitem', { name }).first().click()
  await expect(panel(page, 'Selected object').getByRole('heading', { name })).toBeVisible()
  await tree.getByRole('searchbox').fill('')
}

const NAMES = `nameEdit = '{"properties":{"objectName":"nameEdit"},"type":"^QLineEdit$"}'
addButton = '{"properties":{"objectName":"addButton"},"type":"^QPushButton$"}'
`
/** A test with these lines in its main. */
export const testOf = (...lines: string[]) => `from specter import ScriptModule
import names


def main(m: ScriptModule):
${lines.map((line) => `    ${line}`).join('\n')}


if __name__ == "__main__":
    from specter import run

    run(main)
`

const folders: string[] = []
/** Open a new suite with a test_one.py, and the files that are named here. */
export async function suite(page: Page, names = NAMES, files: Record<string, string> = {}): Promise<string> {
  const folder = mkdtempSync(join(tmpdir(), 'e2e-suite-'))
  folders.push(folder)
  const all = { 'names.py': names, 'test_one.py': testOf('m.log("begin")', 'm.checkExists(names.addButton)'), ...files }
  for (const [name, text] of Object.entries(all)) writeFileSync(join(folder, name), text)
  const answer = await page.request.post('/api/suite/open', { data: { path: folder, create: true, anyway: true } })
  expect(answer.ok(), await answer.text()).toBe(true)
  await expect(page.getByRole('banner').getByRole('button', { name: `Suite: ${folder}` })).toBeVisible()
  return folder
}
export const cleanUp = () => folders.forEach((folder) => rmSync(folder, { recursive: true, force: true }))

export const tests = (page: Page) => panel(page, 'Tests')
export const editor = (page: Page) => tests(page).getByRole('textbox', { name: 'Editor' })
export const steps = (page: Page) => panel(page, 'Recorder').getByRole('option')
/** Open a file of the suite in the editor. */
export async function show(page: Page, file: string): Promise<void> {
  await tab(page, 'Tests').click()
  await tests(page).getByRole('button', { name: file, exact: true }).click()
}

/** Record what the fake user does (five steps), with the button of this name, until there are `count` steps. */
export async function record(page: Page, button: string, count: number) {
  await tab(page, 'Recorder').click()
  const recorder = panel(page, 'Recorder')
  await recorder.getByRole('button', { name: button, exact: true }).click()
  const replace = page.getByRole('button', { name: 'Replace it' })
  const begun = recorder.getByText('Recording. Use the application')
  await replace.or(begun).first().waitFor()
  if (await replace.isVisible()) await replace.click()
  // Only now are the steps those of this recording: an earlier one may have had as many.
  await expect(begun).toBeVisible()
  await expect(steps(page)).toHaveCount(count)
  await recorder.getByRole('button', { name: 'Stop', exact: true }).click()
  await expect(recorder.getByRole('button', { name: 'Continue' })).toBeVisible()
}
