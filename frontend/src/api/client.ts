import type {
  AnswerInput,
  AuthProfile,
  AuthSessionListResponse,
  ApiErrorDetail,
  Form,
  FormListResponse,
  FormUpdateRequest,
  FormVersionListResponse,
  PublishResponse,
  PublicForm,
  Question,
  Submission,
  SubmissionDetail,
  SubmissionListResponse,
  Summary,
} from './types'
import { reportClientError } from '../utils/clientErrorReporting'

const API = String(import.meta.env.VITE_API_URL ?? '/api/v1').replace(/\/$/, '')
const SLUG_PATTERN = /^[A-Za-z0-9_-]+$/

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
    public readonly details: ApiErrorDetail[] = [],
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

const wait = (milliseconds: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const timer = window.setTimeout(resolve, milliseconds)
    if (!signal) return
    if (signal.aborted) {
      window.clearTimeout(timer)
      reject(new DOMException('The operation was aborted.', 'AbortError'))
      return
    }
    signal.addEventListener(
      'abort',
      () => {
        window.clearTimeout(timer)
        reject(new DOMException('The operation was aborted.', 'AbortError'))
      },
      { once: true },
    )
  })

function errorDetails(value: unknown): ApiErrorDetail[] {
  if (!Array.isArray(value)) return []
  return value.filter((item): item is ApiErrorDetail => {
    if (!item || typeof item !== 'object') return false
    const candidate = item as Record<string, unknown>
    return typeof candidate.code === 'string'
  })
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  credentials: RequestCredentials = 'include',
  responseType: 'json' | 'blob' = 'json',
): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body != null && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  let response: Response
  try {
    response = await fetch(`${API}${path}`, {
      ...init,
      credentials,
      headers,
    })
  } catch (error) {
    if (!(error instanceof DOMException && error.name === 'AbortError')) {
      reportClientError('network_error', error)
    }
    throw error
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as {
      error?: { code?: unknown; message?: unknown; details?: unknown }
    } | null
    throw new ApiError(
      response.status,
      typeof body?.error?.code === 'string' ? body.error.code : 'request_failed',
      typeof body?.error?.message === 'string'
        ? body.error.message
        : 'Не удалось выполнить запрос',
      errorDetails(body?.error?.details),
    )
  }
  if (response.status === 204) return undefined as T
  if (responseType === 'blob') return response.blob() as Promise<T>
  return response.json() as Promise<T>
}

export function formatApiError(error: unknown): string {
  if (!(error instanceof ApiError)) {
    return error instanceof Error ? error.message : 'Не удалось выполнить запрос'
  }
  if (!error.details.length) return error.message
  const details = error.details
    .map(detail => (detail.path ? `${detail.path}: ${detail.code}` : detail.code))
    .join('; ')
  return `${error.message}: ${details}`
}

export function publicPathForSlug(slug: string | null): string | null {
  return slug && SLUG_PATTERN.test(slug) ? `/f/${encodeURIComponent(slug)}` : null
}

export function safePublicPath(path: string | null): string | null {
  if (!path) return null
  try {
    const url = new URL(path, window.location.origin)
    if (url.origin !== window.location.origin || url.search || url.hash) return null
    return /^\/f\/[A-Za-z0-9_-]+$/.test(url.pathname) ? url.pathname : null
  } catch {
    return null
  }
}

function updatePayload(form: Form, questions: Question[]): FormUpdateRequest {
  return {
    revision: form.revision,
    title: form.title,
    description: form.description,
    one_response_per_browser: form.one_response_per_browser,
    questions: questions.map(({ position: _position, ...question }) => question),
    flow: form.flow,
  }
}

