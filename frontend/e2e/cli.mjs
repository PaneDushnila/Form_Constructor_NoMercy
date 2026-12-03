import { spawn } from 'node:child_process'
import { rmSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const frontendRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const require = createRequire(import.meta.url)
const child = spawn(process.execPath, [require.resolve('@playwright/test/cli'), ...process.argv.slice(2)], {
  cwd: frontendRoot,
  stdio: 'inherit',
  windowsHide: true,
  env: {
    ...process.env,
    PLAYWRIGHT_BROWSERS_PATH: process.env.PLAYWRIGHT_BROWSERS_PATH ?? resolve(frontendRoot, '.playwright-browsers'),
  },
})
child.on('error', error => {
  console.error(error.message)
  process.exitCode = 1
})
child.on('exit', code => {
  if (process.argv[2] === 'test') {
    const database = resolve(frontendRoot, '.e2e-data', 'test.db')
    for (const suffix of ['', '-wal', '-shm']) {
      try { rmSync(database + suffix, { force: true }) } catch { /* A crashed server may still hold the file. */ }
    }
  }
  process.exitCode = code ?? 1
})
