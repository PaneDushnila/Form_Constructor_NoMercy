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

export default function Dashboard() {
  const [forms, setForms] = useState<FormListItem[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [creating, setCreating] = useState(false)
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

      {loading ? (
        <Loading />
      ) : error ? (
        <ErrorState
          message={error}
          onRetry={() => setReloadToken(token => token + 1)}
        />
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
              const publicPath = safePublicPath(form.public_path)
              return (
                <div className="form-card" key={form.id}>
                  <div className="form-card-top">
                    <span className={form.status === 'published' ? 'status published' : 'status draft'}>
                      {form.status === 'published' ? 'Опубликована' : 'Черновик'}
                    </span>
                    <Link className="card-arrow" to={editorPath} aria-label="Открыть редактор">
                      ↗
                    </Link>
                  </div>
                  <Link className="form-card-title" to={editorPath}>
                    <h3>{form.title || 'Без названия'}</h3>
                  </Link>
                  <p className="muted">Изменена {date(form.updated_at)}</p>
                  <div className="form-card-footer">
                    <span>Версия {form.revision}</span>
                    {form.status === 'published' && publicPath ? (
                      <a
                        className="public-form-link"
                        href={publicPath}
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        Открыть форму ↗
                      </a>
                    ) : (
                      <Link className="public-form-link" to={editorPath}>
                        Открыть редактор →
                      </Link>
                    )}
                  </div>
                </div>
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
