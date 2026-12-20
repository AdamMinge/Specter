import { join } from 'node:path'

// The server of the end-to-end tests: only for them, on this computer, with the fake application.
export const PORT = Number(process.env.SPECTER_E2E_PORT ?? 8793)
export const TOKEN = 'specter-end-to-end'

// The interpreter that scripts/check.py runs with, else the workspace's own, which `uv sync` makes.
export const PYTHON =
  process.env.SPECTER_E2E_PYTHON ??
  join(import.meta.dirname, '..', '..', '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
