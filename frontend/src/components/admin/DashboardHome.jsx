import React, { useState, useEffect } from 'react'
import { FileText, Database, MessageSquare, BarChart3, TrendingUp, Clock, Globe } from 'lucide-react'

export default function DashboardHome({ authFetch }) {
  const [stats, setStats] = useState(null)
  const [vectorStats, setVectorStats] = useState(null)
  const [healthStats, setHealthStats] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    loadStats()
  }, [])

  const loadStats = async () => {
    setLoading(true)
    try {
      const [analyticsRes, vectorRes, healthRes] = await Promise.all([
        authFetch('/api/admin/analytics').catch(() => null),
        authFetch('/api/admin/vector-stats').catch(() => null),
        authFetch('/api/health').catch(() => null),
      ])
      if (analyticsRes?.ok) setStats(await analyticsRes.json())
      if (vectorRes?.ok) setVectorStats(await vectorRes.json())
      if (healthRes?.ok) setHealthStats(await healthRes.json())
    } catch (e) {
      console.error(e)
    } finally {
      setLoading(false)
    }
  }

  const cards = [
    {
      label: 'Total Chats',
      value: stats?.total_chats ?? '—',
      icon: MessageSquare,
      color: 'from-blue-500 to-blue-600',
      bg: 'bg-blue-500/10',
    },
    {
      label: 'Documents Indexed',
      value: stats?.total_documents ?? '—',
      icon: FileText,
      color: 'from-emerald-500 to-emerald-600',
      bg: 'bg-emerald-500/10',
    },
    {
      label: 'Vector Chunks',
      value: vectorStats?.total_vectors ?? '—',
      icon: Database,
      color: 'from-violet-500 to-violet-600',
      bg: 'bg-violet-500/10',
    },
    {
      label: 'Avg Response Time',
      value: stats?.avg_response_time_ms ? `${Math.round(stats.avg_response_time_ms)}ms` : '—',
      icon: Clock,
      color: 'from-amber-500 to-amber-600',
      bg: 'bg-amber-500/10',
    },
    {
      label: 'Helpful Rate',
      value: stats?.helpful_percentage != null ? `${stats.helpful_percentage.toFixed(1)}%` : '—',
      icon: TrendingUp,
      color: 'from-rose-500 to-rose-600',
      bg: 'bg-rose-500/10',
    },
    {
      label: 'Index Size',
      value: vectorStats?.index_file_size_mb ? `${vectorStats.index_file_size_mb} MB` : '—',
      icon: Globe,
      color: 'from-cyan-500 to-cyan-600',
      bg: 'bg-cyan-500/10',
    },
  ]

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="w-8 h-8 border-2 border-mits-500/30 border-t-mits-500 rounded-full animate-spin" />
      </div>
    )
  }

  return (
    <div className="space-y-8">
      {/* Stat Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {cards.map((card) => (
          <div
            key={card.label}
            className="bg-white/[0.04] backdrop-blur-sm border border-white/[0.06] rounded-2xl p-5 hover:bg-white/[0.06] transition-all group"
          >
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-medium text-gray-400 uppercase tracking-wide">
                {card.label}
              </span>
              <div className={`w-9 h-9 rounded-xl ${card.bg} flex items-center justify-center`}>
                <card.icon className="w-4 h-4 text-white/70" />
              </div>
            </div>
            <p className="text-2xl font-bold text-white">{card.value}</p>
          </div>
        ))}
      </div>

      {/* Quick Info */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Vector Store Info */}
        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
          <h3 className="text-sm font-semibold text-gray-300 mb-4">Vector Store Details</h3>
          <div className="space-y-3 text-sm">
            <div className="flex justify-between">
              <span className="text-gray-400">Embedding Dimension</span>
              <span className="text-white font-mono">{vectorStats?.dimension ?? '—'}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-gray-400">Total Vectors</span>
              <span className="text-white font-mono">{vectorStats?.total_vectors ?? '—'}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-gray-400">Metadata Entries</span>
              <span className="text-white font-mono">{vectorStats?.metadata_count ?? '—'}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-gray-400">Index File Size</span>
              <span className="text-white font-mono">{vectorStats?.index_file_size_mb ?? '—'} MB</span>
            </div>
          </div>
        </div>

        {/* Quick Actions */}
        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6 flex flex-col justify-center">
          <h3 className="text-sm font-semibold text-gray-300 mb-4">Quick Actions</h3>
          <div className="space-y-3">
            <button
              onClick={loadStats}
              className="w-full py-2.5 rounded-xl bg-mits-500/10 text-mits-400 hover:bg-mits-500/20 border border-mits-500/20 text-sm font-medium transition-all"
            >
              Refresh Stats
            </button>
            <p className="text-xs text-gray-500 text-center">
              Use the sidebar to manage documents, run the scraper, or edit FAQs.
            </p>
          </div>
        </div>
      </div>

      {/* System Health */}
      <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
        <h3 className="text-sm font-semibold text-gray-300 mb-4">System Health & Connections</h3>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-sm">
          <div className="flex flex-col">
            <span className="text-gray-400 mb-1">Ollama LLM</span>
            <span className={`font-mono font-medium ${healthStats?.ollama?.includes('ok') ? 'text-emerald-400' : 'text-red-400'}`}>
              {healthStats?.ollama ?? 'Checking...'}
            </span>
          </div>
          <div className="flex flex-col">
            <span className="text-gray-400 mb-1">ML Embeddings</span>
            <span className={`font-mono font-medium ${healthStats?.ml_model?.includes('ok') ? 'text-emerald-400' : 'text-red-400'}`}>
              {healthStats?.ml_model ?? 'Checking...'}
            </span>
          </div>
          <div className="flex flex-col">
            <span className="text-gray-400 mb-1">Database (MySQL)</span>
            <span className={`font-mono font-medium ${healthStats?.database?.includes('ok') ? 'text-emerald-400' : 'text-red-400'}`}>
              {healthStats?.database ?? 'Checking...'}
            </span>
          </div>
          <div className="flex flex-col">
            <span className="text-gray-400 mb-1">Vector Index</span>
            <span className={`font-mono font-medium ${healthStats?.faiss?.includes('ok') ? 'text-emerald-400' : 'text-red-400'}`}>
              {healthStats?.faiss ?? 'Checking...'}
            </span>
          </div>
        </div>
      </div>
    </div>
  )
}
