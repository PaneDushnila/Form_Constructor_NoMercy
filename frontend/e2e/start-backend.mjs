import { spawn, spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, rmSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const frontendRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const backendRoot = resolve(frontendRoot, '../backend')
const interpreterSuffix = process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python'
const python = process.env.E2E_PYTHON || [
  join(backendRoot, '.venv', interpreterSuffix),
  resolve(backendRoot, '../.venv', interpreterSuffix),
].find(existsSync) || 'python'

const dataRoot = join(frontendRoot, '.e2e-data')
mkdirSync(dataRoot, { recursive: true })
const database = join(dataRoot, 'test.db')
const env = {
  ...process.env,
  DATABASE_URL: `sqlite:///${database.replaceAll('\\', '/')}`,
  APP_ENV: 'development',
  APP_ORIGINS: process.env.E2E_FRONTEND_URL ?? 'http://127.0.0.1:4174',
  COOKIE_SECURE: 'false',
}

// Only remove the database created by this run, never the developer's app.db.
function cleanup() {
  try {
    for (const suffix of ['', '-wal', '-shm']) rmSync(database + suffix, { force: true })
  } catch {
    // On Windows a forced process-tree shutdown may leave this ignored test database.
  }
}

// Forced process-tree shutdown on Windows can skip cleanup. Start each run fresh.
cleanup()

const migration = spawnSync(python, ['-m', 'alembic', 'upgrade', 'head'], {
  cwd: backendRoot, env, stdio: 'inherit', windowsHide: true,
})
if (migration.error || migration.status !== 0) {
  console.error('Cannot prepare the test database. Install backend requirements or set E2E_PYTHON.', migration.error?.message ?? '')
  cleanup()
  process.exit(migration.status || 1)
}

const server = spawn(python, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8001', '--no-access-log'], {
  cwd: backendRoot, env, stdio: 'inherit', windowsHide: true,
})
let stopping = false
for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => {
    stopping = true
    server.kill(signal)
  })
}
server.on('error', error => {
  console.error(error.message)
  cleanup()
  process.exitCode = 1
})
server.on('exit', code => {
  cleanup()
  process.exitCode = stopping ? 0 : code ?? 1
})
