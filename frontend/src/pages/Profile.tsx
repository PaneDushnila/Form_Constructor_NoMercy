import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, formatApiError } from '../api/client'
import type { AuthProfile, AuthSession } from '../api/types'
import { ErrorState, Loading } from '../components/AsyncState'

function sessionDate(value: string) {
  return new Intl.DateTimeFormat('ru-RU', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value))
}

function sessionDevice(userAgent: string | null) {
  if (!userAgent) return 'Неизвестное устройство'
  if (/mobile|android|iphone|ipad/i.test(userAgent)) return 'Мобильное устройство'
  return 'Браузер или компьютер'
}

export default function Profile() {
  const navigate = useNavigate()
  const [profile, setProfile] = useState<AuthProfile | null>(null)
  const [sessions, setSessions] = useState<AuthSession[]>([])
  const [username, setUsername] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [loading, setLoading] = useState(true)
  const [savingProfile, setSavingProfile] = useState(false)
  const [savingPassword, setSavingPassword] = useState(false)
  const [action, setAction] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    Promise.all([api.me(controller.signal), api.sessions(controller.signal)])
      .then(([loadedProfile, loadedSessions]) => {
        if (controller.signal.aborted) return
        setProfile(loadedProfile)
        setUsername(loadedProfile.username || '')
        setDisplayName(loadedProfile.display_name || '')
        setSessions(loadedSessions.items)
      })
      .catch(errorValue => {
        if (!controller.signal.aborted) {
          if (errorValue?.code === 'unauthorized') navigate('/login', { replace: true })
          else setError(formatApiError(errorValue))
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [navigate, reloadToken])

  async function saveProfile(event: FormEvent) {
    event.preventDefault()
    setSavingProfile(true)
    setError('')
    setMessage('')
    try {
      const updated = await api.updateProfile(username, displayName)
      setProfile(updated)
      setUsername(updated.username || '')
      setDisplayName(updated.display_name || '')
      setMessage('Профиль обновлён')
    } catch (errorValue) {
      setError(formatApiError(errorValue))
    } finally {
      setSavingProfile(false)
    }
  }

  async function savePassword(event: FormEvent) {
    event.preventDefault()
    setSavingPassword(true)
    setError('')
    setMessage('')
    try {
      await api.changePassword(currentPassword, newPassword)
      setCurrentPassword('')
      setNewPassword('')
      setMessage('Пароль изменён. Остальные активные сессии отозваны.')
      setReloadToken(token => token + 1)
    } catch (errorValue) {
      setError(formatApiError(errorValue))
    } finally {
      setSavingPassword(false)
    }
  }

  async function revoke(session: AuthSession) {
    setAction(session.id)
    setError('')
    try {
      await api.revokeSession(session.id)
      if (session.current) {
        navigate('/login', { replace: true })
        return
      }
      setSessions(current => current.filter(item => item.id !== session.id))
      setProfile(current => current ? { ...current, active_sessions: Math.max(0, current.active_sessions - 1) } : current)
    } catch (errorValue) {
      setError(formatApiError(errorValue))
    } finally {
      setAction('')
    }
  }

  async function revokeAll() {
    if (!window.confirm('Отозвать все активные сессии? Текущая сессия тоже будет завершена.')) return
    setAction('all')
    setError('')
    try {
      await api.revokeAllSessions()
      navigate('/login', { replace: true })
    } catch (errorValue) {
      setError(formatApiError(errorValue))
      setAction('')
    }
  }

  if (loading) return <main className="page"><Loading /></main>
  if (error && !profile) {
    return <main className="page"><ErrorState message={error} onRetry={() => setReloadToken(token => token + 1)} /></main>
  }
  if (!profile) return null

  return (
    <main className="page profile-page">
      <div className="page-heading">
        <div>
          <Link className="back-link" to="/forms">← Все формы</Link>
          <p className="eyebrow">Настройки автора</p>
          <h1>Профиль</h1>
          <p className="muted">Управляйте аккаунтом и доступом к формам.</p>
        </div>
      </div>
      {error && <div className="inline-error page-error" role="alert">{error}</div>}
      {message && <div className="auth-success profile-message" role="status">{message}</div>}

      <div className="profile-layout">
        <section className="profile-card">
          <p className="eyebrow">Личные данные</p>
          <h2>{profile.display_name || profile.username}</h2>
          <form className="auth-form" onSubmit={saveProfile}>
            <label>
              <span>Username</span>
              <input
                value={username}
                minLength={3}
                maxLength={32}
                pattern="[A-Za-z0-9][A-Za-z0-9_.-]{2,31}"
                required
                onChange={event => setUsername(event.target.value)}
              />
            </label>
            <label>
              <span>Отображаемое имя</span>
              <input
                value={displayName}
                maxLength={80}
                onChange={event => setDisplayName(event.target.value)}
              />
            </label>
            <button className="button primary" type="submit" disabled={savingProfile}>
              {savingProfile ? 'Сохранение…' : 'Сохранить профиль'}
            </button>
          </form>
        </section>

        <section className="profile-card">
          <p className="eyebrow">Пароль</p>
          <h2>Изменить пароль</h2>
          <p className="muted profile-card-copy">После изменения пароля все остальные активные сессии будут отозваны.</p>
          <form className="auth-form" onSubmit={savePassword}>
            <label>
              <span>Текущий пароль</span>
              <input
                type="password"
                autoComplete="current-password"
                value={currentPassword}
                required
                onChange={event => setCurrentPassword(event.target.value)}
              />
            </label>
            <label>
              <span>Новый пароль</span>
              <input
                type="password"
                autoComplete="new-password"
                value={newPassword}
                minLength={8}
                maxLength={128}
                required
                onChange={event => setNewPassword(event.target.value)}
              />
            </label>
            <button className="button secondary" type="submit" disabled={savingPassword}>
              {savingPassword ? 'Сохранение…' : 'Изменить пароль'}
            </button>
          </form>
        </section>
      </div>

      <section className="profile-card sessions-card">
        <div className="sessions-heading">
          <div>
            <p className="eyebrow">Безопасность</p>
            <h2>Активные сессии</h2>
          </div>
          <button className="button danger" type="button" onClick={revokeAll} disabled={action === 'all'}>
            Отозвать все
          </button>
        </div>
        <p className="muted profile-card-copy">Сессии создаются при входе с нового браузера. Текущая отмечена отдельно.</p>
        <div className="sessions-list">
          {sessions.map(session => (
            <div className="session-row" key={session.id}>
              <div>
                <strong>{sessionDevice(session.user_agent)} {session.current && <span className="current-session">Текущая</span>}</strong>
                <span>Создана {sessionDate(session.created_at)} · действует до {sessionDate(session.expires_at)}</span>
              </div>
              <button
                className="button compact danger"
                type="button"
                disabled={action === session.id}
                onClick={() => revoke(session)}
              >
                Отозвать
              </button>
            </div>
          ))}
          {sessions.length === 0 && <p className="muted">Активных сессий нет.</p>}
        </div>
      </section>
    </main>
  )
}
