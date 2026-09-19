import React, { useState, useEffect, useCallback } from 'react'
import {
  Network, GitBranch, AlertTriangle, Copy, Activity, Search, RefreshCw, Boxes,
} from 'lucide-react'

// Knowledge Graph Analytics (Phase 7) — stats, top entities, duplicates,
// failed extractions, and a relationship explorer.
export default function KnowledgeGraphPanel({ authFetch }) {
  const [stats, setStats] = useState(null)
  const [topEntities, setTopEntities] = useState([])
  const [duplicates, setDuplicates] = useState([])
  const [failures, setFailures] = useState([])
  const [loading, setLoading] = useState(true)
  const [maintMsg, setMaintMsg] = useState(null)

  // Relationship explorer state
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [selected, setSelected] = useState(null)

  const loadAll = useCallback(async () => {
    setLoading(true)
    try {
      const [s, t, d, f] = await Promise.all([
        authFetch('/api/admin/graph/stats').catch(() => null),
        authFetch('/api/admin/graph/top-entities?limit=15').catch(() => null),
        authFetch('/api/admin/graph/duplicates?limit=25').catch(() => null),
        authFetch('/api/admin/graph/failed-extractions?limit=25').catch(() => null),
      ])
      if (s?.ok) setStats(await s.json())
      if (t?.ok) setTopEntities(await t.json())
      if (d?.ok) setDuplicates(await d.json())
      if (f?.ok) setFailures(await f.json())
    } catch (e) {
      console.error(e)
    } finally {
      setLoading(false)
    }
  }, [authFetch])

  useEffect(() => { loadAll() }, [loadAll])

  const runMaintenance = async () => {
    setMaintMsg('Starting…')
    try {
      const res = await authFetch('/api/admin/graph/maintenance', { method: 'POST' })
      const data = await res.json()
      setMaintMsg(data.message || 'Maintenance triggered')
    } catch {
      setMaintMsg('Failed to trigger maintenance')
    }
  }

  const search = async (e) => {
    e?.preventDefault()
    if (query.trim().length < 2) return
    try {
      const res = await authFetch(`/api/admin/graph/search?q=${encodeURIComponent(query)}`)
      if (res.ok) setResults(await res.json())
    } catch (e) { console.error(e) }
  }

  const openEntity = async (id) => {
    try {
      const res = await authFetch(`/api/admin/graph/entity/${id}`)
      if (res.ok) setSelected(await res.json())
    } catch (e) { console.error(e) }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="w-8 h-8 border-2 border-mits-500/30 border-t-mits-500 rounded-full animate-spin" />
      </div>
    )
  }

  const health = stats?.health_score ?? 0
  const healthColor = health >= 75 ? 'text-emerald-400' : health >= 45 ? 'text-amber-400' : 'text-red-400'

  const cards = [
    { label: 'Entities', value: stats?.total_entities ?? '—', icon: Boxes, bg: 'bg-blue-500/10' },
    { label: 'Relationships', value: stats?.total_relationships ?? '—', icon: GitBranch, bg: 'bg-violet-500/10' },
    { label: 'Orphans', value: stats?.orphan_count ?? '—', icon: Network, bg: 'bg-amber-500/10' },
    { label: 'Duplicate Candidates', value: stats?.duplicate_candidates ?? '—', icon: Copy, bg: 'bg-rose-500/10' },
    { label: 'Failed Extractions', value: stats?.failed_extractions ?? '—', icon: AlertTriangle, bg: 'bg-red-500/10' },
  ]

  return (
    <div className="space-y-8">
      {/* Header actions */}
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div className="flex items-center gap-3">
          <div className="text-right">
            <p className="text-xs text-gray-400 uppercase tracking-wide">Graph Health</p>
            <p className={`text-3xl font-bold ${healthColor}`}>{health}<span className="text-base text-gray-500">/100</span></p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {maintMsg && <span className="text-xs text-gray-400">{maintMsg}</span>}
          <button onClick={runMaintenance}
            className="flex items-center gap-2 px-3 py-2 rounded-xl bg-mits-500/10 text-mits-400 hover:bg-mits-500/20 border border-mits-500/20 text-sm font-medium transition-all">
            <Activity className="w-4 h-4" /> Run Maintenance
          </button>
          <button onClick={loadAll}
            className="flex items-center gap-2 px-3 py-2 rounded-xl bg-white/[0.04] text-gray-300 hover:bg-white/[0.08] border border-white/[0.06] text-sm font-medium transition-all">
            <RefreshCw className="w-4 h-4" /> Refresh
          </button>
        </div>
      </div>

      {/* Stat cards */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-4">
        {cards.map((c) => (
          <div key={c.label} className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-5">
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-medium text-gray-400 uppercase tracking-wide">{c.label}</span>
              <div className={`w-9 h-9 rounded-xl ${c.bg} flex items-center justify-center`}>
                <c.icon className="w-4 h-4 text-white/70" />
              </div>
            </div>
            <p className="text-2xl font-bold text-white">{c.value}</p>
          </div>
        ))}
      </div>

      {/* Entity / relationship type breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
          <h3 className="text-sm font-semibold text-gray-300 mb-4">Entities by Type</h3>
          <div className="space-y-2">
            {(stats?.entities_by_type || []).map((row) => (
              <div key={row.type} className="flex items-center justify-between text-sm">
                <span className="text-gray-400 capitalize">{row.type.replace(/_/g, ' ')}</span>
                <span className="text-white font-mono">{row.count}</span>
              </div>
            ))}
            {(stats?.entities_by_type || []).length === 0 && (
              <p className="text-xs text-gray-500">No entities yet. Run the graph backfill.</p>
            )}
          </div>
        </div>
        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
          <h3 className="text-sm font-semibold text-gray-300 mb-4">Relationships by Type</h3>
          <div className="space-y-2">
            {(stats?.relationships_by_type || []).map((row) => (
              <div key={row.type} className="flex items-center justify-between text-sm">
                <span className="text-gray-400 capitalize">{row.type.replace(/_/g, ' ')}</span>
                <span className="text-white font-mono">{row.count}</span>
              </div>
            ))}
            {(stats?.relationships_by_type || []).length === 0 && (
              <p className="text-xs text-gray-500">No relationships yet.</p>
            )}
          </div>
        </div>
      </div>

      {/* Relationship Explorer */}
      <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
        <h3 className="text-sm font-semibold text-gray-300 mb-4">Relationship Explorer</h3>
        <form onSubmit={search} className="flex gap-2 mb-4">
          <div className="flex-1 relative">
            <Search className="w-4 h-4 text-gray-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search an entity (e.g. Artificial Intelligence, IoT Department)…"
              className="w-full pl-9 pr-3 py-2.5 rounded-xl bg-white/[0.04] border border-white/[0.08] text-sm text-white placeholder-gray-500 focus:outline-none focus:border-mits-500/40"
            />
          </div>
          <button type="submit" className="px-4 py-2.5 rounded-xl bg-mits-500/10 text-mits-400 border border-mits-500/20 text-sm font-medium hover:bg-mits-500/20">
            Search
          </button>
        </form>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {/* Results */}
          <div className="space-y-1 max-h-72 overflow-y-auto">
            {results.map((r) => (
              <button key={r.id} onClick={() => openEntity(r.id)}
                className={`w-full text-left px-3 py-2 rounded-lg text-sm transition-all ${selected?.id === r.id ? 'bg-mits-500/15 text-mits-300' : 'text-gray-300 hover:bg-white/[0.04]'}`}>
                <span className="font-medium">{r.name}</span>
                <span className="ml-2 text-[10px] uppercase tracking-wide text-gray-500">{r.type}</span>
              </button>
            ))}
            {results.length === 0 && <p className="text-xs text-gray-500 px-3 py-2">No results yet — search above.</p>}
          </div>

          {/* Selected entity detail */}
          <div className="bg-white/[0.02] border border-white/[0.06] rounded-xl p-4 min-h-[12rem]">
            {selected ? (
              <>
                <div className="mb-3">
                  <p className="text-base font-semibold text-white">{selected.name}</p>
                  <p className="text-xs text-gray-500">
                    {selected.type} · degree {selected.degree} · {selected.mention_count} mentions
                  </p>
                </div>
                <div className="space-y-1.5 max-h-56 overflow-y-auto">
                  {selected.relationships.map((rel) => (
                    <div key={rel.id} className="text-sm text-gray-300 flex items-center gap-2">
                      <span className={`text-[10px] px-1.5 py-0.5 rounded ${rel.direction === 'outgoing' ? 'bg-blue-500/15 text-blue-300' : 'bg-emerald-500/15 text-emerald-300'}`}>
                        {rel.direction === 'outgoing' ? '→' : '←'}
                      </span>
                      <span className="text-gray-400">{rel.relationship_type.replace(/_/g, ' ')}</span>
                      <span className="font-medium text-white truncate">{rel.neighbor.name}</span>
                    </div>
                  ))}
                  {selected.relationships.length === 0 && (
                    <p className="text-xs text-gray-500">This entity has no relationships (orphan).</p>
                  )}
                </div>
              </>
            ) : (
              <p className="text-xs text-gray-500">Select an entity to see its relationships.</p>
            )}
          </div>
        </div>
      </div>

      {/* Top connected + Failed extractions */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
          <h3 className="text-sm font-semibold text-gray-300 mb-4">Top Connected Entities</h3>
          <div className="space-y-2">
            {topEntities.map((e) => (
              <button key={e.id} onClick={() => openEntity(e.id)}
                className="w-full flex items-center justify-between text-sm hover:bg-white/[0.04] rounded-lg px-2 py-1.5 transition-all">
                <span className="text-gray-300 truncate">
                  {e.name} <span className="text-[10px] uppercase text-gray-500 ml-1">{e.type}</span>
                </span>
                <span className="text-white font-mono text-xs">{e.degree} links</span>
              </button>
            ))}
            {topEntities.length === 0 && <p className="text-xs text-gray-500">No entities yet.</p>}
          </div>
        </div>

        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
          <h3 className="text-sm font-semibold text-gray-300 mb-4">
            Duplicate Candidates {duplicates.length > 0 && <span className="text-rose-400">({duplicates.length})</span>}
          </h3>
          <div className="space-y-2 max-h-64 overflow-y-auto">
            {duplicates.map((d, i) => (
              <div key={i} className="text-sm flex items-center justify-between gap-2">
                <span className="text-gray-300 truncate">
                  {d.keep?.name} <span className="text-gray-600">≈</span> {d.drop?.name}
                </span>
                <span className="text-[10px] font-mono text-gray-500">{d.similarity}</span>
              </div>
            ))}
            {duplicates.length === 0 && <p className="text-xs text-gray-500">No duplicate candidates — graph is clean.</p>}
          </div>
        </div>
      </div>

      {/* Failed extractions table */}
      {failures.length > 0 && (
        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
          <h3 className="text-sm font-semibold text-gray-300 mb-4">Failed Extractions</h3>
          <div className="space-y-2 max-h-64 overflow-y-auto">
            {failures.map((f) => (
              <div key={f.id} className="text-xs border-b border-white/[0.04] pb-2">
                <span className="text-gray-500 font-mono">chunk {f.chunk_id?.slice(0, 8)}…</span>
                <span className="text-red-400 ml-2">{f.error}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
