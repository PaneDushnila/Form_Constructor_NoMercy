import { useEffect, useState, type FormEvent } from 'react'
import { useParams } from 'react-router-dom'
import { api, ApiError, formatApiError } from '../api/client'
import type { AnswerInput, PublicForm } from '../api/types'
import QuestionInput, { type AnswerValue } from '../components/QuestionInput'
import { ErrorState, Loading } from '../components/AsyncState'

function isEmptyAnswer(value: AnswerValue | undefined): boolean {
  return (
    value === undefined ||
    (typeof value === 'string' && value.trim() === '') ||
    (Array.isArray(value) && value.length === 0)
  )
}

export default function PublicFormPage() {
  const { slug } = useParams()
  const [form, setForm] = useState<PublicForm | null>(null)
  const [answers, setAnswers] = useState<Record<string, AnswerValue>>({})
  const [respondentName, setRespondentName] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [submitted, setSubmitted] = useState(false)
  const [closed, setClosed] = useState(false)
  const [sending, setSending] = useState(false)
  const [idempotencyKey, setIdempotencyKey] = useState<string | null>(null)
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setForm(null)
    setAnswers({})
    setRespondentName('')
    setError('')
    setSubmitted(false)
    setClosed(false)
    setSending(false)
    setIdempotencyKey(null)
    setLoading(true)

    if (!slug) {
      setError('Форма не найдена')
      setLoading(false)
      return () => controller.abort()
    }

    api
      .me(controller.signal)
      .then(profile => {
        if (controller.signal.aborted || !profile.authenticated) return
        const suggestedName = profile.display_name || profile.username || ''
        if (suggestedName) setRespondentName(current => current || suggestedName)
      })
      .catch(() => {
        // Public form remains usable when the optional author session is unavailable.
      })

    api
      .getPublicForm(slug, controller.signal)
      .then(loadedForm => {
        if (controller.signal.aborted) return
        setForm(loadedForm)
        setClosed(loadedForm.collection_status === 'closed')
      })
      .catch(errorValue => {
        if (!controller.signal.aborted) setError(formatApiError(errorValue))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })

    return () => controller.abort()
  }, [slug, reloadToken])

  function resetSubmissionKey() {
    setIdempotencyKey(null)
    setError('')
  }

  function updateAnswer(questionId: string, value: AnswerValue) {
    setAnswers(current => ({ ...current, [questionId]: value }))
    resetSubmissionKey()
  }

  function updateRespondentName(value: string) {
    setRespondentName(value)
    resetSubmissionKey()
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!form || !slug || closed) return
    setError('')

    const missing = form.questions.some(question =>
      question.required && isEmptyAnswer(answers[question.id]),
    )
    if (missing) {
      setError('Ответьте на все обязательные вопросы')
      return
    }

    const payload = form.questions.flatMap((question): AnswerInput[] => {
      const value = answers[question.id]
      if (isEmptyAnswer(value)) return []
      if (question.type === 'text' && typeof value === 'string') {
        return [{ question_id: question.id, text_value: value }]
      }
      if (question.type === 'rating' && typeof value === 'number') {
        return [{ question_id: question.id, rating_value: value }]
      }
      if (Array.isArray(value)) {
        return [{ question_id: question.id, option_ids: value }]
      }
      if (typeof value === 'string') {
        return [{ question_id: question.id, option_ids: [value] }]
      }
      return []
    })

    const requestKey = idempotencyKey ?? crypto.randomUUID()
    setIdempotencyKey(requestKey)
    setSending(true)
    try {
      await api.submit(slug, payload, requestKey, respondentName)
      setSubmitted(true)
      setIdempotencyKey(null)
    } catch (errorValue) {
      // Keep the key: a retry after a network/503 failure must be the same request.
      if (errorValue instanceof ApiError && errorValue.code === 'collection_closed') {
        setClosed(true)
      }
      setError(formatApiError(errorValue))
    } finally {
      setSending(false)
    }
  }

  if (loading) return <main className="public-wrap"><Loading /></main>
  if (error && !form) {
    return (
      <main className="public-wrap">
        <ErrorState message={error} onRetry={() => setReloadToken(token => token + 1)} />
      </main>
    )
  }
  if (!form) return <main className="public-wrap"><ErrorState message="Форма не найдена" /></main>
  if (submitted) {
    return (
      <main className="public-wrap">
        <div className="success-card">
          <div className="success-icon">✓</div>
          <h1>Спасибо за ответ</h1>
          <p>Ваш ответ сохранён. Можно закрыть эту страницу.</p>
        </div>
      </main>
    )
  }

  return (
    <main className="public-wrap">
      <form className="public-form" onSubmit={submit}>
        <div className="public-header">
          <span className="public-badge">FORM</span>
          <h1>{form.title}</h1>
          {form.description && <p>{form.description}</p>}
          <label className="respondent-name-field">
            <span>Ваше имя <small>(необязательно)</small></span>
            <input
              autoComplete="name"
              value={respondentName}
              maxLength={120}
              placeholder="Как к вам обращаться"
              disabled={sending || closed}
              onChange={event => updateRespondentName(event.target.value)}
            />
          </label>
        </div>
        {error && <div className="inline-error" role="alert">{error}</div>}
        {closed && <div className="closed-notice" role="status">Сбор ответов по этой форме закрыт.</div>}
        {form.questions.map((question, index) => (
          <section className="public-question" key={question.id}>
            <div className="question-label">
              <span>{index + 1}</span>
              <h2>{question.title || 'Без названия'}</h2>
              {question.required && <b aria-label="Обязательный вопрос">*</b>}
            </div>
            <QuestionInput
              question={question}
              value={answers[question.id]}
              disabled={sending || closed}
              onChange={value => updateAnswer(question.id, value)}
            />
          </section>
        ))}
        <button className="button primary submit-button" type="submit" disabled={sending || closed}>
          {closed ? 'Сбор закрыт' : sending ? 'Отправка…' : idempotencyKey ? 'Повторить отправку' : 'Отправить ответы'}
        </button>
        <p className="form-footnote">Если имя не указано, ответ будет показан автору как анонимный</p>
      </form>
    </main>
  )
}
