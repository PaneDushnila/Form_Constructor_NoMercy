import { useEffect, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api, formatApiError } from '../api/client'
import type { FormVersion, Submission, SubmissionDetail, Summary } from '../api/types'
import { ErrorState, Loading } from '../components/AsyncState'

const PAGE_SIZE = 20
const typeLabels = {
  text: 'Текст',
  single_choice: 'Один вариант',
  multiple_choice: 'Несколько вариантов',
  rating: 'Оценка',
} as const

const TEXT_PREVIEW_LENGTH = 180

function TextAnswer({ value }: { value: string }) {
  if (value.length <= TEXT_PREVIEW_LENGTH) {
    return <p>{value}</p>
  }
  return (
    <details className="answer-text-preview">
      <summary><span>{value.slice(0, TEXT_PREVIEW_LENGTH)}…</span></summary>
      <p>{value}</p>
    </details>
  )
}

function AnswerValue({
  textValue,
  ratingValue,
  options,
}: {
  textValue: string | null
  ratingValue: number | null
  options: { label: string }[]
}) {
  if (textValue !== null) return <TextAnswer value={textValue} />
  if (ratingValue !== null) return <p>{ratingValue}</p>
  return <p>{options.length ? options.map(option => option.label).join(', ') : '—'}</p>
}

