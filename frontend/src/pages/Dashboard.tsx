import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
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
  const [forms, setForms] = useState<FormListItem[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [creating, setCreating] = useState(false)
  const [action, setAction] = useState('')
  const [reloadToken, setReloadToken] = useState(0)
  const navigate = useNavigate()

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError('')
    api
      .listForms({ limit: PAGE_SIZE, offset: page * PAGE_SIZE, signal: controller.signal })
      .then(result => {
        if (controller.signal.aborted) return
        setForms(result.items)
        setTotal(result.total)
      })
      .catch(errorValue => {
        if (!controller.signal.aborted) setError(formatApiError(errorValue))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [page, reloadToken])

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

  async function runAction(form: FormListItem, operation: () => Promise<unknown>) {
    setAction(form.id)
    setError('')
    try {
      await operation()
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

      {error && <div className="inline-error page-error" role="alert">{error}</div>}
      {loading ? (
        <Loading />
      ) : forms.length === 0 ? (
        <div className="empty-card">
          <div className="empty-icon">✦</div>
          <h2>{total === 0 ? 'В этой сессии пока нет форм' : 'На этой странице нет форм'}</h2>
          <p>
            {total === 0
              ? 'Создайте форму, чтобы начать. Потеря cookie сессии означает потерю доступа к прежним формам.'
              : 'Перейдите на предыдущую страницу списка.'}
          </p>
          {total === 0 ? (
            <button className="button primary" type="button" onClick={create} disabled={creating}>
              Создать форму
            </button>
          ) : (
            <button className="button secondary" type="button" onClick={() => setPage(0)}>
              К первой странице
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
              const busy = action === form.id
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
                    {form.status !== 'draft' ? (
                      <Link className="public-form-link" to={resultsPath}>
                        Результаты →
                      </Link>
                    ) : (
                      <Link className="public-form-link" to={editorPath}>
                        Открыть редактор →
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
                        onClick={() => runAction(form, () => api.restoreForm(form.id))}
                      >
                        Восстановить
                      </button>
                    ) : (
                      <button
                        className="button compact secondary"
                        type="button"
                        disabled={busy}
                        onClick={() => runAction(form, () => api.archiveForm(form.id))}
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
                onClick={() => setPage(currentPage => currentPage - 1)}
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
                onClick={() => setPage(currentPage => currentPage + 1)}
              >
                Далее →
              </button>
            </nav>
          )}
        </>
      )}
    </main>
  )
}
