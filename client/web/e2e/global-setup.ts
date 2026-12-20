import { existsSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'

const WEB = join(import.meta.dirname, '..')
const DIST = join(WEB, '..', 'packages', 'specter-app', 'src', 'specter_app', 'web_dist', 'index.html')

/** The newest modification time under `path` (a file or a folder). */
function newest(path: string): number {
  const info = statSync(path)
  if (!info.isDirectory()) return info.mtimeMs
  return Math.max(info.mtimeMs, ...readdirSync(path).map((name) => newest(join(path, name))))
}

/**
 * The app serves whatever `web_dist` holds, so a stale or missing build would test something other than the source.
 * Fail with the command that fixes it rather than build here: the app (the web server of this run) is already up by
 * now, and it only serves `web_dist` if the folder existed when it started.
 */
export default function globalSetup() {
  const sources = ['src', 'public', 'index.html', 'vite.config.ts', 'svelte.config.js'].map((name) => join(WEB, name))
  const built = existsSync(DIST) ? statSync(DIST).mtimeMs : 0
  if (built === 0 || sources.some((source) => existsSync(source) && newest(source) > built)) {
    throw new Error(
      'The web build is missing or older than web/src. Run `npm --prefix web run build` first, then the end-to-end tests again.',
    )
  }
}
