import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, formatApiError, safePublicPath } from '../api/client'
import type { FormListItem } from '../api/types'
import { ErrorState, Loading } from '../components/AsyncState'

const PAGE_SIZE = 20
const date = (value: string) =>
  new Intl.DateTimeFormat('ru-RU', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  }).format(new Date(value))

function statusLabel(form: FormListItem): string {
  if (form.status === 'archived') return 'В архиве'
  if (form.status === 'draft') return 'Черновик'
  return form.collection_status === 'open' ? 'Сбор открыт' : 'Сбор закрыт'
}

export default function Dashboard() {
  const [searchParams, setSearchParams] = useSearchParams()
  const tab = searchParams.get('tab') === 'archive' ? 'archive' : 'active'
  const archived = tab === 'archive'
  const requestedPage = Number(searchParams.get('page') ?? '1')
  const page = Number.isSafeInteger(requestedPage) && requestedPage > 0 ? requestedPage - 1 : 0
  const [forms, setForms] = useState<FormListItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [creating, setCreating] = useState(false)
  const [action, setAction] = useState('')
  const [reloadToken, setReloadToken] = useState(0)
  const navigate = useNavigate()

  function selectTab(nextTab: 'active' | 'archive') {
    if (nextTab === tab) return
    setLoading(true)
    setMessage('')
    setSearchParams(current => {
      const next = new URLSearchParams(current)
      if (nextTab === 'archive') next.set('tab', 'archive')
      else next.delete('tab')
      next.delete('page')
      return next
    })
  }

  function setPage(nextPage: number, replace = false) {
    setLoading(true)
    setSearchParams(current => {
      const next = new URLSearchParams(current)
      if (nextPage > 0) next.set('page', String(nextPage + 1))
      else next.delete('page')
      return next
    }, { replace })
  }

  useEffect(() => {
    const controller = new AbortController()
    let adjustingPage = false
    setLoading(true)
    setError('')
    setForms([])
    api
      .listForms({ limit: PAGE_SIZE, offset: page * PAGE_SIZE, archived, signal: controller.signal })
      .then(result => {
        if (controller.signal.aborted) return
        setTotal(result.total)
        const lastPage = Math.max(0, Math.ceil(result.total / PAGE_SIZE) - 1)
        if (page > lastPage) {
          adjustingPage = true
          setPage(lastPage, true)
          return
        }
        setForms(result.items)
      })
      .catch(errorValue => {
        if (!controller.signal.aborted) setError(formatApiError(errorValue))
      })
      .finally(() => {
        if (!controller.signal.aborted && !adjustingPage) setLoading(false)
      })
    return () => controller.abort()
  }, [archived, page, reloadToken])

  async function create() {
    setCreating(true)
    setError('')
    try {
      const form = await api.createForm('Новая форма')
      navigate(`/forms/${form.id}/edit`)
    } catch (errorValue) {
      setError(formatApiError(errorValue))
    } finally {
      setCreating(false)
    }
  }

  async function runAction(form: FormListItem, operation: () => Promise<unknown>, successMessage = '') {
    setAction(form.id)
    setError('')
    setMessage('')
    try {
      await operation()
      setMessage(successMessage)
      setReloadToken(token => token + 1)
    } catch (errorValue) {
      setError(formatApiError(errorValue))
    } finally {
      setAction('')
    }
  }

  async function remove(form: FormListItem) {
    if (!window.confirm(`Удалить «${form.title || 'Без названия'}» и все ответы без возможности восстановления?`)) {
      return
    }
    await runAction(form, () => api.deleteForm(form.id))
  }

  const totalPages = Math.ceil(total / PAGE_SIZE)

  return (
    <main className="page dashboard">
      <div className="page-heading">
        <div>
          <p className="eyebrow">Рабочее пространство</p>
          <h1>Мои формы</h1>
          <p className="muted">Создавайте опросы, собирайте ответы и находите главное.</p>
        </div>
        <button className="button primary" type="button" onClick={create} disabled={creating}>
          {creating ? 'Создание…' : '+ Новая форма'}
        </button>
      </div>

      <div
        className="form-tabs"
        role="tablist"
        aria-label="Разделы форм"
        onKeyDown={event => {
          if (event.altKey || event.ctrlKey || event.metaKey) return
          let nextTab: 'active' | 'archive'
          if (event.key === 'Home') nextTab = 'active'
          else if (event.key === 'End') nextTab = 'archive'
          else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') nextTab = archived ? 'active' : 'archive'
          else return
          event.preventDefault()
          selectTab(nextTab)
          document.getElementById(`forms-tab-${nextTab}`)?.focus()
        }}
      >
        {(['active', 'archive'] as const).map(item => (
          <button
            key={item}
            id={`forms-tab-${item}`}
            className="form-tab"
            type="button"
            role="tab"
            aria-selected={tab === item}
            aria-controls="forms-panel"
            tabIndex={tab === item ? 0 : -1}
            onClick={() => selectTab(item)}
          >
            {item === 'active' ? 'Активные' : 'Архив'}
          </button>
        ))}
      </div>
      {message && <div className="dashboard-notice" role="status">{message}</div>}
      {error && forms.length > 0 && <div className="inline-error page-error" role="alert">{error}</div>}
      <section id="forms-panel" role="tabpanel" aria-labelledby={`forms-tab-${tab}`} aria-busy={loading} tabIndex={0}>
      {loading ? (
        <Loading />
      ) : error && forms.length === 0 ? (
        <ErrorState message={error} onRetry={() => setReloadToken(token => token + 1)} />
      ) : forms.length === 0 ? (
        <div className="empty-card">
          <div className="empty-icon">✦</div>
          <h2>{archived ? 'Архив пуст' : 'Нет активных форм'}</h2>
          <p>
            {archived
              ? 'Здесь появятся архивированные формы. Их можно восстановить вместе с вопросами и ответами.'
              : 'Создайте новую форму или восстановите существующую из архива.'}
          </p>
          {!archived ? (
            <button className="button primary" type="button" onClick={create} disabled={creating}>
              Создать форму
            </button>
          ) : (
            <button className="button secondary" type="button" onClick={() => selectTab('active')}>
              К активным формам
            </button>
          )}
        </div>
      ) : (
        <>
          <div className="form-grid">
            {forms.map(form => {
              const editorPath = `/forms/${form.id}/edit`
              const resultsPath = `/forms/${form.id}/results`
              const publicPath = form.status === 'published' ? safePublicPath(form.public_path) : null
              const busy = Boolean(action)
              const hasResults = form.status === 'published' || Boolean(form.published_version) || Boolean(form.public_path)
              return (
                <article className="form-card" key={form.id}>
                  <div className="form-card-top">
                    <span className={`status ${form.status} ${form.collection_status}`}>
                      {statusLabel(form)}
                    </span>
                    <Link className="card-arrow" to={editorPath} aria-label="Открыть форму">
                      ↗
                    </Link>
                  </div>
                  <Link className="form-card-title" to={editorPath}>
                    <h3>{form.title || 'Без названия'}</h3>
                  </Link>
                  <p className="muted">Изменена {date(form.updated_at)}</p>
                  <div className="form-card-footer">
                    <span>
                      {form.published_version ? `Опубликована v${form.published_version}` : 'Не опубликована'}
                    </span>
                    {hasResults ? (
                      <Link className="public-form-link" to={resultsPath}>
                        Результаты →
                      </Link>
                    ) : (
                      <Link className="public-form-link" to={editorPath}>
                        {form.status === 'archived' ? 'Открыть форму →' : 'Открыть редактор →'}
                      </Link>
                    )}
                  </div>
                  <div className="card-actions">
                    {form.status === 'published' && (
                      <button
                        className="button compact secondary"
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          runAction(form, () =>
                            form.collection_status === 'open'
                              ? api.closeCollection(form.id)
                              : api.reopenCollection(form.id),
                          )
                        }
                      >
                        {form.collection_status === 'open' ? 'Закрыть сбор' : 'Открыть сбор'}
                      </button>
                    )}
                    {form.status === 'archived' ? (
                      <button
                        className="button compact secondary"
                        type="button"
                        disabled={busy}
                        onClick={() => runAction(form, () => api.restoreForm(form.id), 'Форма восстановлена и перенесена в «Активные».')}
                      >
                        Восстановить
                      </button>
                    ) : (
                      <button
                        className="button compact secondary"
                        type="button"
                        disabled={busy}
                        onClick={() => runAction(form, () => api.archiveForm(form.id), 'Форма перемещена в архив.')}
                      >
                        Архивировать
                      </button>
                    )}
                    <button
                      className="button compact danger"
                      type="button"
                      disabled={busy}
                      onClick={() => remove(form)}
                    >
                      Удалить
                    </button>
                  </div>
                  {publicPath && (
                    <a
                      className="public-form-link card-public-link"
                      href={publicPath}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      Открыть публичную форму ↗
                    </a>
                  )}
                </article>
              )
            })}
          </div>
          {totalPages > 1 && (
            <nav className="pagination" aria-label="Страницы форм">
              <button
                className="button secondary"
                type="button"
                disabled={page === 0}
                onClick={() => setPage(page - 1)}
              >
                ← Назад
              </button>
              <span>
                Страница {page + 1} из {totalPages} · всего {total}
              </span>
              <button
                className="button secondary"
                type="button"
                disabled={page >= totalPages - 1}
                onClick={() => setPage(page + 1)}
              >
                Далее →
              </button>
            </nav>
          )}
        </>
      )}
      </section>
    </main>
  )
}
