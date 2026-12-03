import { useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { api, formatApiError } from '../api/client'

export default function AuthPage({ mode }: { mode: 'login' | 'register' }) {
  const navigate = useNavigate()
  const location = useLocation()
  const [username, setUsername] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [password, setPassword] = useState('')
  const [passwordConfirmation, setPasswordConfirmation] = useState('')
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [sending, setSending] = useState(false)
  const isRegister = mode === 'register'

  async function waitForAccountSession() {
    for (const delay of [0, 100, 250, 500]) {
      if (delay) await new Promise(resolve => setTimeout(resolve, delay))
      const profile = await api.me()
      if (profile.authenticated) return
    }
    throw new Error('Не удалось подтвердить вход. Повторите попытку.')
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError('')
    setMessage('')
    if (isRegister && password !== passwordConfirmation) {
      setError('Пароли не совпадают')
      return
    }
    setSending(true)
    try {
      if (isRegister) {
        await api.register(username, password, displayName)
        setMessage('Аккаунт создан. Ваши анонимные формы в этом браузере сохранены.')
      } else {
        await api.login(username, password)
      }
      await waitForAccountSession()
      const target = location.state?.from?.pathname || '/forms'
      navigate(target, { replace: true })
    } catch (errorValue) {
      setError(formatApiError(errorValue))
    } finally {
      setSending(false)
    }
  }

  return (
    <main className="page auth-page">
      <div className="auth-card">
        <p className="eyebrow">NMForms</p>
        <h1>{isRegister ? 'Создать аккаунт' : 'Войти в аккаунт'}</h1>
        <p className="auth-lead">
          {isRegister
            ? 'Сохраните доступ к формам и управляйте активными сессиями.'
            : 'Продолжите работу со своими формами.'}
        </p>
        {isRegister && (
          <div className="auth-note">
            Если в этом браузере уже есть анонимные формы, регистрация привяжет их к новому аккаунту.
          </div>
        )}
        {error && <div className="inline-error" role="alert">{error}</div>}
        {message && <div className="auth-success" role="status">{message}</div>}
        <form className="auth-form" onSubmit={submit}>
          <label>
            <span>Username</span>
            <input
              autoComplete="username"
              value={username}
              minLength={3}
              maxLength={32}
              pattern="[A-Za-z0-9][A-Za-z0-9_.-]{2,31}"
              placeholder="например, ivan.petrov"
              required
              onChange={event => setUsername(event.target.value)}
            />
            <small>3–32 символа: латинские буквы, цифры, `_`, `-`, `.`</small>
          </label>
          {isRegister && (
            <label>
              <span>Отображаемое имя</span>
              <input
                autoComplete="name"
                value={displayName}
                maxLength={80}
                placeholder="Как к вам обращаться"
                onChange={event => setDisplayName(event.target.value)}
              />
            </label>
          )}
          <label>
            <span>Пароль</span>
            <input
              type="password"
              autoComplete={isRegister ? 'new-password' : 'current-password'}
              value={password}
              minLength={isRegister ? 8 : 1}
              maxLength={128}
              required
              onChange={event => setPassword(event.target.value)}
            />
            {isRegister && <small>Минимум 8 символов.</small>}
          </label>
          {isRegister && (
            <label>
              <span>Повторите пароль</span>
              <input
                type="password"
                autoComplete="new-password"
                value={passwordConfirmation}
                minLength={8}
                maxLength={128}
                required
                onChange={event => setPasswordConfirmation(event.target.value)}
              />
            </label>
          )}
          <button className="button primary auth-submit" type="submit" disabled={sending}>
            {sending ? 'Подождите…' : isRegister ? 'Зарегистрироваться' : 'Войти'}
          </button>
        </form>
        <p className="auth-switch">
          {isRegister ? 'Уже есть аккаунт?' : 'Ещё нет аккаунта?'}{' '}
          <Link to={isRegister ? '/login' : '/register'}>
            {isRegister ? 'Войти' : 'Зарегистрироваться'}
          </Link>
        </p>
        <Link className="auth-anonymous-link" to="/forms">
          Продолжить анонимно →
        </Link>
      </div>
    </main>
  )
}
