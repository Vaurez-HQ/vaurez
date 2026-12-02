import { copyFileSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { defineConfig } from '@playwright/test'

// Browser tests for `vz edit`. Build the UI first: `npm --prefix ui run build`; this config builds
// nothing. It serves a fresh temp folder (nothing is written inside the repo) holding a copy of
// examples/mm1.vz.json. The folder goes in the environment so the test workers see the same one.
// ponytail: the temp folder is left for the OS to clear; remove it in a globalTeardown if they pile up
const repo = join(import.meta.dirname, '..')
if (!process.env.VZ_E2E_DIR) {
  process.env.VZ_E2E_DIR = mkdtempSync(join(tmpdir(), 'vz-e2e-'))
  copyFileSync(join(repo, 'examples/mm1.vz.json'), join(process.env.VZ_E2E_DIR, 'mm1.vz.json'))
}
const PORT = 8790

export default defineConfig({
  testDir: 'e2e',
  // ponytail: one worker, since the server runs one model at a time; more workers if the suite gets slow
  workers: 1,
  retries: 0,
  use: { baseURL: `http://127.0.0.1:${PORT}`, browserName: 'chromium', actionTimeout: 10_000 },
  webServer: {
    command: `uv run vz edit "${process.env.VZ_E2E_DIR}" --port ${PORT}`,
    cwd: repo,
    url: `http://127.0.0.1:${PORT}/api/files`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
})
