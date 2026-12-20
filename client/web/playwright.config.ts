import { existsSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { defineConfig } from '@playwright/test'
import { PORT, PYTHON as VENV_PYTHON, TOKEN } from './e2e/settings.ts'

const WEB = import.meta.dirname
const ROOT = join(WEB, '..')

// The interpreter itself when it is there: Playwright stops the server with a signal, and `uv run` in front would end first
// and cut the clean shutdown short (a fake application left behind).
const PYTHON = existsSync(VENV_PYTHON) ? `"${VENV_PYTHON}"` : 'uv run python'

// The real Specter over the fake application (SPECTER_FAKE=1), with a home folder of its own. Build the page first:
// `npm run build` (the global setup says so when the build is missing or old), then `npm run e2e`.
export default defineConfig({
  testDir: join(WEB, 'e2e'),
  testMatch: '**/*.spec.ts',
  testIgnore: '**/screens.spec.ts', // run on its own: `npm run screens`
  globalSetup: join(WEB, 'e2e', 'global-setup.ts'),
  workers: 1, // the specs share one server, and so one application and one suite
  fullyParallel: false,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  reporter: [['list']],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    browserName: 'chromium',
    viewport: { width: 1440, height: 900 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  outputDir: join(tmpdir(), 'specter-e2e-results'),
  webServer: {
    command: `${PYTHON} -m specter_app --serve-only --port ${PORT}`,
    cwd: ROOT,
    env: { SPECTER_FAKE: '1', SPECTER_SERVE_TOKEN: TOKEN }, // the token is honoured only with both
    url: `http://127.0.0.1:${PORT}/?token=${TOKEN}`,
    reuseExistingServer: false,
    gracefulShutdown: { signal: 'SIGTERM', timeout: 15_000 },
    timeout: 60_000,
    stderr: 'pipe',
  },
})
