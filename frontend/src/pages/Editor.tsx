import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError, formatApiError, safePublicPath } from '../api/client'
import type { Form, Question, QuestionType } from '../api/types'
import { ErrorState, Loading } from '../components/AsyncState'
import QuestionEditor from '../components/QuestionEditor'
import { copyText } from '../utils/clipboard'

const MAX_QUESTIONS = 100

const makeQuestion = (type: QuestionType = 'text'): Question => ({
  id: crypto.randomUUID(),
  type,
  title: '',
  required: false,
  position: 0,
  options:
    type === 'single_choice' || type === 'multiple_choice'
      ? [
          { id: crypto.randomUUID(), label: '' },
          { id: crypto.randomUUID(), label: '' },
        ]
      : [],
  rating_min: type === 'rating' ? 1 : null,
  rating_max: type === 'rating' ? 5 : null,
})

const delay = (milliseconds: number) => new Promise(resolve => setTimeout(resolve, milliseconds))

function publishProblems(form: Form, questions: Question[]): string[] {
  const problems: string[] = []
  if (!form.title.trim()) problems.push('Укажите название формы')
  if (!questions.length) problems.push('Добавьте хотя бы один вопрос')

  questions.forEach((question, index) => {
    const number = index + 1
    if (!question.title.trim()) problems.push(`Заполните текст вопроса №${number}`)
    if (question.type === 'single_choice' || question.type === 'multiple_choice') {
      const labels = question.options.map(option => option.label.trim())
      if (labels.length < 2) problems.push(`Добавьте минимум два варианта в вопрос №${number}`)
      if (labels.some(label => !label)) problems.push(`Заполните все варианты в вопросе №${number}`)
      if (new Set(labels).size !== labels.length) {
        problems.push(`Варианты в вопросе №${number} не должны повторяться`)
      }
    }
    if (
      question.type === 'rating' &&
      (question.rating_min == null ||
        question.rating_max == null ||
        question.rating_min < 0 ||
        question.rating_min >= question.rating_max ||
        question.rating_max > 10)
    ) {
      problems.push(`Проверьте диапазон оценки в вопросе №${number}: от 0 до 10`)
    }
  })
  return problems
}

