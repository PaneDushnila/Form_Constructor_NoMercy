import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { Link, useBlocker, useNavigate, useParams } from 'react-router-dom'
import { api, ApiError, formatApiError, safePublicPath } from '../api/client'
import type { Form, FormFlow, Question, QuestionType } from '../api/types'
import { ErrorState, Loading } from '../components/AsyncState'
import QuestionEditor from '../components/QuestionEditor'
import { useChangesGuard, type GuardedAction } from '../components/UnsavedChangesContext'
import UnsavedChangesDialog from '../components/UnsavedChangesDialog'
import { copyText } from '../utils/clipboard'
import { flowProblems, hasBackwardTransition, reorderDefaultEdges, stepFor, unreachableQuestions, updateStep } from '../utils/formFlow'

const MAX_QUESTIONS = 100
const GraphEditor = lazy(() => import('../components/GraphEditor'))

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

function editableContent(form: Form, questions: Question[]): string {
  return JSON.stringify({
    title: form.title,
    description: form.description,
    one_response_per_browser: form.one_response_per_browser,
    flow: form.flow,
    questions: questions.map(question => ({
      id: question.id,
      type: question.type,
      title: question.title,
      required: question.required,
      options: question.options.map(option => ({ id: option.id, label: option.label })),
      rating_min: question.rating_min,
      rating_max: question.rating_max,
    })),
  })
}

function questionProblems(question: Question): string[] {
  const problems: string[] = []
  if (!question.title.trim()) problems.push('Заполните текст вопроса')
  if (question.type === 'single_choice' || question.type === 'multiple_choice') {
    const labels = question.options.map(option => option.label.trim())
    if (labels.length < 2) problems.push('Добавьте минимум два варианта ответа')
    if (labels.some(label => !label)) problems.push('Заполните все варианты ответа')
    if (new Set(labels).size !== labels.length) {
      problems.push('Варианты ответа не должны повторяться')
    }
  }
  if (
    question.type === 'rating' &&
    (question.rating_min == null ||
      question.rating_max == null ||
      !Number.isInteger(question.rating_min) ||
      !Number.isInteger(question.rating_max) ||
      question.rating_min < 0 ||
      question.rating_min >= question.rating_max ||
      question.rating_max > 10)
  ) {
    problems.push('Укажите целые границы оценки от 0 до 10: начало должно быть меньше конца')
  }
  return problems
}

const questionErrorMessages: Record<string, string> = {
  required: 'Заполните текст вопроса',
  at_least_two_required: 'Добавьте минимум два варианта ответа',
  blank_option: 'Заполните все варианты ответа',
  duplicate_options: 'Варианты ответа не должны повторяться',
  invalid_range: 'Проверьте диапазон оценки: начало должно быть меньше конца, от 0 до 10',
  int_type: 'Границы оценки должны быть целыми числами',
}

function statusText(form: Form): string {
  if (form.status === 'archived') return 'В архиве'
  if (form.status === 'draft') return 'Черновик'
  if (form.editing_version_id) return `Редактируется v${form.draft_version}`
  return form.collection_status === 'open' ? 'Сбор открыт' : 'Сбор закрыт'
}