export default function Results() {
  const { formId, submissionId } = useParams()
  const [searchParams, setSearchParams] = useSearchParams()
  const selectedVersionId = searchParams.get('version') || undefined
  const [versions, setVersions] = useState<FormVersion[]>([])
  const [versionsLoading, setVersionsLoading] = useState(true)
  const [summary, setSummary] = useState<Summary | null>(null)
  const [submissions, setSubmissions] = useState<Submission[]>([])
  const [submissionTotal, setSubmissionTotal] = useState(0)
  const [detail, setDetail] = useState<SubmissionDetail | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [page, setPage] = useState(0)
  const [reloadToken, setReloadToken] = useState(0)
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState('')
  const exportController = useRef<AbortController | null>(null)

  useEffect(() => {
    setExporting(false)
    setExportError('')
    return () => {
      exportController.current?.abort()
      exportController.current = null
    }
  }, [formId, selectedVersionId, submissionId])

  async function exportCsv() {
    if (!formId || exportController.current) return
    const controller = new AbortController()
    exportController.current = controller
    setExporting(true)
    setExportError('')
    try {
      const file = await api.exportResults(formId, selectedVersionId, controller.signal)
      if (controller.signal.aborted) return
      const version = versions.find(item => item.id === selectedVersionId)
      const url = URL.createObjectURL(file)
      const link = document.createElement('a')
      link.href = url
      link.download = `form-${formId}${version ? `-v${version.version_number}` : ''}-results.csv`
      document.body.appendChild(link)
      try {
        link.click()
      } finally {
        link.remove()
        window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      }
    } catch (errorValue) {
      if (!controller.signal.aborted) setExportError(formatApiError(errorValue))
    } finally {
      if (exportController.current === controller) {
        exportController.current = null
        setExporting(false)
      }
    }
  }

  useEffect(() => {
    if (!formId) return
    const controller = new AbortController()
    setVersionsLoading(true)
    api
      .versions(formId, controller.signal)
      .then(result => {
        if (controller.signal.aborted) return
        const published = result.items.filter(version => version.state === 'published')
        setVersions(published)
        const requested = searchParams.get('version')
        const selected = published.some(version => version.id === requested)
          ? requested
          : published[0]?.id
        if (selected && selected !== requested) {
          setSearchParams({ version: selected }, { replace: true })
        }
      })
      .catch(errorValue => {
        if (!controller.signal.aborted) setError(formatApiError(errorValue))
      })
      .finally(() => {
        if (!controller.signal.aborted) setVersionsLoading(false)
      })
    return () => controller.abort()
  }, [formId, reloadToken])

  useEffect(() => {
    setPage(0)
  }, [formId, selectedVersionId])

  useEffect(() => {
    if (!formId || versionsLoading) return
    const controller = new AbortController()
    setLoading(true)
    setError('')
    setDetail(null)
    setSummary(null)
    setSubmissions([])

    const task = submissionId
      ? api.submission(formId, submissionId, selectedVersionId, controller.signal).then(result => {
          if (!controller.signal.aborted) setDetail(result)
        })
      : Promise.all([
          api.summary(formId, selectedVersionId, controller.signal),
          api.submissions(formId, {
            versionId: selectedVersionId,
            limit: PAGE_SIZE,
            offset: page * PAGE_SIZE,
            signal: controller.signal,
          }),
        ]).then(([resultSummary, resultSubmissions]) => {
          if (controller.signal.aborted) return
          setSummary(resultSummary)
          setSubmissions(resultSubmissions.items)
          setSubmissionTotal(resultSubmissions.total)
        })

    task
      .catch(errorValue => {
        if (!controller.signal.aborted) setError(formatApiError(errorValue))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })

    return () => controller.abort()
  }, [formId, submissionId, page, reloadToken, selectedVersionId, versionsLoading])

  if (loading || versionsLoading) return <main className="page"><Loading /></main>
  if (error) {
    return (
      <main className="page">
        <ErrorState message={error} onRetry={() => setReloadToken(token => token + 1)} />
      </main>
    )
  }

  const versionQuery = selectedVersionId ? `?version=${encodeURIComponent(selectedVersionId)}` : ''

  if (detail) {
    return (
      <main className="page detail-page">
        <Link className="back-link" to={`/forms/${formId}/results${versionQuery}`}>← Все ответы</Link>
        <div className="detail-header">
          <p className="eyebrow">
            {detail.respondent_name || 'Анонимный ответ'} · {new Date(detail.submitted_at).toLocaleString('ru-RU')}
          </p>
          <h1>Ответ респондента</h1>
          {selectedVersionId && <p className="muted">Ответ сохранён в выбранной версии формы.</p>}
        </div>
        {detail.answers.map(answer => (
          <div className="answer-card" key={answer.question_id}>
            <span className="eyebrow">{typeLabels[answer.question_type as keyof typeof typeLabels]}</span>
            <h3>{answer.question_title}</h3>
            <AnswerValue
              textValue={answer.text_value}
              ratingValue={answer.rating_value}
              options={answer.options}
            />
          </div>
        ))}
      </main>
    )
  }

  const totalPages = Math.ceil(submissionTotal / PAGE_SIZE)
  const averageCompletion =
    summary && summary.total_submissions > 0 && summary.questions.length > 0
      ? Math.round(
          (summary.questions.reduce((total, question) => total + question.answered_count, 0) /
            summary.questions.length /
            summary.total_submissions) *
            100,
        )
      : 0

  function selectVersion(value: string) {
    setSearchParams(value ? { version: value } : {})
  }

  return (
    <main className="page results-page">
      <div className="page-heading">
        <div>
          <Link className="back-link" to={`/forms/${formId}/edit`}>← К форме</Link>
          <p className="eyebrow">Аналитика</p>
          <h1>Результаты</h1>
        </div>
        <div className="results-actions">
          {versions.length > 0 && (
            <label className="version-select">
              <span>Версия результатов</span>
              <select value={selectedVersionId ?? versions[0].id} onChange={event => selectVersion(event.target.value)}>
                {versions.map(version => (
                  <option key={version.id} value={version.id}>
                    v{version.version_number} · {version.title || 'Без названия'}
                  </option>
                ))}
              </select>
            </label>
          )}
          <button className="button primary" type="button" onClick={exportCsv} disabled={exporting || !summary}>
            {exporting ? 'Подготовка CSV…' : 'Скачать CSV'}
          </button>
        </div>
      </div>
      {exportError && <div className="inline-error page-error" role="alert">{exportError}</div>}

      {summary && (
        <>
          <div className="metric-grid">
            <div className="metric-card"><span>Всего ответов</span><strong>{summary.total_submissions}</strong></div>
            <div className="metric-card"><span>Вопросов</span><strong>{summary.questions.length}</strong></div>
            <div className="metric-card"><span>Средняя заполненность</span><strong>{averageCompletion}%</strong></div>
          </div>

          <div className="results-list">
            {summary.questions.map(question => {
              const denominator = question.answered_count
              return (
                <div className="result-card" key={question.question_id}>
                  <div className="result-card-head">
                    <div>
                      <span className="eyebrow">{typeLabels[question.type]}</span>
                      <h3>{question.title || 'Без названия'}</h3>
                    </div>
                    <span className="muted">Ответили {question.answered_count}</span>
                  </div>

                  {question.type === 'rating' && question.distribution && (
                    <div className="rating-result">
                      <strong>{question.average ?? '—'}</strong>
                      <span>средняя оценка</span>
                      {question.distribution.map(item => {
                        const percentage = denominator ? (item.count / denominator) * 100 : 0
                        return (
                          <div className="bar-row" key={item.value}>
                            <span>{item.value}</span>
                            <div className="bar" aria-label={`${percentage.toFixed(0)}%`}>
                              <i style={{ width: `${Math.min(100, percentage)}%` }} />
                            </div>
                            <small>{item.count}</small>
                          </div>
                        )
                      })}
                    </div>
                  )}

                  {question.options && (
                    <div className="option-results">
                      {question.options.map(option => {
                        const percentage = denominator ? (option.count / denominator) * 100 : 0
                        return (
                          <div className="bar-row" key={option.option_id}>
                            <span>{option.label || 'Без названия'}</span>
                            <div className="bar" aria-label={`${percentage.toFixed(0)}%`}>
                              <i style={{ width: `${Math.min(100, percentage)}%` }} />
                            </div>
                            <small>{option.count}</small>
                          </div>
                        )
                      })}
                    </div>
                  )}

                  {question.skipped_count > 0 && (
                    <p className="muted result-skipped">Пропустили вопрос: {question.skipped_count}</p>
                  )}
                </div>
              )
            })}
          </div>

          <div className="submissions-card">
            <div className="result-card-head">
              <h2>Последние ответы</h2>
              <span className="muted">{submissionTotal}</span>
            </div>
            {submissions.length ? (
              submissions.map(submission => (
                <Link
                  className="submission-row"
                  to={`/forms/${formId}/results/${submission.id}${versionQuery}`}
                  key={submission.id}
                >
                  <span className="submission-person">
                    <strong className={!submission.respondent_name ? 'anonymous-response' : undefined}>
                      {submission.respondent_name || 'Анонимный ответ'}
                    </strong>
                    <small>{new Date(submission.submitted_at).toLocaleString('ru-RU')}</small>
                    {submission.text_preview && (
                      <span className="submission-preview">{submission.text_preview}</span>
                    )}
                  </span>
                  <b>→</b>
                </Link>
              ))
            ) : (
              <p className="muted">Пока нет ответов.</p>
            )}
            {totalPages > 1 && (
              <nav className="pagination" aria-label="Страницы ответов">
                <button
                  className="button secondary"
                  type="button"
                  disabled={page === 0}
                  onClick={() => setPage(currentPage => currentPage - 1)}
                >
                  ← Назад
                </button>
                <span>Страница {page + 1} из {totalPages}</span>
                <button
                  className="button secondary"
                  type="button"
                  disabled={page >= totalPages - 1}
                  onClick={() => setPage(currentPage => currentPage + 1)}
                >
                  Далее →
                </button>
              </nav>
            )}
          </div>
        </>
      )}
    </main>
  )
}
