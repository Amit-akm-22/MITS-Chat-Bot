import React, { useState, useEffect } from 'react'
import { BarChart3, TrendingUp, TrendingDown, Users, MessageSquare, Clock, ThumbsUp } from 'lucide-react'

export default function AnalyticsPanel({ authFetch }) {
  const [stats, setStats] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    loadAnalytics()
  }, [])

  const loadAnalytics = async () => {
    setLoading(true)
    try {
      const res = await authFetch('/api/admin/analytics')
      if (res.ok) setStats(await res.json())
    } catch (e) {
      console.error(e)
    } finally {
      setLoading(false)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="w-8 h-8 border-2 border-mits-500/30 border-t-mits-500 rounded-full animate-spin" />
      </div>
    )
  }

  if (!stats) {
    return (
      <div className="text-center py-16 text-gray-500 text-sm">Failed to load analytics</div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between mb-2">
        <div>
          <h3 className="text-sm font-semibold text-white">System Analytics</h3>
          <p className="text-xs text-gray-400">Detailed usage and performance metrics</p>
        </div>
        <button
          onClick={loadAnalytics}
          className="px-3 py-1.5 rounded-lg bg-white/[0.04] hover:bg-white/[0.08] border border-white/[0.06] text-xs font-medium text-gray-300 transition-all"
        >
          Refresh
        </button>
      </div>

      {/* Primary Stats */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-5">
          <div className="flex items-center gap-3 mb-2">
            <MessageSquare className="w-5 h-5 text-blue-400" />
            <span className="text-sm font-medium text-gray-300">Total Chats</span>
          </div>
          <p className="text-2xl font-bold text-white">{stats.total_chats}</p>
        </div>
        
        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-5">
          <div className="flex items-center gap-3 mb-2">
            <Users className="w-5 h-5 text-emerald-400" />
            <span className="text-sm font-medium text-gray-300">Total Users</span>
          </div>
          <p className="text-2xl font-bold text-white">{stats.total_users}</p>
        </div>

        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-5">
          <div className="flex items-center gap-3 mb-2">
            <Clock className="w-5 h-5 text-amber-400" />
            <span className="text-sm font-medium text-gray-300">Avg Response Time</span>
          </div>
          <p className="text-2xl font-bold text-white">
            {stats.avg_response_time_ms ? `${Math.round(stats.avg_response_time_ms)}ms` : '—'}
          </p>
        </div>

        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-5">
          <div className="flex items-center gap-3 mb-2">
            <ThumbsUp className="w-5 h-5 text-rose-400" />
            <span className="text-sm font-medium text-gray-300">Helpful Rate</span>
          </div>
          <p className="text-2xl font-bold text-white">
            {stats.helpful_percentage != null ? `${stats.helpful_percentage.toFixed(1)}%` : '—'}
          </p>
        </div>
      </div>

      {/* Breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
          <h4 className="text-sm font-semibold text-gray-300 mb-4">Feedback Breakdown</h4>
          <div className="space-y-4">
            <div>
              <div className="flex justify-between text-xs mb-1">
                <span className="text-emerald-400">Helpful ({stats.total_helpful})</span>
                <span className="text-gray-400">
                  {stats.total_feedback ? Math.round((stats.total_helpful / stats.total_feedback) * 100) : 0}%
                </span>
              </div>
              <div className="h-2 bg-white/[0.04] rounded-full overflow-hidden">
                <div 
                  className="h-full bg-emerald-500 rounded-full" 
                  style={{ width: `${stats.total_feedback ? (stats.total_helpful / stats.total_feedback) * 100 : 0}%` }}
                />
              </div>
            </div>
            
            <div>
              <div className="flex justify-between text-xs mb-1">
                <span className="text-rose-400">Not Helpful ({stats.total_not_helpful})</span>
                <span className="text-gray-400">
                  {stats.total_feedback ? Math.round((stats.total_not_helpful / stats.total_feedback) * 100) : 0}%
                </span>
              </div>
              <div className="h-2 bg-white/[0.04] rounded-full overflow-hidden">
                <div 
                  className="h-full bg-rose-500 rounded-full" 
                  style={{ width: `${stats.total_feedback ? (stats.total_not_helpful / stats.total_feedback) * 100 : 0}%` }}
                />
              </div>
            </div>
            
            <p className="text-xs text-gray-500 pt-2 border-t border-white/[0.06]">
              Total Feedback Received: {stats.total_feedback}
            </p>
          </div>
        </div>

        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
          <h4 className="text-sm font-semibold text-gray-300 mb-4">Content Stats</h4>
          <div className="space-y-3 text-sm">
            <div className="flex justify-between items-center py-2 border-b border-white/[0.04]">
              <span className="text-gray-400">Total Indexed Documents</span>
              <span className="font-semibold">{stats.total_documents}</span>
            </div>
            <div className="flex justify-between items-center py-2 border-b border-white/[0.04]">
              <span className="text-gray-400">Total FAQs</span>
              <span className="font-semibold">{stats.total_faqs}</span>
            </div>
            <div className="flex justify-between items-center py-2 border-b border-white/[0.04]">
              <span className="text-gray-400">Total Tokens Generated</span>
              <span className="font-semibold">{stats.total_tokens_generated || '—'}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