export const api = {
  me: (signal?: AbortSignal) => request<AuthProfile>('/auth/me', { signal }),

  register: (username: string, password: string, displayName = '') =>
    request<AuthProfile>('/auth/register', {
      method: 'POST',
      body: JSON.stringify({ username, password, display_name: displayName }),
    }),

  login: (username: string, password: string) =>
    request<AuthProfile>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),

  logout: () => request<void>('/auth/logout', { method: 'POST' }),

  updateProfile: (username: string, displayName: string) =>
    request<AuthProfile>('/auth/profile', {
      method: 'PATCH',
      body: JSON.stringify({ username, display_name: displayName }),
    }),

  changePassword: (currentPassword: string, newPassword: string) =>
    request<AuthProfile>('/auth/password', {
      method: 'POST',
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
      }),
    }),

  sessions: (signal?: AbortSignal) =>
    request<AuthSessionListResponse>('/auth/sessions', { signal }),

  revokeSession: (sessionId: string) =>
    request<void>(`/auth/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' }),

  revokeAllSessions: () =>
    request<void>('/auth/sessions/revoke-all', { method: 'POST' }),

  listForms: ({
    limit = 20,
    offset = 0,
    archived,
    signal,
  }: { limit?: number; offset?: number; archived?: boolean; signal?: AbortSignal } = {}) =>
    request<FormListResponse>(
      `/forms?limit=${limit}&offset=${offset}${archived === undefined ? '' : `&archived=${archived}`}`,
      { signal },
    ),

  createForm: (title: string, description = '') =>
    request<Form>('/forms', {
      method: 'POST',
      body: JSON.stringify({ title, description }),
    }),

  getForm: async (id: string, signal?: AbortSignal) => {
    for (const delay of [0, 120, 300]) {
      if (delay) await wait(delay, signal)
      try {
        return await request<Form>(`/forms/${encodeURIComponent(id)}`, { signal })
      } catch (error) {
        if (
          !(error instanceof ApiError) ||
          error.status !== 404 ||
          delay === 300 ||
          signal?.aborted
        ) {
          throw error
        }
      }
    }
    throw new Error('Не удалось загрузить форму')
  },

  updateForm: (form: Form, questions: Question[]) =>
    request<Form>(`/forms/${encodeURIComponent(form.id)}`, {
      method: 'PUT',
      body: JSON.stringify(updatePayload(form, questions)),
    }),

  createVersionDraft: (id: string) =>
    request<Form>(`/forms/${encodeURIComponent(id)}/versions/draft`, { method: 'POST' }),

  updateVersion: (form: Form, versionId: string, questions: Question[]) =>
    request<Form>(
      `/forms/${encodeURIComponent(form.id)}/versions/${encodeURIComponent(versionId)}`,
      {
        method: 'PUT',
        body: JSON.stringify(updatePayload(form, questions)),
      },
    ),

  publish: (id: string, revision: number) =>
    request<PublishResponse>(`/forms/${encodeURIComponent(id)}/publish`, {
      method: 'POST',
      body: JSON.stringify({ revision }),
    }),

  publishVersion: (id: string, versionId: string, revision: number) =>
    request<PublishResponse>(
      `/forms/${encodeURIComponent(id)}/versions/${encodeURIComponent(versionId)}/publish`,
      {
        method: 'POST',
        body: JSON.stringify({ revision }),
      },
    ),

  versions: (id: string, signal?: AbortSignal) =>
    request<FormVersionListResponse>(`/forms/${encodeURIComponent(id)}/versions`, { signal }),

  setCollectionStatus: (id: string, status: 'open' | 'closed') =>
    request<Form>(`/forms/${encodeURIComponent(id)}/collection`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    }),

  closeCollection: (id: string) =>
    request<Form>(`/forms/${encodeURIComponent(id)}/close`, { method: 'POST' }),

  reopenCollection: (id: string) =>
    request<Form>(`/forms/${encodeURIComponent(id)}/reopen`, { method: 'POST' }),

  archiveForm: (id: string) =>
    request<Form>(`/forms/${encodeURIComponent(id)}/archive`, { method: 'POST' }),

  restoreForm: (id: string) =>
    request<Form>(`/forms/${encodeURIComponent(id)}/restore`, { method: 'POST' }),

  deleteForm: (id: string) =>
    request<void>(`/forms/${encodeURIComponent(id)}`, { method: 'DELETE' }),

  getPublicForm: (slug: string, signal?: AbortSignal) =>
    request<PublicForm>(`/public/forms/${encodeURIComponent(slug)}`, { signal }),

  submit: (
    slug: string,
    answers: AnswerInput[],
    idempotencyKey: string,
    respondentName?: string,
  ) =>
    request<{ id: string; submitted_at: string }>(
      `/public/forms/${encodeURIComponent(slug)}/submissions`,
      {
        method: 'POST',
        headers: { 'Idempotency-Key': idempotencyKey },
        body: JSON.stringify({
          respondent_name: respondentName?.trim() || undefined,
          answers,
        }),
      },
    ),

  summary: (id: string, versionId?: string, signal?: AbortSignal) =>
    request<Summary>(
      versionId
        ? `/forms/${encodeURIComponent(id)}/versions/${encodeURIComponent(versionId)}/results/summary`
        : `/forms/${encodeURIComponent(id)}/results/summary`,
      { signal },
    ),

  exportResults: (id: string, versionId?: string, signal?: AbortSignal) =>
    request<Blob>(
      versionId
        ? `/forms/${encodeURIComponent(id)}/versions/${encodeURIComponent(versionId)}/results/export.csv`
        : `/forms/${encodeURIComponent(id)}/results/export.csv`,
      { signal },
      'include',
      'blob',
    ),

  submissions: (
    id: string,
    {
      versionId,
      limit = 20,
      offset = 0,
      signal,
    }: { versionId?: string; limit?: number; offset?: number; signal?: AbortSignal } = {},
  ) =>
    request<SubmissionListResponse>(
      versionId
        ? `/forms/${encodeURIComponent(id)}/versions/${encodeURIComponent(versionId)}/submissions?limit=${limit}&offset=${offset}`
        : `/forms/${encodeURIComponent(id)}/submissions?limit=${limit}&offset=${offset}`,
      { signal },
    ),

  submission: (id: string, submissionId: string, versionId?: string, signal?: AbortSignal) =>
    request<SubmissionDetail>(
      versionId
        ? `/forms/${encodeURIComponent(id)}/versions/${encodeURIComponent(versionId)}/submissions/${encodeURIComponent(submissionId)}`
        : `/forms/${encodeURIComponent(id)}/submissions/${encodeURIComponent(submissionId)}`,
      { signal },
    ),
}
