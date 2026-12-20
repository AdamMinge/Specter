// A suite with results: tests that fail in every way there is, and runs from before.
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Page } from '@playwright/test'
import { suite, testOf } from './helpers.ts'
import { PYTHON } from './settings.ts'

const NAMES = `nameEdit = '{"properties":{"objectName":"nameEdit"},"type":"^QLineEdit$"}'
ageSpin = '{"properties":{"objectName":"ageSpin"},"type":"^QSpinBox$"}'
addButton = '{"properties":{"objectName":"addButton"},"type":"^QPushButton$"}'
saveButton = '{"properties":{"objectName":"saveButton"},"type":"^QPushButton$"}'
statusLabel = '{"properties":{"objectName":"statusLabel"},"type":"^QLabel$"}'
personForm = '{"properties":{"objectName":"personForm"},"type":"^QMainWindow$"}'
`
const FILES = {
  'test_people.py': `TAGS = ["smoke", "people"]\n${testOf(
    'm.section("Add people")',
    'for name, age in (("Alice", 42), ("Bob", 7), ("Grace", 85)):',
    '    with m.case(name):',
    '        m.setText(names.nameEdit, name)',
    '        m.setValue(names.ageSpin, age)',
    '        m.click(names.addButton)',
    '        m.checkProperty(names.statusLabel, "text", "Added Bob" if name == "Grace" else f"Added {name}", timeout=0.3)',
    'm.log("All of them were tried")',
  )}`,
  'test_picture.py': `TAGS = ["smoke"]\n${testOf(
    'm.setText(names.nameEdit, "Alice")',
    'm.checkPicture(names.personForm, "the form (empty)", timeout=0)',
    'm.checkPicture(names.addButton, "add button", timeout=0)',
  )}`,
  'test_save.py': testOf('m.setText(names.nameEdit, "Alice")', 'm.click(names.saveButton, timeout=0.3)'),
  'test_printer.py': `SKIP = "needs a printer"\nTAGS = ["slow"]\n${testOf('m.log("never")')}`,
  'hooks.py': 'def before_suite():\n    print("The database is filled")\n',
}

export interface Before {
  /** Of every test: one letter for every run, the newest last. P passed, F failed, E error, L passed at attempt 2, Z passed
   *  slowly, K skipped, S stopped. */
  [test: string]: string
}
const OUTCOMES: Record<string, string> = { P: 'passed', F: 'failed', E: 'error', L: 'passed', Z: 'passed', K: 'skipped', S: 'stopped' }

/** Write the summaries of earlier runs into the suite, one a day. */
export function earlier(folder: string, before: Before, state = 'finished'): void {
  const count = Math.max(...Object.values(before).map((runs) => runs.length))
  for (let i = 0; i < count; i++) {
    const started = new Date(Date.UTC(2026, 10, 1 + i, 9, 30))
    const run = started.toISOString().slice(0, 19).replaceAll(':', '-')
    const tests = Object.entries(before).map(([name, runs]) => ({
      name, outcome: OUTCOMES[runs[i]], message: '', file: '', line: 0, started: started.getTime() / 1000, duration: runs[i] === 'Z' ? 4.2 : 0.3, checks: 1,
      attempts: runs[i] === 'L' ? 2 : 1, tags: [], notes: [], output: '',
    }))
    mkdirSync(join(folder, 'results', run), { recursive: true })
    const summary = { id: run, suite: 'people', started: started.getTime() / 1000, state, finished: started.getTime() / 1000 + 4, app: 'python', tests, trace: false, message: '' }
    writeFileSync(join(folder, 'results', run, 'summary.json'), JSON.stringify(summary))
  }
}

/** Open the suite with these tests, and an application that is started for them and says hello. */
export async function suiteWithResults(page: Page): Promise<string> {
  const folder = await suite(page, NAMES, FILES)
  const app = { path: PYTHON, args: '-m specter_fake --say "Hello from the form"', subprocess: '', folder: '', environment: {}, start_timeout: 30, close_timeout: 5, restart: true }
  const answer = await page.request.put('/api/suite/app', { data: app })
  if (!answer.ok()) throw new Error(await answer.text())
  return folder
}
