import { defineConfig, devices } from '@playwright/test'

const frontendURL = 'http://127.0.0.1:4174'
const backendURL = 'http://127.0.0.1:8001'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  // A single worker keeps the real API's per-IP rate limits meaningful.
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  timeout: 30_000,
  expect: { timeout: 10_000 },
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: frontendURL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      name: 'Test API',
      command: 'node e2e/start-backend.mjs',
      url: `${backendURL}/healthz`,
      reuseExistingServer: false,
      timeout: 60_000,
      gracefulShutdown: { signal: 'SIGTERM', timeout: 5_000 },
      env: { E2E_FRONTEND_URL: frontendURL },
    },
    {
      name: 'Test frontend',
      command: 'npm run build && npm run preview -- --host 127.0.0.1 --port 4174 --strictPort',
      url: frontendURL,
      reuseExistingServer: false,
      timeout: 90_000,
      env: { VITE_API_URL: '/api/v1', E2E_API_TARGET: backendURL },
    },
  ],
})