export default function Editor() {
  const { formId } = useParams()
  const [form, setForm] = useState<Form | null>(null)
  const [questions, setQuestions] = useState<Question[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    if (!formId) {
      setError('Форма не найдена')
      setLoading(false)
      return () => controller.abort()
    }

    setLoading(true)
    setError('')
    setMessage('')
    api
      .getForm(formId, controller.signal)
      .then(loadedForm => {
        if (controller.signal.aborted) return
        setForm(loadedForm)
        setQuestions(loadedForm.questions)
      })
      .catch(errorValue => {
        if (!controller.signal.aborted) setError(formatApiError(errorValue))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })

    return () => controller.abort()
  }, [formId, reloadToken])

  async function save() {
    if (!form || form.status === 'published') return
    setSaving(true)
    setMessage('')
    setError('')
    try {
      const updated = await api.updateForm(form, questions)
      setForm(updated)
      setQuestions(updated.questions)
      setMessage('Сохранено')
    } catch (errorValue) {
      setMessage(
        errorValue instanceof ApiError && errorValue.code === 'revision_conflict'
          ? 'Форма изменилась в другой вкладке. Обновите страницу.'
          : formatApiError(errorValue),
      )
    } finally {
      setSaving(false)
    }
  }

  async function publish() {
    if (!form || form.status === 'published') return
    const problems = publishProblems(form, questions)
    if (problems.length) {
      setMessage(problems.join('. '))
      return
    }

    setSaving(true)
    setMessage('')
    setError('')
    try {
      const updated = await api.updateForm(form, questions)
      setForm(updated)
      setQuestions(updated.questions)
      let result: Awaited<ReturnType<typeof api.publish>> | undefined
      for (const retryDelay of [0, 150, 350]) {
        if (retryDelay) await delay(retryDelay)
        try {
          result = await api.publish(updated.id, updated.revision)
          break
        } catch (errorValue) {
          if (
            !(errorValue instanceof ApiError) ||
            errorValue.code !== 'revision_conflict' ||
            retryDelay === 350
          ) {
            throw errorValue
          }
        }
      }
      if (!result) throw new Error('Не удалось опубликовать форму')
      setForm({
        ...updated,
        status: 'published',
        slug: result.slug,
        public_path: result.public_path,
        revision: result.revision,
        published_at: result.published_at,
        updated_at: result.published_at,
      })
      setMessage('Форма опубликована')
    } catch (errorValue) {
      if (errorValue instanceof ApiError && errorValue.code === 'revision_conflict' && form) {
        try {
          const fresh = await api.getForm(form.id)
          setForm(fresh)
          setQuestions(fresh.questions)
          setMessage('Версия формы обновлена. Проверьте данные и повторите публикацию.')
        } catch (reloadError) {
          setMessage(formatApiError(reloadError))
        }
      } else {
        setMessage(formatApiError(errorValue))
      }
    } finally {
      setSaving(false)
    }
  }

  if (loading) return <main className="page"><Loading /></main>
  if (error || !form) {
    return (
      <main className="page">
        <ErrorState
          message={error || 'Форма не найдена'}
          onRetry={() => setReloadToken(token => token + 1)}
        />
      </main>
    )
  }

  const readOnly = form.status === 'published'
  const publicPath = safePublicPath(form.public_path)

  function updateQuestion(question: Question) {
    setQuestions(current => current.map(item => (item.id === question.id ? question : item)))
  }

  function removeQuestion(questionId: string) {
    setQuestions(current => current.filter(question => question.id !== questionId))
  }

  function moveQuestion(index: number, direction: -1 | 1) {
    setQuestions(current => {
      const target = index + direction
      if (target < 0 || target >= current.length) return current
      const next = [...current]
      ;[next[index], next[target]] = [next[target], next[index]]
      return next
    })
  }

  async function copyPublicLink() {
    if (!publicPath) return
    try {
      await copyText(`${window.location.origin}${publicPath}`)
      setMessage('Ссылка скопирована')
    } catch {
      setMessage('Не удалось скопировать ссылку')
    }
  }

  return (
    <main className="page editor-page">
      <div className="editor-toolbar">
        <Link className="back-link" to="/forms">← Все формы</Link>
        <div className="toolbar-actions">
          {readOnly && (
            <Link className="button secondary" to={`/forms/${form.id}/results`}>
              Результаты
            </Link>
          )}
          {!readOnly && (
            <button className="button secondary" type="button" onClick={save} disabled={saving}>
              Сохранить
            </button>
          )}
          {!readOnly && (
            <button className="button primary" type="button" onClick={publish} disabled={saving}>
              {saving ? 'Сохранение…' : 'Опубликовать ↗'}
            </button>
          )}
          {message && <span className="save-message">{message}</span>}
        </div>
      </div>

      <div className="editor-layout">
        <section className="editor-main">
          <div className="editor-intro">
            <span className={readOnly ? 'status published' : 'status draft'}>
              {readOnly ? 'Опубликована' : 'Черновик'}
            </span>
            <input
              className="form-title"
              value={form.title}
              maxLength={200}
              disabled={readOnly}
              placeholder="Название формы"
              onChange={event => setForm({ ...form, title: event.target.value })}
            />
            <textarea
              className="form-description"
              value={form.description}
              maxLength={2000}
              disabled={readOnly}
              placeholder="Коротко опишите, зачем эта форма"
              onChange={event => setForm({ ...form, description: event.target.value })}
            />
          </div>

          <div className="questions-heading">
            <h2>Вопросы</h2>
            <span>{questions.length} из {MAX_QUESTIONS}</span>
          </div>
          {questions.length === 0 && (
            <div className="small-empty">В форме пока нет вопросов. Добавьте первый, чтобы начать.</div>
          )}
          {questions.map((question, index) => (
            <QuestionEditor
              key={question.id}
              question={question}
              index={index}
              readOnly={readOnly}
              onChange={updateQuestion}
              onRemove={() => removeQuestion(question.id)}
              onMoveUp={() => moveQuestion(index, -1)}
              onMoveDown={() => moveQuestion(index, 1)}
              canMoveDown={index < questions.length - 1}
            />
          ))}
          {!readOnly && (
            <button
              className="add-question"
              type="button"
              disabled={questions.length >= MAX_QUESTIONS || saving}
              onClick={() => setQuestions(current => [...current, makeQuestion()])}
            >
              {questions.length >= MAX_QUESTIONS ? 'Достигнут лимит вопросов' : '+ Добавить вопрос'}
            </button>
          )}
        </section>

        <aside className="editor-aside">
          <div className="side-card">
            <p className="eyebrow">Подсказка</p>
            <h3>Сначала задайте цель</h3>
            <p className="muted">Короткая форма с понятными вопросами обычно собирает больше ответов.</p>
          </div>
          {readOnly && publicPath && (
            <div className="side-card link-card">
              <p className="eyebrow">Публичная ссылка</p>
              <code>{window.location.origin}{publicPath}</code>
              <div className="link-actions">
                <a className="button primary" href={publicPath} target="_blank" rel="noopener noreferrer">
                  Открыть форму ↗
                </a>
                <button className="button secondary" type="button" onClick={copyPublicLink}>
                  Скопировать ссылку
                </button>
              </div>
            </div>
          )}
        </aside>
      </div>
    </main>
  )
}
