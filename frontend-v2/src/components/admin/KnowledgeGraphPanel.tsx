"use client";

import { useEffect, useState, useCallback } from "react";
import {
  Network, GitBranch, AlertTriangle, Copy, Activity, Search, RefreshCw, Boxes,
} from "lucide-react";
import { getApiUrl } from "@/lib/api-config";

interface GraphStats {
  total_entities: number;
  total_relationships: number;
  orphan_count: number;
  duplicate_candidates: number;
  failed_extractions: number;
  total_extractions: number;
  health_score: number;
  entities_by_type: { type: string; count: number }[];
  relationships_by_type: { type: string; count: number }[];
  entity_growth: { date: string; count: number }[];
}
interface TopEntity { id: string; name: string; type: string; mention_count: number; degree: number; }
interface DupPair { type: string; similarity: number; keep: { name: string }; drop: { name: string }; }
interface FailRow { id: string; chunk_id: string; document_id: string | null; model_used: string; error: string; }
interface EntityRel {
  id: string; direction: "outgoing" | "incoming"; relationship_type: string;
  confidence: number; neighbor: { id: string; name: string; type: string | null };
}
interface EntityDetail {
  id: string; name: string; type: string; canonical_name: string; aliases: string[];
  mention_count: number; degree: number; relationships: EntityRel[];
}
interface SearchHit { id: string; name: string; type: string; mention_count: number; }

