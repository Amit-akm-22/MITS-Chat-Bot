import React, { useState, useEffect } from 'react'
import {
  LayoutDashboard, FileText, Globe, MessageSquare, BarChart3,
  Heart, LogOut, Settings, Database, ChevronLeft, ChevronRight, Menu, Network
} from 'lucide-react'
import DocumentManager from './DocumentManager'
import WebScraper from './WebScraper'
import FAQManager from './FAQManager'
import AnalyticsPanel from './AnalyticsPanel'
import SystemHealth from './SystemHealth'
import DashboardHome from './DashboardHome'
import KnowledgeGraphPanel from './KnowledgeGraphPanel'

const NAV_ITEMS = [
  { id: 'home', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'documents', label: 'Documents', icon: FileText },
  { id: 'scraper', label: 'Web Scraper', icon: Globe },
  { id: 'faqs', label: 'FAQ Manager', icon: MessageSquare },
  { id: 'graph', label: 'Knowledge Graph', icon: Network },
  { id: 'analytics', label: 'Analytics', icon: BarChart3 },
  { id: 'health', label: 'System Health', icon: Heart },
]

export default function AdminDashboard({ authFetch, onLogout }) {
  const [activePanel, setActivePanel] = useState('home')
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)

  const renderPanel = () => {
    switch (activePanel) {
      case 'home': return <DashboardHome authFetch={authFetch} />
      case 'documents': return <DocumentManager authFetch={authFetch} />
      case 'scraper': return <WebScraper authFetch={authFetch} />
      case 'faqs': return <FAQManager authFetch={authFetch} />
      case 'graph': return <KnowledgeGraphPanel authFetch={authFetch} />
      case 'analytics': return <AnalyticsPanel authFetch={authFetch} />
      case 'health': return <SystemHealth authFetch={authFetch} />
      default: return <DashboardHome authFetch={authFetch} />
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-mits-900 via-[#0c1222] to-[#0a0f1e] text-white flex">
      {/* Mobile overlay */}
      {mobileOpen && (
        <div className="fixed inset-0 bg-black/60 z-40 lg:hidden" onClick={() => setMobileOpen(false)} />
      )}

      {/* Sidebar */}
      <aside className={`
        fixed lg:static inset-y-0 left-0 z-50
        ${collapsed ? 'w-[72px]' : 'w-64'}
        ${mobileOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'}
        bg-white/[0.03] backdrop-blur-xl border-r border-white/[0.06]
        flex flex-col transition-all duration-300
      `}>
        {/* Header */}
        <div className="h-16 flex items-center px-4 border-b border-white/[0.06] gap-3">
          <div className="w-9 h-9 rounded-lg bg-gradient-to-br from-mits-500 to-mits-700 flex items-center justify-center text-white font-bold text-sm flex-shrink-0">
            M
          </div>
          {!collapsed && (
            <div className="min-w-0">
              <p className="text-sm font-semibold text-white truncate">MITS Admin</p>
              <p className="text-[10px] text-gray-500 truncate">Chatbot Dashboard</p>
            </div>
          )}
        </div>

        {/* Nav */}
        <nav className="flex-1 py-4 px-3 space-y-1 overflow-y-auto">
          {NAV_ITEMS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              onClick={() => { setActivePanel(id); setMobileOpen(false) }}
              className={`
                w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium transition-all
                ${activePanel === id
                  ? 'bg-mits-500/15 text-mits-400 shadow-sm'
                  : 'text-gray-400 hover:text-white hover:bg-white/[0.04]'
                }
              `}
              title={collapsed ? label : undefined}
            >
              <Icon className="w-5 h-5 flex-shrink-0" />
              {!collapsed && <span>{label}</span>}
            </button>
          ))}
        </nav>

        {/* Bottom actions */}
        <div className="p-3 border-t border-white/[0.06] space-y-1">
          <button
            onClick={() => setCollapsed(!collapsed)}
            className="w-full hidden lg:flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm text-gray-400 hover:text-white hover:bg-white/[0.04] transition-all"
          >
            {collapsed ? <ChevronRight className="w-5 h-5" /> : <ChevronLeft className="w-5 h-5" />}
            {!collapsed && <span>Collapse</span>}
          </button>
          <button
            onClick={onLogout}
            className="w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm text-red-400 hover:text-red-300 hover:bg-red-500/[0.06] transition-all"
          >
            <LogOut className="w-5 h-5 flex-shrink-0" />
            {!collapsed && <span>Logout</span>}
          </button>
        </div>
      </aside>

      {/* Main */}
      <main className="flex-1 flex flex-col min-w-0">
        {/* Top bar */}
        <header className="h-16 flex items-center px-6 border-b border-white/[0.06] bg-white/[0.02] backdrop-blur-sm gap-4">
          <button onClick={() => setMobileOpen(true)} className="lg:hidden text-gray-400 hover:text-white">
            <Menu className="w-5 h-5" />
          </button>
          <h1 className="text-lg font-semibold">
            {NAV_ITEMS.find(n => n.id === activePanel)?.label || 'Dashboard'}
          </h1>
        </header>

        {/* Content */}
        <div className="flex-1 overflow-y-auto p-6">
          {renderPanel()}
        </div>
      </main>
    </div>
  )
}
