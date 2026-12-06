import { useEffect, useState, type FormEvent } from 'react'
import { useParams } from 'react-router-dom'
import { api, ApiError, formatApiError } from '../api/client'
import type { AnswerInput, ApiErrorDetail, PublicForm } from '../api/types'
import QuestionInput, { type AnswerValue } from '../components/QuestionInput'
import { ErrorState, Loading } from '../components/AsyncState'
import { visibleQuestions } from '../utils/formFlow'

function isEmptyAnswer(value: AnswerValue | undefined): boolean {
  return (
    value === undefined ||
    (typeof value === 'string' && value.trim() === '') ||
    (Array.isArray(value) && value.length === 0)
  )
}

const requiredAnswerMessage = 'Ответьте на этот обязательный вопрос'
const answerErrorMessages: Record<string, string> = {
  expected_text: 'Введите текстовый ответ',
  expected_options: 'Выберите вариант ответа',
  select_exactly_one: 'Выберите один вариант ответа',
  unknown_option: 'Выберите вариант из списка',
  expected_rating: 'Выберите оценку',
  out_of_range: 'Выберите оценку в указанном диапазоне',
  int_type: 'Оценка должна быть целым числом',
  string_too_long: 'Ответ не должен превышать 5000 символов',
  unknown_question: 'Вопрос изменился. Обновите страницу формы',
}

