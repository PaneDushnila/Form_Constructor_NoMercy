import { randomUUID } from 'node:crypto'
import { Buffer } from 'node:buffer'
import { test as base, expect, type APIRequestContext, type APIResponse } from '@playwright/test'
import type { AnswerInput, AuthProfile, Form, FormFlow, FormVersionListResponse, QuestionInput, SubmissionDetail, SubmissionListResponse } from '../src/api/types.ts'

export function allQuestionTypes(): QuestionInput[] {
  return [
    { id: randomUUID(), type: 'text', title: 'Комментарий', required: true, options: [], rating_min: null, rating_max: null },
    { id: randomUUID(), type: 'single_choice', title: 'Один вариант', required: true, options: [{ id: randomUUID(), label: 'Да' }, { id: randomUUID(), label: 'Нет' }], rating_min: null, rating_max: null },
    { id: randomUUID(), type: 'multiple_choice', title: 'Несколько вариантов', required: true, options: [{ id: randomUUID(), label: 'Поиск' }, { id: randomUUID(), label: 'Экспорт' }], rating_min: null, rating_max: null },
    { id: randomUUID(), type: 'rating', title: 'Оценка', required: true, options: [], rating_min: 0, rating_max: 5 },
    { id: randomUUID(), type: 'text', title: 'Необязательный ответ', required: false, options: [], rating_min: null, rating_max: null },
  ]
}

export function sequentialFlow(questions: QuestionInput[]): FormFlow {
  return {
    steps: questions.slice(0, -1).map((question, index) => ({
      source: question.id,
      default_target: questions[index + 1].id,
      rules: [],
    })),
    layout: {},
  }
}

export function validAnswers(form: Form, text = 'Полный ответ'): AnswerInput[] {
  return form.questions.filter(question => question.required).map(question => {
    if (question.type === 'text') return { question_id: question.id, text_value: text }
    if (question.type === 'rating') return { question_id: question.id, rating_value: question.rating_min ?? 0 }
    return { question_id: question.id, option_ids: question.options.slice(0, question.type === 'single_choice' ? 1 : 2).map(option => option.id) }
  })
}

export class FormApi {
  constructor(private request: APIRequestContext, private origin: string) {}

  private async waitForForm(id: string, matches: (form: Form) => boolean): Promise<Form> {
    let committed: Form | null = null
    await expect.poll(async () => {
      const response = await this.request.get(`/api/v1/forms/${id}`)
      if (!response.ok()) return false
      const form = await response.json() as Form
      if (!matches(form)) return false
      committed = form
      return true
    }, { timeout: 10_000, intervals: [50, 100, 200, 400] }).toBe(true)
    return committed!
  }

  async json<T>(response: APIResponse): Promise<T> {
    expect(response.ok(), await response.text()).toBeTruthy()
    return response.json() as Promise<T>
  }

  async createDraft(title = 'Тестовая форма', questions = allQuestionTypes(), flow = sequentialFlow(questions)): Promise<Form> {
    const form = await this.json<Form>(await this.request.post('/api/v1/forms', { headers: { Origin: this.origin }, data: { title } }))
    const ready = await this.waitForForm(form.id, current => current.revision === form.revision)
    return this.save(ready, title, questions, flow)
  }

  async get(id: string): Promise<Form> {
    return this.json<Form>(await this.request.get(`/api/v1/forms/${id}`))
  }

  async save(form: Form, title = form.title, questions: QuestionInput[] = form.questions, flow: FormFlow = form.flow): Promise<Form> {
    const path = `/api/v1/forms/${form.id}${form.editing_version_id ? `/versions/${form.editing_version_id}` : ''}`
    const updated = await this.json<Form>(await this.request.put(path, {
      headers: { Origin: this.origin },
      data: { revision: form.revision, title, description: form.description, flow, questions: questions.map(question => ({ id: question.id, type: question.type, title: question.title, required: question.required, options: question.options, rating_min: question.rating_min, rating_max: question.rating_max })) },
    }))
    return this.waitForForm(form.id, current => current.revision === updated.revision && current.title === title)
  }

  async publish(form: Form): Promise<Form> {
    const path = `/api/v1/forms/${form.id}${form.editing_version_id ? `/versions/${form.editing_version_id}` : ''}/publish`
    await this.json(await this.request.post(path, { headers: { Origin: this.origin }, data: { revision: form.revision } }))
    const published = await this.waitForForm(form.id, current => current.status === 'published' && current.revision > form.revision && !current.editing_version_id)
    await expect.poll(async () => (await this.request.get(`/api/v1/public/forms/${published.slug}`)).status(), { timeout: 10_000 }).toBe(200)
    return published
  }

  async createVersion(id: string): Promise<Form> {
    const draft = await this.json<Form>(await this.request.post(`/api/v1/forms/${id}/versions/draft`, { headers: { Origin: this.origin } }))
    return this.waitForForm(id, current => current.editing_version_id === draft.editing_version_id)
  }

  async versions(id: string): Promise<FormVersionListResponse> {
    return this.json<FormVersionListResponse>(await this.request.get(`/api/v1/forms/${id}/versions`))
  }

  async submit(form: Form, answers = validAnswers(form), respondentName?: string) {
    const submitted = await this.json<{ id: string; submitted_at: string }>(await this.request.post(`/api/v1/public/forms/${form.slug}/submissions`, {
      headers: { 'Idempotency-Key': randomUUID() }, data: { answers, respondent_name: respondentName },
    }))
    await expect.poll(async () => (await this.request.get(`/api/v1/forms/${form.id}/submissions/${submitted.id}`)).status(), { timeout: 10_000 }).toBe(200)
    return submitted
  }

  async download(versionId: string, formId: string): Promise<Buffer> {
    const response = await this.request.get(`/api/v1/forms/${formId}/versions/${versionId}/results/export.csv`)
    expect(response.ok(), await response.text()).toBeTruthy()
    return Buffer.from(await response.body())
  }

  async submissions(id: string): Promise<SubmissionListResponse> {
    return this.json<SubmissionListResponse>(await this.request.get(`/api/v1/forms/${id}/submissions`))
  }

  async submission(id: string, submissionId: string): Promise<SubmissionDetail> {
    return this.json<SubmissionDetail>(await this.request.get(`/api/v1/forms/${id}/submissions/${submissionId}`))
  }

  async register(username: string, password: string): Promise<AuthProfile> {
    return this.json<AuthProfile>(await this.request.post('/api/v1/auth/register', { headers: { Origin: this.origin }, data: { username, password } }))
  }

  async login(username: string, password: string): Promise<AuthProfile> {
    return this.json<AuthProfile>(await this.request.post('/api/v1/auth/login', { headers: { Origin: this.origin }, data: { username, password } }))
  }

  async me(): Promise<AuthProfile> {
    return this.json<AuthProfile>(await this.request.get('/api/v1/auth/me'))
  }
}

export const test = base.extend<{ api: FormApi }>({
  api: async ({ page, baseURL }, use) => {
    // page.request shares the test's isolated browser cookies, including the owner session.
    await use(new FormApi(page.request, baseURL!))
  },
})
export { expect } from '@playwright/test'
