import type { ReactNode } from 'react'
import {
  createBrowserRouter,
  createRoutesFromElements,
  Link,
  Navigate,
  Outlet,
  Route,
  RouterProvider,
} from 'react-router-dom'
import AccountMenu from './components/AccountMenu'
import PublicLinkButton from './components/PublicLinkButton'
import { UnsavedChangesProvider } from './components/UnsavedChangesContext'
import AuthPage from './pages/Auth'
import Dashboard from './pages/Dashboard'
import Editor from './pages/Editor'
import Profile from './pages/Profile'
import PublicFormPage from './pages/PublicForm'
import Results from './pages/Results'

export function Shell({ children }: { children: ReactNode }) {
  return (
    <div className="app-shell">
      <header className="topbar">
        <Link to="/forms" className="brand">
          <span className="brand-mark">✦</span> NMForms
        </Link>
        <span className="topbar-note">Конструктор форм</span>
        <div className="topbar-actions">
          <PublicLinkButton />
          <AccountMenu />
        </div>
      </header>
      {children}
    </div>
  )
}

const router = createBrowserRouter(
  createRoutesFromElements(
    <Route element={<UnsavedChangesProvider><Shell><Outlet /></Shell></UnsavedChangesProvider>}>
      <Route path="/forms" element={<Dashboard />} />
      <Route path="/forms/:formId/edit" element={<Editor />} />
      <Route path="/forms/:formId/results" element={<Results />} />
      <Route path="/forms/:formId/results/:submissionId" element={<Results />} />
      <Route path="/login" element={<AuthPage mode="login" />} />
      <Route path="/register" element={<AuthPage mode="register" />} />
      <Route path="/profile" element={<Profile />} />
      <Route path="/f/:slug" element={<PublicFormPage />} />
      <Route path="*" element={<Navigate to="/forms" replace />} />
    </Route>,
  ),
)

export default function App() {
  return <RouterProvider router={router} />
}