export default function PublicFormPage() {
  const { slug } = useParams()
  const [form, setForm] = useState<PublicForm | null>(null)
  const [answers, setAnswers] = useState<Record<string, AnswerValue>>({})
  const [respondentName, setRespondentName] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [submitted, setSubmitted] = useState(false)
  const [alreadySubmitted, setAlreadySubmitted] = useState(false)
  const [closed, setClosed] = useState(false)
  const [sending, setSending] = useState(false)
  const [idempotencyKey, setIdempotencyKey] = useState<string | null>(null)
  const [reloadToken, setReloadToken] = useState(0)
  const [showValidation, setShowValidation] = useState(false)
  const [serverAnswerErrors, setServerAnswerErrors] = useState<Record<string, string[]>>({})
  const [respondentNameError, setRespondentNameError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    setForm(null)
    setAnswers({})
    setRespondentName('')
    setError('')
    setShowValidation(false)
    setServerAnswerErrors({})
    setRespondentNameError('')
    setSubmitted(false)
    setAlreadySubmitted(false)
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
        setAlreadySubmitted(loadedForm.already_submitted)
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
    setAnswers(current => {
      const next = { ...current, [questionId]: value }
      if (!form) return next
      const visible = new Set(visibleQuestions(form.questions, form.flow, next).map(question => question.id))
      return Object.fromEntries(Object.entries(next).filter(([id]) => visible.has(id)))
    })
    setServerAnswerErrors(current => {
      const next = { ...current }
      delete next[questionId]
      return next
    })
    resetSubmissionKey()
  }

  function updateRespondentName(value: string) {
    setRespondentName(value)
    setRespondentNameError('')
    resetSubmissionKey()
  }

  function showSubmissionError(errorValue: unknown, payload: AnswerInput[]) {
    if (!form || !(errorValue instanceof ApiError) || errorValue.status !== 422) {
      setError(formatApiError(errorValue))
      return
    }
    const questionErrors: Record<string, string[]> = {}
    const remainingDetails: ApiErrorDetail[] = []
    let nameError = ''
    for (const detail of errorValue.details) {
      if (detail.path === 'respondent_name') {
        nameError = detail.code === 'string_too_long'
          ? 'Имя не должно превышать 120 символов'
          : 'Проверьте указанное имя'
        continue
      }
      const requiredQuestion = detail.code.startsWith('required_question:')
      const match = /^answers\.(\d+)(?:\.|$)/.exec(detail.path ?? '')
      const questionId = requiredQuestion
        ? detail.code.slice('required_question:'.length)
        : match ? payload[Number(match[1])]?.question_id : undefined
      if (!questionId || !form.questions.some(question => question.id === questionId)) {
        remainingDetails.push(detail)
        continue
      }
      const message = requiredQuestion
        ? requiredAnswerMessage
        : answerErrorMessages[detail.code] ?? 'Проверьте ответ на этот вопрос'
      const messages = questionErrors[questionId] ??= []
      if (!messages.includes(message)) messages.push(message)
    }
    setServerAnswerErrors(questionErrors)
    setRespondentNameError(nameError)
    setError(
      remainingDetails.length || (!nameError && !Object.keys(questionErrors).length)
        ? formatApiError(new ApiError(errorValue.status, errorValue.code, errorValue.message, remainingDetails))
        : '',
    )
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!form || !slug || closed || alreadySubmitted) return
    setError('')
    setShowValidation(true)

    const shownQuestions = visibleQuestions(form.questions, form.flow, answers)
    const missing = shownQuestions.some(question =>
      question.required && isEmptyAnswer(answers[question.id]),
    )
    if (missing) {
      return
    }

    const payload = shownQuestions.flatMap((question): AnswerInput[] => {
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
    setServerAnswerErrors({})
    setRespondentNameError('')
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
      if (errorValue instanceof ApiError && errorValue.code === 'already_submitted') {
        setAlreadySubmitted(true)
        return
      }
      showSubmissionError(errorValue, payload)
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
  if (submitted || alreadySubmitted) {
    return (
      <main className="public-wrap">
        <div className="success-card">
          <div className="success-icon">✓</div>
          <h1>{submitted ? 'Спасибо за ответ' : 'Вы уже ответили'}</h1>
          <p>{submitted ? 'Ваш ответ сохранён. Можно закрыть эту страницу.' : 'Повторно отправить ответы на эту форму нельзя.'}</p>
        </div>
      </main>
    )
  }
  const shownQuestions = visibleQuestions(form.questions, form.flow, answers)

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
              aria-invalid={Boolean(respondentNameError)}
              aria-describedby={respondentNameError ? 'respondent-name-error' : undefined}
              onChange={event => updateRespondentName(event.target.value)}
            />
          </label>
          {respondentNameError && (
            <div className="answer-validation" id="respondent-name-error" role="alert">{respondentNameError}</div>
          )}
        </div>
        {error && <div className="inline-error" role="alert">{error}</div>}
        {closed && <div className="closed-notice" role="status">Сбор ответов по этой форме закрыт.</div>}
        {shownQuestions.map((question, index) => {
          const errors = [...new Set([
            ...(showValidation && question.required && isEmptyAnswer(answers[question.id])
              ? [requiredAnswerMessage]
              : []),
            ...(serverAnswerErrors[question.id] ?? []),
          ])]
          const errorId = errors.length ? `answer-${question.id}-errors` : undefined
          return (
            <section
              className={`public-question${errors.length ? ' has-errors' : ''}`}
              key={question.id}
              aria-labelledby={`question-${question.id}-title`}
            >
              <div className="question-label">
                <span>{index + 1}</span>
                <h2 id={`question-${question.id}-title`}>{question.title || 'Без названия'}</h2>
                {question.required && <b aria-label="Обязательный вопрос">*</b>}
              </div>
              <QuestionInput
                question={question}
                value={answers[question.id]}
                disabled={sending || closed}
                errorId={errorId}
                onChange={value => updateAnswer(question.id, value)}
              />
              {errors.length > 0 && (
                <div className="answer-validation" id={errorId} role="alert">
                  {errors.map(message => <p key={message}>{message}</p>)}
                </div>
              )}
            </section>
          )
        })}
        <button className="button primary submit-button" type="submit" disabled={sending || closed}>
          {closed ? 'Сбор закрыт' : sending ? 'Отправка…' : idempotencyKey ? 'Повторить отправку' : 'Отправить ответы'}
        </button>
        <p className="form-footnote">Если имя не указано, ответ будет показан автору как анонимный</p>
      </form>
    </main>
  )
}