export function KnowledgeGraphPanel({ token }: { token: string }) {
  const [stats, setStats] = useState<GraphStats | null>(null);
  const [top, setTop] = useState<TopEntity[]>([]);
  const [dups, setDups] = useState<DupPair[]>([]);
  const [fails, setFails] = useState<FailRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [maintMsg, setMaintMsg] = useState<string | null>(null);

  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchHit[]>([]);
  const [selected, setSelected] = useState<EntityDetail | null>(null);

  const authHeaders = { Authorization: `Bearer ${token}` };

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [s, t, d, f] = await Promise.all([
        fetch(getApiUrl("/admin/graph/stats"), { headers: authHeaders }),
        fetch(getApiUrl("/admin/graph/top-entities?limit=15"), { headers: authHeaders }),
        fetch(getApiUrl("/admin/graph/duplicates?limit=25"), { headers: authHeaders }),
        fetch(getApiUrl("/admin/graph/failed-extractions?limit=25"), { headers: authHeaders }),
      ]);
      if (s.ok) setStats(await s.json());
      if (t.ok) setTop(await t.json());
      if (d.ok) setDups(await d.json());
      if (f.ok) setFails(await f.json());
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  useEffect(() => { loadAll(); }, [loadAll]);

  const runMaintenance = async () => {
    setMaintMsg("Starting…");
    try {
      const res = await fetch(getApiUrl("/admin/graph/maintenance"), { method: "POST", headers: authHeaders });
      const data = await res.json();
      setMaintMsg(data.message || "Maintenance triggered");
    } catch {
      setMaintMsg("Failed to trigger maintenance");
    }
  };

  const search = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (query.trim().length < 2) return;
    try {
      const res = await fetch(getApiUrl(`/admin/graph/search?q=${encodeURIComponent(query)}`), { headers: authHeaders });
      if (res.ok) setResults(await res.json());
    } catch (e) { console.error(e); }
  };

  const openEntity = async (id: string) => {
    try {
      const res = await fetch(getApiUrl(`/admin/graph/entity/${id}`), { headers: authHeaders });
      if (res.ok) setSelected(await res.json());
    } catch (e) { console.error(e); }
  };

  if (loading && !stats) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-blue-600" />
      </div>
    );
  }

  const health = stats?.health_score ?? 0;
  const healthColor = health >= 75 ? "text-emerald-600" : health >= 45 ? "text-amber-600" : "text-red-600";

  const cards = [
    { label: "Entities", value: stats?.total_entities ?? "—", icon: Boxes, color: "text-blue-600 bg-blue-50" },
    { label: "Relationships", value: stats?.total_relationships ?? "—", icon: GitBranch, color: "text-indigo-600 bg-indigo-50" },
    { label: "Orphans", value: stats?.orphan_count ?? "—", icon: Network, color: "text-amber-600 bg-amber-50" },
    { label: "Duplicate Candidates", value: stats?.duplicate_candidates ?? "—", icon: Copy, color: "text-rose-600 bg-rose-50" },
    { label: "Failed Extractions", value: stats?.failed_extractions ?? "—", icon: AlertTriangle, color: "text-red-600 bg-red-50" },
  ];

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between flex-wrap gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Knowledge Graph Analytics</h2>
          <p className="text-slate-500 text-sm mt-1">Entities, relationships, health, and the relationship explorer.</p>
        </div>
        <div className="flex items-center gap-3">
          <div className="text-right">
            <p className="text-xs uppercase tracking-wide text-slate-400">Health</p>
            <p className={`text-2xl font-bold ${healthColor}`}>{health}<span className="text-sm text-slate-400">/100</span></p>
          </div>
          {maintMsg && <span className="text-xs text-slate-500 max-w-[12rem]">{maintMsg}</span>}
          <button onClick={runMaintenance}
            className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors text-sm font-medium shadow-sm">
            <Activity className="w-4 h-4" /> Run Maintenance
          </button>
          <button onClick={loadAll}
            className="flex items-center gap-2 px-4 py-2 bg-white border border-slate-200 text-slate-600 rounded-lg hover:bg-slate-50 transition-colors text-sm font-medium shadow-sm">
            <RefreshCw className="w-4 h-4" /> Refresh
          </button>
        </div>
      </div>

      {/* Stat cards */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-4">
        {cards.map((c) => (
          <div key={c.label} className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-semibold uppercase tracking-wide text-slate-400">{c.label}</span>
              <div className={`w-9 h-9 rounded-xl flex items-center justify-center ${c.color}`}>
                <c.icon className="w-4 h-4" />
              </div>
            </div>
            <p className="text-2xl font-bold text-slate-900">{c.value}</p>
          </div>
        ))}
      </div>

      {/* Breakdowns */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-700 mb-4">Entities by Type</h3>
          <div className="space-y-2">
            {(stats?.entities_by_type || []).map((r) => (
              <div key={r.type} className="flex justify-between text-sm">
                <span className="text-slate-500 capitalize">{r.type.replace(/_/g, " ")}</span>
                <span className="text-slate-900 font-mono">{r.count}</span>
              </div>
            ))}
            {(stats?.entities_by_type || []).length === 0 && (
              <p className="text-xs text-slate-400">No entities yet — run the graph backfill.</p>
            )}
          </div>
        </div>
        <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-700 mb-4">Relationships by Type</h3>
          <div className="space-y-2">
            {(stats?.relationships_by_type || []).map((r) => (
              <div key={r.type} className="flex justify-between text-sm">
                <span className="text-slate-500 capitalize">{r.type.replace(/_/g, " ")}</span>
                <span className="text-slate-900 font-mono">{r.count}</span>
              </div>
            ))}
            {(stats?.relationships_by_type || []).length === 0 && (
              <p className="text-xs text-slate-400">No relationships yet.</p>
            )}
          </div>
        </div>
      </div>

      {/* Relationship Explorer */}
      <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm">
        <h3 className="text-sm font-semibold text-slate-700 mb-4">Relationship Explorer</h3>
        <form onSubmit={search} className="flex gap-2 mb-4">
          <div className="flex-1 relative">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search an entity (e.g. Artificial Intelligence, IoT Department)…"
              className="w-full pl-9 pr-3 py-2.5 rounded-lg bg-slate-50 border border-slate-200 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:border-blue-400"
            />
          </div>
          <button type="submit" className="px-4 py-2.5 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700">Search</button>
        </form>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="space-y-1 max-h-72 overflow-y-auto">
            {results.map((r) => (
              <button key={r.id} onClick={() => openEntity(r.id)}
                className={`w-full text-left px-3 py-2 rounded-lg text-sm transition-colors ${selected?.id === r.id ? "bg-blue-50 text-blue-700" : "text-slate-700 hover:bg-slate-50"}`}>
                <span className="font-medium">{r.name}</span>
                <span className="ml-2 text-[10px] uppercase tracking-wide text-slate-400">{r.type}</span>
              </button>
            ))}
            {results.length === 0 && <p className="text-xs text-slate-400 px-3 py-2">No results yet — search above.</p>}
          </div>

          <div className="bg-slate-50 border border-slate-200 rounded-xl p-4 min-h-[12rem]">
            {selected ? (
              <>
                <div className="mb-3">
                  <p className="text-base font-semibold text-slate-900">{selected.name}</p>
                  <p className="text-xs text-slate-500">{selected.type} · degree {selected.degree} · {selected.mention_count} mentions</p>
                </div>
                <div className="space-y-1.5 max-h-56 overflow-y-auto">
                  {selected.relationships.map((rel) => (
                    <div key={rel.id} className="text-sm text-slate-700 flex items-center gap-2">
                      <span className={`text-[10px] px-1.5 py-0.5 rounded ${rel.direction === "outgoing" ? "bg-blue-100 text-blue-700" : "bg-emerald-100 text-emerald-700"}`}>
                        {rel.direction === "outgoing" ? "→" : "←"}
                      </span>
                      <span className="text-slate-500">{rel.relationship_type.replace(/_/g, " ")}</span>
                      <span className="font-medium text-slate-900 truncate">{rel.neighbor.name}</span>
                    </div>
                  ))}
                  {selected.relationships.length === 0 && (
                    <p className="text-xs text-slate-400">This entity has no relationships (orphan).</p>
                  )}
                </div>
              </>
            ) : (
              <p className="text-xs text-slate-400">Select an entity to see its relationships.</p>
            )}
          </div>
        </div>
      </div>

      {/* Top connected + duplicates */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-700 mb-4">Top Connected Entities</h3>
          <div className="space-y-1">
            {top.map((e) => (
              <button key={e.id} onClick={() => openEntity(e.id)}
                className="w-full flex items-center justify-between text-sm hover:bg-slate-50 rounded-lg px-2 py-1.5 transition-colors">
                <span className="text-slate-700 truncate">{e.name} <span className="text-[10px] uppercase text-slate-400 ml-1">{e.type}</span></span>
                <span className="text-slate-900 font-mono text-xs">{e.degree} links</span>
              </button>
            ))}
            {top.length === 0 && <p className="text-xs text-slate-400">No entities yet.</p>}
          </div>
        </div>
        <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-700 mb-4">
            Duplicate Candidates {dups.length > 0 && <span className="text-rose-600">({dups.length})</span>}
          </h3>
          <div className="space-y-2 max-h-64 overflow-y-auto">
            {dups.map((d, i) => (
              <div key={i} className="text-sm flex items-center justify-between gap-2">
                <span className="text-slate-700 truncate">{d.keep?.name} <span className="text-slate-400">≈</span> {d.drop?.name}</span>
                <span className="text-[10px] font-mono text-slate-400">{d.similarity}</span>
              </div>
            ))}
            {dups.length === 0 && <p className="text-xs text-slate-400">No duplicate candidates — graph is clean.</p>}
          </div>
        </div>
      </div>

      {/* Failed extractions */}
      {fails.length > 0 && (
        <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-700 mb-4">Failed Extractions</h3>
          <div className="space-y-2 max-h-64 overflow-y-auto">
            {fails.map((f) => (
              <div key={f.id} className="text-xs border-b border-slate-100 pb-2">
                <span className="text-slate-400 font-mono">chunk {f.chunk_id?.slice(0, 8)}…</span>
                <span className="text-red-600 ml-2">{f.error}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
