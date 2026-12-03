import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { api, formatApiError } from '../api/client'
import type { AuthProfile } from '../api/types'
import { useChangesGuard } from './UnsavedChangesContext'

export default function AccountMenu() {
  const location = useLocation()
  const navigate = useNavigate()
  const { request } = useChangesGuard()
  const [profile, setProfile] = useState<AuthProfile | null>(null)
  const [error, setError] = useState('')
  const [loggingOut, setLoggingOut] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    api
      .me(controller.signal)
      .then(result => {
        if (!controller.signal.aborted) setProfile(result)
      })
      .catch(errorValue => {
        if (!controller.signal.aborted) setError(formatApiError(errorValue))
      })
    return () => controller.abort()
  }, [location.pathname])

  async function logout() {
    setLoggingOut(true)
    setError('')
    try {
      await api.logout()
      setProfile({
        author_id: null,
        authenticated: false,
        mode: 'anonymous',
        username: null,
        display_name: null,
        created_at: null,
        active_sessions: 0,
      })
      await navigate('/forms')
      return true
    } catch (errorValue) {
      setError(formatApiError(errorValue))
      return false
    } finally {
      setLoggingOut(false)
    }
  }

  if (error) return <span className="account-error" title={error}>Ошибка сессии</span>
  if (!profile) return <span className="account-loading">Проверка…</span>

  if (profile.authenticated) {
    return (
      <div className="account-menu">
        <Link className="account-profile-link" to="/profile">
          <span className="account-avatar">{(profile.display_name || profile.username || '?')[0].toUpperCase()}</span>
          <span>{profile.display_name || profile.username}</span>
        </Link>
        <button className="account-logout" type="button" onClick={() => request({ kind: 'logout', run: logout })} disabled={loggingOut}>
          {loggingOut ? 'Выход…' : 'Выйти'}
        </button>
      </div>
    )
  }

  return (
    <div className="account-menu anonymous-menu">
      <span className="anonymous-label">Анонимный режим</span>
      <Link className="account-auth-link" to="/login">Войти</Link>
      <Link className="account-register-link" to="/register">Регистрация</Link>
    </div>
  )
}
