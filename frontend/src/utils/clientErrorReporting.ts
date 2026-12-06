type ClientErrorKind = 'runtime_error' | 'unhandled_rejection' | 'network_error'
type ClientArea = 'forms' | 'editor' | 'public' | 'results' | 'auth' | 'profile' | 'other'

const API = String(import.meta.env.VITE_API_URL ?? '/api/v1').replace(/\/$/, '')
const errorNames = new Set([
  'Error', 'TypeError', 'RangeError', 'ReferenceError', 'SyntaxError',
  'URIError', 'AggregateError', 'DOMException', 'ApiError',
])
let sent = 0

function currentArea(): ClientArea {
  const path = window.location.pathname
  if (path.startsWith('/f/')) return 'public'
  if (/^\/forms\/[^/]+\/edit$/.test(path)) return 'editor'
  if (path.includes('/results')) return 'results'
  if (path === '/login' || path === '/register') return 'auth'
  if (path === '/profile') return 'profile'
  if (path.startsWith('/forms')) return 'forms'
  return 'other'
}

function safeErrorName(reason: unknown): string {
  const name = reason instanceof Error ? reason.name : ''
  return errorNames.has(name) ? name : 'Other'
}

export function reportClientError(kind: ClientErrorKind, reason: unknown): void {
  if (sent >= 10) return
  sent += 1
  void fetch(`${API}/telemetry/client-errors`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'omit',
    keepalive: true,
    body: JSON.stringify({ kind, area: currentArea(), name: safeErrorName(reason) }),
  }).catch(() => {
    // Telemetry must not interrupt the form when the API is unavailable.
  })
}

export function installClientErrorReporting(): void {
  window.addEventListener('error', event => reportClientError('runtime_error', event.error))
  window.addEventListener('unhandledrejection', event => reportClientError('unhandled_rejection', event.reason))
}
