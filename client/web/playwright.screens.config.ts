import { tmpdir } from 'node:os'
import { join } from 'node:path'
import base from './playwright.config.ts'

// Pictures of the app in both themes, into the folder SPECTER_SCREENS (default: `specter-screens` in the temporary
// folder). With another SPECTER_E2E_PORT it can run beside the tests.
export default {
  ...base,
  testIgnore: [],
  testMatch: '**/screens.spec.ts',
  timeout: 120_000,
  outputDir: join(tmpdir(), 'specter-screens-results'),
}
