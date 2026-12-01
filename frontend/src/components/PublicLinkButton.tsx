import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { copyText } from '../utils/clipboard'

export default function PublicLinkButton() {
  const location = useLocation()
  const [status, setStatus] = useState<'idle' | 'copied' | 'error'>('idle')
  const timeout = useRef<number | undefined>(undefined)
  const isPublicForm = /^\/f\/[A-Za-z0-9_-]+$/.test(location.pathname)

  useEffect(() => {
    return () => {
      if (timeout.current !== undefined) window.clearTimeout(timeout.current)
    }
  }, [])

  if (!isPublicForm) return null

  async function copy() {
    try {
      await copyText(window.location.href)
      setStatus('copied')
    } catch {
      setStatus('error')
    }
    if (timeout.current !== undefined) window.clearTimeout(timeout.current)
    timeout.current = window.setTimeout(() => setStatus('idle'), 2000)
  }

  return (
    <button className="public-link-button" type="button" onClick={copy}>
      {status === 'copied'
        ? 'Ссылка скопирована'
        : status === 'error'
          ? 'Не удалось скопировать'
          : 'Скопировать ссылку'}
    </button>
  )
}
