import { useEffect, useId, useRef } from 'react'

export default function UnsavedChangesDialog({
  open,
  action,
  busy,
  error,
  onSave,
  onDiscard,
  onCancel,
}: {
  open: boolean
  action: 'leave' | 'archive' | 'logout'
  busy: boolean
  error: string
  onSave: () => void
  onDiscard: () => void
  onCancel: () => void
}) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const descriptionId = useId()

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
    return () => dialog.close()
  }, [open])

  return (
    <dialog
      ref={dialogRef}
      className="unsaved-dialog"
      aria-labelledby={titleId}
      aria-describedby={descriptionId}
      onCancel={event => {
        event.preventDefault()
        if (!busy) onCancel()
      }}
      onKeyDown={event => {
        if (event.key === 'Escape') {
          event.preventDefault()
          if (!busy) onCancel()
        }
      }}
    >
      <h2 id={titleId}>Сохранить изменения?</h2>
      <p id={descriptionId}>
        {action === 'archive'
          ? 'В форме есть несохранённые изменения. Сохраните их перед архивированием или архивируйте последнюю сохранённую версию.'
          : action === 'logout'
            ? 'В форме есть несохранённые изменения. Сохраните их перед выходом из аккаунта, чтобы не потерять правки.'
            : 'В форме есть несохранённые изменения. Сохраните их перед уходом, чтобы не потерять правки.'}
      </p>
      {error && <div className="editor-validation" role="alert">{error}</div>}
      <div className="unsaved-dialog-actions">
        <button className="button secondary" type="button" onClick={onCancel} disabled={busy} autoFocus>
          Остаться
        </button>
        <button className="button danger" type="button" onClick={onDiscard} disabled={busy}>
          {action === 'archive' ? 'Архивировать без сохранения' : 'Выйти без сохранения'}
        </button>
        <button className="button primary" type="button" onClick={onSave} disabled={busy}>
          {busy ? 'Сохранение…' : action === 'archive' ? 'Сохранить и архивировать' : 'Сохранить и выйти'}
        </button>
      </div>
    </dialog>
  )
}
