import type { Form, FormListItem, PublicForm, Submission, SubmissionDetail, Summary, Question } from './types'

const API = import.meta.env.VITE_API_URL ?? '/api/v1'
export class ApiError extends Error { constructor(public status: number, public code: string, message: string) { super(message) } }
const wait = (milliseconds: number) => new Promise(resolve => setTimeout(resolve, milliseconds))
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, { ...init, credentials: 'include', headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) } })
  if (!response.ok) { const body = await response.json().catch(() => null); throw new ApiError(response.status, body?.error?.code ?? 'request_failed', body?.error?.message ?? 'Не удалось выполнить запрос') }
  return response.json() as Promise<T>
}
export const api = {
  listForms: () => request<{ items: FormListItem[]; total: number }>('/forms'),
  createForm: (title: string, description = '') => request<Form>('/forms', { method: 'POST', body: JSON.stringify({ title, description }) }),
  getForm: async (id: string) => {
    // The create endpoint commits its SQLite transaction while the response
    // is being finalized. Retry the immediate detail request to avoid showing
    // a false 404 during the create -> editor navigation.
    for (const delay of [0, 120, 300]) {
      if (delay) await wait(delay)
      try { return await request<Form>(`/forms/${id}`) } catch (error) {
        if (!(error instanceof ApiError) || error.status !== 404 || delay === 300) throw error
      }
    }
    throw new Error('Не удалось загрузить форму')
  },
  updateForm: (form: Form, questions: Question[]) => request<Form>(`/forms/${form.id}`, { method: 'PUT', body: JSON.stringify({ revision: form.revision, title: form.title, description: form.description, questions: questions.map(({ position, ...question }) => question) }) }),
  publish: (id: string, revision: number) => request<{ slug: string; public_path: string; revision: number; published_at: string }>(`/forms/${id}/publish`, { method: 'POST', body: JSON.stringify({ revision }) }),
  getPublicForm: (slug: string) => request<PublicForm>(`/public/forms/${slug}`),
  submit: (slug: string, answers: unknown[]) => request<{ id: string; submitted_at: string }>(`/public/forms/${slug}/submissions`, { method: 'POST', headers: { 'Idempotency-Key': crypto.randomUUID() + crypto.randomUUID() }, body: JSON.stringify({ answers }) }),
  summary: (id: string) => request<Summary>(`/forms/${id}/results/summary`),
  submissions: (id: string) => request<{ items: Submission[]; total: number }>(`/forms/${id}/submissions`),
  submission: (id: string, submissionId: string) => request<SubmissionDetail>(`/forms/${id}/submissions/${submissionId}`),
}
