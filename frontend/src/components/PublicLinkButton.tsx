import { useState } from 'react'

export default function PublicLinkButton() {
  const [copied, setCopied] = useState(false)
  if (!window.location.pathname.startsWith('/f/')) return null
  async function copy() {
    await navigator.clipboard.writeText(window.location.href)
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1600)
  }
  return <button className="public-link-button" onClick={copy}>{copied ? 'Ссылка скопирована' : 'Скопировать ссылку'}</button>
}