export default function Editor() {
  const { formId } = useParams()
  const navigate = useNavigate()
  const [form, setForm] = useState<Form | null>(null)
  const [questions, setQuestions] = useState<Question[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [reloadToken, setReloadToken] = useState(0)
  const [showValidation, setShowValidation] = useState(false)
  const [graphValidationMode, setGraphValidationMode] = useState<'save' | 'publish' | null>(null)
  const [graphActionError, setGraphActionError] = useState('')
  const [view, setView] = useState<'list' | 'graph'>('list')
  const [serverQuestionErrors, setServerQuestionErrors] = useState<
    Record<string, { question: Question; messages: string[] }>
  >({})
  const [savedContent, setSavedContent] = useState<string | null>(null)
  const [pendingAction, setPendingAction] = useState<GuardedAction | null>(null)
  const [guardError, setGuardError] = useState('')
  const [guardBusy, setGuardBusy] = useState(false)
  const bypassGuard = useRef(false)
  const graphValidationRef = useRef<HTMLElement | null>(null)
  const { register, request } = useChangesGuard()
  const readOnly = !form || form.status === 'archived' || (form.status === 'published' && !form.editing_version_id)
  const isDirty = !loading && !readOnly && form.id === formId && savedContent !== null &&
    editableContent(form, questions) !== savedContent
  const busy = saving || guardBusy
  const blocker = useBlocker(({ currentLocation, nextLocation }) =>
    !bypassGuard.current && (isDirty || busy) && (
      currentLocation.pathname !== nextLocation.pathname ||
      currentLocation.search !== nextLocation.search ||
      currentLocation.hash !== nextLocation.hash
    ),
  )

  function applySavedForm(updated: Form) {
    setForm(updated)
    setQuestions(updated.questions)
    setSavedContent(editableContent(updated, updated.questions))
    setGraphValidationMode(null)
    setGraphActionError('')
  }

  useEffect(() => {
    if (isDirty) setMessage(current => current === 'Сохранено' ? '' : current)
  }, [isDirty])

  useEffect(() => {
    if (view !== 'graph' || (!graphValidationMode && !graphActionError)) return
    const frame = requestAnimationFrame(() => {
      graphValidationRef.current?.scrollIntoView({ block: 'start' })
    })
    return () => cancelAnimationFrame(frame)
  }, [view, graphValidationMode, graphActionError])

  useEffect(() => {
    if (!isDirty && !busy) return
    function beforeUnload(event: BeforeUnloadEvent) {
      if (bypassGuard.current) return
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', beforeUnload)
    return () => window.removeEventListener('beforeunload', beforeUnload)
  }, [isDirty, busy])

  useEffect(() => register(action => {
    if (isDirty || busy) {
      setGuardError('')
      setPendingAction(action)
    } else {
      void action.run()
    }
  }), [isDirty, busy, register])

  useEffect(() => {
    if (blocker.state === 'blocked') {
      setPendingAction(null)
      setGuardError('')
    }
  }, [blocker.state])

  useEffect(() => {
    if (blocker.state === 'blocked' && !isDirty && !busy) blocker.proceed()
  }, [blocker, isDirty, busy])

  function cancelPendingAction() {
    if (busy) return
    setPendingAction(null)
    setGuardError('')
    if (blocker.state === 'blocked') blocker.reset()
  }

  async function continuePendingAction() {
    if (busy) return
    if (blocker.state === 'blocked') {
      blocker.proceed()
      return
    }
    if (!pendingAction) return
    const action = pendingAction
    setPendingAction(null)
    setGuardBusy(true)
    bypassGuard.current = action.kind === 'logout'
    try {
      await action.run()
    } finally {
      bypassGuard.current = false
      setGuardBusy(false)
    }
  }

  async function saveAndContinue() {
    if (busy) return
    if (!(await save())) return
    if (pendingAction) await continuePendingAction()
    // A blocked navigation proceeds in the effect once the saved snapshot is applied.
  }

  useEffect(() => {
    const controller = new AbortController()
    if (!formId) {
      setError('Форма не найдена')
      setLoading(false)
      return () => controller.abort()
    }

    setLoading(true)
    setSavedContent(null)
    bypassGuard.current = false
    setError('')
    setMessage('')
    setShowValidation(false)
    setGraphValidationMode(null)
    setGraphActionError('')
    setView('list')
    setServerQuestionErrors({})
    api
      .getForm(formId, controller.signal)
      .then(loadedForm => {
        if (controller.signal.aborted) return
        applySavedForm(loadedForm)
      })
      .catch(errorValue => {
        if (!controller.signal.aborted) setError(formatApiError(errorValue))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })

    return () => controller.abort()
  }, [formId, reloadToken])

  function showRequestError(errorValue: unknown, submittedQuestions = questions) {
    if (!(errorValue instanceof ApiError) || errorValue.status !== 422) {
      setMessage(formatApiError(errorValue))
      return
    }
    const questionErrors: typeof serverQuestionErrors = {}
    const remainingDetails = errorValue.details.filter(detail => {
      const match = /^questions\.(\d+)(?:\.|$)/.exec(detail.path ?? '')
      const question = match ? submittedQuestions[Number(match[1])] : undefined
      if (!question) return true
      const entry = questionErrors[question.id] ??= { question, messages: [] }
      const message = questionErrorMessages[detail.code] ?? 'Проверьте настройки вопроса и значения полей'
      if (!entry.messages.includes(message)) entry.messages.push(message)
      return false
    })
    setServerQuestionErrors(questionErrors)
    setMessage(
      remainingDetails.length || !Object.keys(questionErrors).length
        ? formatApiError(new ApiError(errorValue.status, errorValue.code, errorValue.message, remainingDetails))
        : '',
    )
  }

  async function save(): Promise<boolean> {
    if (!form || form.status === 'archived' || (form.status === 'published' && !form.editing_version_id)) {
      return false
    }
    const graphErrors = flowProblems(form.flow, questions)
    if (graphErrors.length) {
      setView('graph')
      setGraphValidationMode('save')
      setMessage('')
      setGuardError(graphErrors.join('. '))
      return false
    }
    setGraphValidationMode(null)
    setSaving(true)
    setMessage('')
    setError('')
    setServerQuestionErrors({})
    setGuardError('')
    try {
      const updated = form.editing_version_id
        ? await api.updateVersion(form, form.editing_version_id, questions)
        : await api.updateForm(form, questions)
      applySavedForm(updated)
      setMessage('Сохранено')
      return true
    } catch (errorValue) {
      if (errorValue instanceof ApiError && errorValue.code === 'revision_conflict') {
        const conflictMessage = 'Форма изменилась в другой вкладке. Ваши правки остались в редакторе; сохранение не выполнено.'
        setMessage(conflictMessage)
        setGuardError(conflictMessage)
      } else {
        showRequestError(errorValue)
        setGuardError(formatApiError(errorValue))
      }
      return false
    } finally {
      setSaving(false)
    }
  }

  async function publish() {
    if (!form || form.status === 'archived') return
    const canPublish = form.status === 'draft' || Boolean(form.editing_version_id)
    if (!canPublish) return
    setShowValidation(true)
    setMessage('')
    setServerQuestionErrors({})
    if (!form.title.trim() || !questions.length || questions.some(question => questionProblems(question).length)) {
      return
    }
    const graphErrors = flowProblems(form.flow, questions, true)
    if (graphErrors.length) {
      setView('graph')
      setGraphValidationMode('publish')
      return
    }
    setGraphValidationMode(null)

    setSaving(true)
    setMessage('')
    setError('')
    const versionId = form.editing_version_id
    let submittedQuestions = questions
    try {
      const updated = versionId
        ? await api.updateVersion(form, versionId, questions)
        : await api.updateForm(form, questions)
      applySavedForm(updated)
      submittedQuestions = updated.questions
      let result: Awaited<ReturnType<typeof api.publish>> | undefined
      for (const retryDelay of [0, 150, 350]) {
        if (retryDelay) await delay(retryDelay)
        try {
          result = versionId
            ? await api.publishVersion(updated.id, versionId, updated.revision)
            : await api.publish(updated.id, updated.revision)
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
        collection_status: result.collection_status,
        slug: result.slug,
        public_path: result.public_path,
        revision: result.revision,
        published_at: result.published_at,
        updated_at: result.published_at,
        published_version: result.version_number,
        draft_version: null,
        editing_version_id: null,
      })
      setShowValidation(false)
      setMessage(versionId ? 'Новая версия опубликована' : 'Форма опубликована')
    } catch (errorValue) {
      if (errorValue instanceof ApiError && errorValue.code === 'revision_conflict' && form) {
        setMessage('Форма изменилась в другой вкладке. Публикация не выполнена; ваши правки остались в редакторе.')
      } else {
        showRequestError(errorValue, submittedQuestions)
      }
    } finally {
      setSaving(false)
    }
  }

  async function createVersion() {
    if (!form || form.status !== 'published' || form.editing_version_id) return
    setSaving(true)
    setMessage('')
    try {
      const updated = await api.createVersionDraft(form.id)
      applySavedForm(updated)
      setMessage(`Создана новая версия v${updated.draft_version}`)
    } catch (errorValue) {
      setMessage(formatApiError(errorValue))
    } finally {
      setSaving(false)
    }
  }

  async function changeCollection() {
    if (!form || form.status !== 'published') return
    setSaving(true)
    setMessage('')
    try {
      const updated =
        form.collection_status === 'open'
          ? await api.closeCollection(form.id)
          : await api.reopenCollection(form.id)
      applySavedForm(updated)
      setMessage(updated.collection_status === 'open' ? 'Сбор снова открыт' : 'Сбор ответов закрыт')
    } catch (errorValue) {
      setMessage(formatApiError(errorValue))
    } finally {
      setSaving(false)
    }
  }

  async function archive() {
    if (!form) return false
    setSaving(true)
    try {
      const updated = await api.archiveForm(form.id)
      applySavedForm(updated)
      setMessage('Форма отправлена в архив')
      return true
    } catch (errorValue) {
      setMessage(formatApiError(errorValue))
      return false
    } finally {
      setSaving(false)
    }
  }

  async function restore() {
    if (!form) return
    setSaving(true)
    try {
      const updated = await api.restoreForm(form.id)
      applySavedForm(updated)
      setMessage('Форма восстановлена; сбор остаётся закрытым до повторного открытия')
    } catch (errorValue) {
      setMessage(formatApiError(errorValue))
    } finally {
      setSaving(false)
    }
  }

  async function remove() {
    if (!form || !window.confirm('Удалить форму и все её результаты без возможности восстановления?')) return
    setSaving(true)
    try {
      await api.deleteForm(form.id)
      bypassGuard.current = true
      await navigate(form.status === 'archived' ? '/forms?tab=archive' : '/forms')
    } catch (errorValue) {
      bypassGuard.current = false
      setMessage(formatApiError(errorValue))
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

  const canEdit = !readOnly
  const publicPath = form.status === 'published' ? safePublicPath(form.public_path) : null
  const titleError = canEdit && showValidation && !form.title.trim()
  const emptyQuestionsError = canEdit && showValidation && !questions.length
  const graphIssues = graphValidationMode
    ? flowProblems(form.flow, questions, graphValidationMode === 'publish')
    : []
  const unreachable = graphIssues.includes('Некоторые вопросы недостижимы в графе')
    ? unreachableQuestions(questions, form.flow)
    : []

  function errorsForQuestion(question: Question): string[] {
    if (readOnly) return []
    const serverError = serverQuestionErrors[question.id]
    return [...new Set([
      ...(showValidation ? questionProblems(question) : []),
      ...(serverError?.question === question ? serverError.messages : []),
    ])]
  }

  function updateQuestion(question: Question) {
    setQuestions(current => current.map(item => (item.id === question.id ? question : item)))
    setForm(current => {
      if (!current) return current
      return {
        ...current,
        flow: {
          ...current.flow,
          steps: current.flow.steps.map(step => step.source !== question.id ? step : {
            ...step,
            rules: step.rules.filter(rule => rule.kind === 'option'
              ? (question.type === 'single_choice' || question.type === 'multiple_choice') && question.options.some(option => option.id === rule.option_id)
              : question.type === 'rating' && rule.rating_value != null && rule.rating_value >= (question.rating_min ?? 0) && rule.rating_value <= (question.rating_max ?? 10)),
          }),
        },
      }
    })
  }

  function removeQuestion(questionId: string) {
    setGraphActionError('')
    setQuestions(current => current.filter(question => question.id !== questionId))
    setForm(current => {
      if (!current) return current
      const layout = { ...current.flow.layout }
      delete layout[questionId]
      return {
        ...current,
        flow: {
          layout,
          steps: current.flow.steps
            .filter(step => step.source !== questionId)
            .map(step => ({
              ...step,
              default_target: step.default_target === questionId ? null : step.default_target,
              rules: step.rules.filter(rule => rule.target !== questionId),
            })),
        },
      }
    })
  }

  function updateFlow(flow: FormFlow) {
    setGraphActionError('')
    setForm(current => current ? { ...current, flow } : current)
  }

  function addQuestion(): string {
    setGraphActionError('')
    const question = makeQuestion()
    const previous = questions[questions.length - 1]
    setQuestions(current => [...current, question])
    if (previous) {
      setForm(current => {
        if (!current) return current
        const step = stepFor(current.flow, previous.id)
        if (step.default_target != null || step.rules.length > 0) return current
        return {
          ...current,
          flow: updateStep(current.flow, { ...step, default_target: question.id }),
        }
      })
    }
    return question.id
  }

  function moveQuestion(index: number, direction: -1 | 1) {
    if (!form) return
    const target = index + direction
    if (target < 0 || target >= questions.length) return
    const next = [...questions]
    ;[next[index], next[target]] = [next[target], next[index]]
    const nextFlow = reorderDefaultEdges(form.flow, questions, index, direction)
    if (!hasBackwardTransition(form.flow, questions) && hasBackwardTransition(nextFlow, next)) {
      setView('graph')
      setGraphActionError('Сначала измените переходы графа: перестановка сделает связь обратной.')
      setMessage('')
      return
    }
    setGraphActionError('')
    setQuestions(next)
    setForm(current => current ? { ...current, flow: nextFlow } : current)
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
        <Link className="back-link" to={form.status === 'archived' ? '/forms?tab=archive' : '/forms'}>
          {form.status === 'archived' ? '← Архив' : '← Все формы'}
        </Link>
        <div className="toolbar-actions">
          {(form.status === 'published' || form.published_version !== null || Boolean(form.public_path)) && (
            <Link className="button secondary" to={`/forms/${form.id}/results`}>
              Результаты
            </Link>
          )}
          {form.status === 'published' && !form.editing_version_id && (
            <button className="button secondary" type="button" onClick={createVersion} disabled={busy}>
              Редактировать новую версию
            </button>
          )}
          {canEdit && (
            <button className="button secondary" type="button" onClick={save} disabled={busy}>
              Сохранить
            </button>
          )}
          {canEdit && (
            <button className="button primary" type="button" onClick={publish} disabled={busy}>
              {saving ? 'Сохранение…' : form.status === 'draft' ? 'Опубликовать ↗' : 'Опубликовать версию ↗'}
            </button>
          )}
          {form.status === 'published' && !form.editing_version_id && (
            <button className="button secondary" type="button" onClick={changeCollection} disabled={busy}>
              {form.collection_status === 'open' ? 'Закрыть сбор' : 'Открыть сбор'}
            </button>
          )}
          {form.status === 'archived' ? (
            <button className="button secondary" type="button" onClick={restore} disabled={busy}>
              Восстановить
            </button>
          ) : (
            <button className="button secondary" type="button" onClick={() => request({ kind: 'archive', run: archive })} disabled={busy}>
              Архивировать
            </button>
          )}
          <button className="button danger" type="button" onClick={remove} disabled={busy}>
            Удалить
          </button>
          {message && <span className="save-message">{message}</span>}
          {isDirty && <span className="unsaved-indicator" role="status">Есть несохранённые изменения</span>}
        </div>
      </div>

      <div className={`editor-layout${view === 'graph' ? ' graph-layout' : ''}`}>
        <fieldset className="editor-main" disabled={busy} aria-label="Редактор формы">
          <div className="editor-intro">
            <span className={`status ${form.status} ${form.collection_status}`}>
              {statusText(form)}
            </span>
            {form.editing_version_id && (
              <p className="version-note">Изменения попадут в опубликованную версию только после публикации.</p>
            )}
            <input
              className="form-title"
              value={form.title}
              maxLength={200}
              disabled={readOnly}
              placeholder="Название формы"
              aria-invalid={Boolean(titleError)}
              aria-describedby={titleError ? 'form-title-error' : undefined}
              onChange={event => setForm({ ...form, title: event.target.value })}
            />
            {titleError && (
              <p className="editor-validation" id="form-title-error" role="alert">Укажите название формы</p>
            )}
            <textarea
              className="form-description"
              value={form.description}
              maxLength={2000}
              disabled={readOnly}
              placeholder="Коротко опишите, зачем эта форма"
              onChange={event => setForm({ ...form, description: event.target.value })}
            />
            <label className="form-setting">
              <input
                type="checkbox"
                checked={form.one_response_per_browser}
                disabled={readOnly}
                onChange={event => setForm({ ...form, one_response_per_browser: event.target.checked })}
              />
              <span>
                <strong>Один ответ с браузера</strong>
                <small>После отправки повторно пройти эту форму в том же браузере нельзя.</small>
              </span>
            </label>
          </div>

          <div className="questions-heading">
            <h2>Вопросы</h2>
            <div className="editor-view-controls">
              <span>{questions.length} из {MAX_QUESTIONS}</span>
              <div role="group" aria-label="Режим редактора">
                <button className={`button compact ${view === 'list' ? 'primary' : 'secondary'}`} type="button" aria-pressed={view === 'list'} onClick={() => setView('list')}>Список</button>
                <button className={`button compact ${view === 'graph' ? 'primary' : 'secondary'}`} type="button" aria-pressed={view === 'graph'} onClick={() => setView('graph')}>Граф</button>
              </div>
            </div>
          </div>
          {view === 'list' && questions.length === 0 && (
            <div className="small-empty">В форме пока нет вопросов. Добавьте первый, чтобы начать.</div>
          )}
          {emptyQuestionsError && (
            <p className="editor-validation" role="alert">Добавьте хотя бы один вопрос</p>
          )}
          {view === 'graph' && (graphIssues.length > 0 || graphActionError) && (
            <section ref={graphValidationRef} className="graph-validation" role="alert" aria-labelledby="graph-validation-title">
              <span className="graph-validation-icon" aria-hidden="true">!</span>
              <div className="graph-validation-content">
                <h3 id="graph-validation-title">
                  {unreachable.length ? 'Не все вопросы доступны' : 'Проверьте переходы графа'}
                </h3>
                {graphActionError && <p>{graphActionError}</p>}
                {graphIssues.filter(issue => issue !== 'Некоторые вопросы недостижимы в графе').map((issue, index) => (
                  <p key={`${issue}-${index}`}>{issue}</p>
                ))}
                {unreachable.length > 0 && (
                  <>
                    <p>Эти вопросы недоступны респонденту:</p>
                    <ul>
                      {unreachable.map(question => (
                        <li key={question.id}>№{questions.indexOf(question) + 1} · {question.title || 'Без названия'}</li>
                      ))}
                    </ul>
                    <p className="graph-validation-hint">Проведите к ним переход от вопроса, который уже входит в маршрут.</p>
                  </>
                )}
              </div>
            </section>
          )}
          {view === 'list' ? questions.map((question, index) => (
            <QuestionEditor
              key={question.id}
              question={question}
              index={index}
              readOnly={readOnly}
              errors={errorsForQuestion(question)}
              onChange={updateQuestion}
              onRemove={() => removeQuestion(question.id)}
              onMoveUp={() => moveQuestion(index, -1)}
              onMoveDown={() => moveQuestion(index, 1)}
              canMoveDown={index < questions.length - 1}
            />
          )) : (
            <Suspense fallback={<Loading />}>
              <GraphEditor
                questions={questions}
                flow={form.flow}
                readOnly={readOnly || busy}
                errors={errorsForQuestion}
                onFlowChange={updateFlow}
                onQuestionChange={updateQuestion}
                onRemoveQuestion={removeQuestion}
                onMoveQuestion={moveQuestion}
                onAddQuestion={addQuestion}
              />
            </Suspense>
          )}
          {view === 'list' && canEdit && (
            <button
              className="add-question"
              type="button"
              disabled={questions.length >= MAX_QUESTIONS || busy}
              onClick={addQuestion}
            >
              {questions.length >= MAX_QUESTIONS ? 'Достигнут лимит вопросов' : '+ Добавить вопрос'}
            </button>
          )}
        </fieldset>

        {view === 'list' && <aside className="editor-aside">
          <div className="side-card">
            <p className="eyebrow">Версии и ответы</p>
            <h3>{form.published_version ? `Опубликована версия v${form.published_version}` : 'Первая публикация'}</h3>
            <p className="muted">
              Опубликованные версии неизменяемы. Новая версия сохраняет историю ответов предыдущих версий.
            </p>
          </div>
          {publicPath && (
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
        </aside>}
      </div>
      <UnsavedChangesDialog
        open={blocker.state === 'blocked' || pendingAction !== null}
        action={blocker.state === 'blocked' ? 'leave' : pendingAction?.kind ?? 'leave'}
        busy={busy}
        error={guardError}
        onSave={saveAndContinue}
        onDiscard={continuePendingAction}
        onCancel={cancelPendingAction}
      />
    </main>
  )
}
