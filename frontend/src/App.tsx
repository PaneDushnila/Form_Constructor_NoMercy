import type { ReactNode } from 'react'
import { Link, Navigate, Route, Routes } from 'react-router-dom'
import Dashboard from './pages/Dashboard'
import Editor from './pages/Editor'
import PublicFormPage from './pages/PublicForm'
import Results from './pages/Results'
import PublicLinkButton from './components/PublicLinkButton'

export function Shell({ children }: { children: ReactNode }) { return <div className="app-shell"><header className="topbar"><Link to="/forms" className="brand"><span className="brand-mark">✦</span> NMForms</Link><span className="topbar-note">Конструктор форм</span><PublicLinkButton /></header>{children}</div> }
export default function App() { return <Shell><Routes><Route path="/forms" element={<Dashboard />} /><Route path="/forms/:formId/edit" element={<Editor />} /><Route path="/forms/:formId/results" element={<Results />} /><Route path="/forms/:formId/results/:submissionId" element={<Results />} /><Route path="/f/:slug" element={<PublicFormPage />} /><Route path="*" element={<Navigate to="/forms" replace />} /></Routes></Shell> }
