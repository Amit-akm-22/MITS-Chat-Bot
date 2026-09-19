import React from 'react'
import { Routes, Route, Navigate } from 'react-router-dom'
import { AnimatedAIChat } from './components/ui/animated-ai-chat'
import { useAdmin } from './hooks/useAdmin'
import AdminLogin from './components/admin/AdminLogin'
import AdminDashboard from './components/admin/AdminDashboard'
import DeveloperPage from './components/DeveloperPage'
import NotFoundPage from './components/NotFoundPage'

function AdminRoute() {
  const { isAuthenticated, loading, error, login, logout, authFetch } = useAdmin()

  if (!isAuthenticated) {
    return <AdminLogin onLogin={login} loading={loading} error={error} />
  }

  return <AdminDashboard authFetch={authFetch} onLogout={logout} />
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<AnimatedAIChat />} />
      <Route path="/admin/*" element={<AdminRoute />} />
      <Route path="/developer" element={<DeveloperPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  )
}
