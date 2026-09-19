import React, { useState, useEffect } from 'react'
import { Heart, RefreshCw, Database, Server, Cpu, CheckCircle2, AlertCircle } from 'lucide-react'

export default function SystemHealth({ authFetch }) {
  const [vectorStats, setVectorStats] = useState(null)
  const [loading, setLoading] = useState(true)
  const [reindexing, setReindexing] = useState(false)
  const [message, setMessage] = useState(null)

  useEffect(() => {
    loadHealth()
  }, [])

  const loadHealth = async () => {
    setLoading(true)
    try {
      const res = await authFetch('/api/admin/vector-stats')
      if (res.ok) setVectorStats(await res.json())
    } catch (e) {
      console.error(e)
    } finally {
      setLoading(false)
    }
  }

  const handleReindex = async () => {
    if (!confirm('Are you sure you want to completely rebuild the vector index? This may take a while.')) return
    
    setReindexing(true)
    setMessage(null)
    try {
      const res = await authFetch('/api/admin/reindex', { method: 'POST' })
      if (res.ok) {
        const data = await res.json()
        setMessage({ type: 'success', text: `Reindex complete. Processed ${data.chunks_indexed} chunks.` })
        await loadHealth()
      } else {
        setMessage({ type: 'error', text: 'Reindexing failed' })
      }
    } catch (e) {
      setMessage({ type: 'error', text: e.message })
    } finally {
      setReindexing(false)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="w-8 h-8 border-2 border-mits-500/30 border-t-mits-500 rounded-full animate-spin" />
      </div>
    )
  }

  return (
    <div className="space-y-6 max-w-3xl">
      <div className="flex items-center gap-3 mb-6">
        <div className="w-10 h-10 rounded-xl bg-rose-500/10 flex items-center justify-center">
          <Heart className="w-5 h-5 text-rose-400" />
        </div>
        <div>
          <h3 className="text-sm font-semibold text-white">System Health</h3>
          <p className="text-xs text-gray-500">Vector store and service status</p>
        </div>
      </div>

      {/* Message */}
      {message && (
        <div className={`flex items-center gap-2 px-4 py-3 rounded-xl text-sm ${
          message.type === 'success' ? 'bg-emerald-500/10 border border-emerald-500/20 text-emerald-400' : 'bg-red-500/10 border border-red-500/20 text-red-400'
        }`}>
          {message.type === 'success' ? <CheckCircle2 className="w-4 h-4" /> : <AlertCircle className="w-4 h-4" />}
          {message.text}
        </div>
      )}

      {/* Status Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        {/* FAISS Status */}
        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
          <div className="flex items-center gap-2 mb-4">
            <Database className="w-5 h-5 text-violet-400" />
            <h4 className="text-sm font-semibold text-gray-300">FAISS Vector Store</h4>
          </div>
          
          <div className="space-y-3 text-sm">
            <div className="flex justify-between items-center">
              <span className="text-gray-400">Status</span>
              <span className="px-2 py-0.5 rounded-md bg-emerald-500/20 text-emerald-400 text-xs font-medium">Online</span>
            </div>
            <div className="flex justify-between items-center">
              <span className="text-gray-400">Total Vectors</span>
              <span className="font-mono">{vectorStats?.total_vectors ?? 0}</span>
            </div>
            <div className="flex justify-between items-center">
              <span className="text-gray-400">Dimensions</span>
              <span className="font-mono">{vectorStats?.dimension ?? 384}</span>
            </div>
            <div className="flex justify-between items-center">
              <span className="text-gray-400">Index Size</span>
              <span className="font-mono">{vectorStats?.index_file_size_mb ?? 0} MB</span>
            </div>
          </div>
        </div>

        {/* Database Status */}
        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
          <div className="flex items-center gap-2 mb-4">
            <Server className="w-5 h-5 text-blue-400" />
            <h4 className="text-sm font-semibold text-gray-300">MySQL Database</h4>
          </div>
          
          <div className="space-y-3 text-sm">
            <div className="flex justify-between items-center">
              <span className="text-gray-400">Status</span>
              <span className="px-2 py-0.5 rounded-md bg-emerald-500/20 text-emerald-400 text-xs font-medium">Online</span>
            </div>
            <div className="flex justify-between items-center">
              <span className="text-gray-400">Metadata Sync</span>
              {vectorStats?.total_vectors === vectorStats?.metadata_count ? (
                <span className="text-emerald-400 flex items-center gap-1"><CheckCircle2 className="w-4 h-4"/> Synced</span>
              ) : (
                <span className="text-amber-400 flex items-center gap-1"><AlertCircle className="w-4 h-4"/> Mismatch</span>
              )}
            </div>
            <div className="flex justify-between items-center">
              <span className="text-gray-400">Metadata Count</span>
              <span className="font-mono">{vectorStats?.metadata_count ?? 0}</span>
            </div>
          </div>
        </div>
      </div>

      {/* Danger Zone */}
      <div className="bg-red-500/[0.02] border border-red-500/20 rounded-2xl p-6 mt-8">
        <h4 className="text-sm font-semibold text-red-400 mb-2">Danger Zone</h4>
        <p className="text-xs text-gray-400 mb-4">
          Reindexing rebuilds the FAISS vector store entirely from the MySQL database. 
          Use this if search results seem broken or if vectors are out of sync with metadata.
        </p>
        <button
          onClick={handleReindex}
          disabled={reindexing}
          className="px-4 py-2 rounded-xl bg-red-500/10 text-red-400 hover:bg-red-500/20 border border-red-500/20 text-sm font-medium transition-all flex items-center gap-2 disabled:opacity-50"
        >
          {reindexing ? (
            <><RefreshCw className="w-4 h-4 animate-spin" /> Rebuilding Index...</>
          ) : (
            <><RefreshCw className="w-4 h-4" /> Force Reindex</>
          )}
        </button>
      </div>
    </div>
  )
}
