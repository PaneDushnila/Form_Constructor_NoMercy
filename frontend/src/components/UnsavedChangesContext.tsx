import { createContext, useContext, useMemo, useRef, type ReactNode } from 'react'

export type GuardedAction = {
  kind: 'archive' | 'logout'
  run: () => Promise<boolean>
}

type ActionHandler = (action: GuardedAction) => void
type ChangesGuard = {
  request: ActionHandler
  register: (handler: ActionHandler) => () => void
}

const UnsavedChangesContext = createContext<ChangesGuard | null>(null)

export function UnsavedChangesProvider({ children }: { children: ReactNode }) {
  const handler = useRef<ActionHandler | null>(null)
  const guard = useMemo<ChangesGuard>(() => ({
    request(action) {
      if (handler.current) handler.current(action)
      else void action.run()
    },
    register(nextHandler) {
      handler.current = nextHandler
      return () => {
        if (handler.current === nextHandler) handler.current = null
      }
    },
  }), [])
  return <UnsavedChangesContext.Provider value={guard}>{children}</UnsavedChangesContext.Provider>
}

export function useChangesGuard() {
  const guard = useContext(UnsavedChangesContext)
  if (!guard) throw new Error('UnsavedChangesProvider is missing')
  return guard
}
