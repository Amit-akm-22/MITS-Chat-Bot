"use client";

import { useState, useEffect, useCallback } from "react";
import { Award, RefreshCw, TrendingUp, TrendingDown, Trash2, User } from "lucide-react";
import { getApiUrl } from "@/lib/api-config";

interface RLEventItem {
  id: string;
  chat_id: string;
  session_id: string;
  user_identifier: string;
  intent: string;
  rating: number;
  reward: number;
  reward_delta: number;
  chunks_affected: number;
  cache_evicted: boolean;
  feedback_text?: string | null;
  created_at?: string | null;
}

interface ChunkRewardItem {
  id: string;
  filename: string;
  rl_reward: number;
  positive_count: number;
  negative_count: number;
  preview: string;
}

interface RLAuditData {
  summary: {
    total_events: number;
    positive_events: number;
    negative_events: number;
    cache_evictions: number;
    avg_reward: number;
  };
  events: RLEventItem[];
  top_rewarded_chunks: ChunkRewardItem[];
  top_penalized_chunks: ChunkRewardItem[];
}

export function RLAuditPanel({ token }: { token: string }) {
  const [data, setData] = useState<RLAuditData | null>(null);
  const [loading, setLoading] = useState(true);

  const fetchAudit = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(getApiUrl("/admin/rl-audit"), {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        setData(await res.json());
      }
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    fetchAudit();
  }, [fetchAudit]);

  if (loading && !data) {
    return <div className="p-6 text-slate-400">Loading RL Rewards & Audit Ledger...</div>;
  }

  const s = data?.summary ?? {
    total_events: 0,
    positive_events: 0,
    negative_events: 0,
    cache_evictions: 0,
    avg_reward: 0,
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-bold text-slate-900 flex items-center gap-2">
            <Award className="w-5 h-5 text-violet-600" />
            RL Rewards &amp; Penalty Audit
          </h2>
          <p className="text-sm text-slate-500">
            Continuous record of user feedback rewards, penalties, chunk adjustments, and cache evictions.
          </p>
        </div>
        <button
          onClick={fetchAudit}
          className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-900 text-white text-sm hover:bg-slate-800"
        >
          <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {/* Summary Cards */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
        <div className="bg-white border border-slate-200 rounded-xl p-4">
          <div className="text-xs text-slate-500">Total RL Events</div>
          <div className="text-2xl font-bold text-slate-900">{s.total_events}</div>
        </div>
        <div className="bg-white border border-emerald-200 rounded-xl p-4">
          <div className="text-xs text-emerald-600 flex items-center gap-1">
            <TrendingUp className="w-3.5 h-3.5" /> Rewards
          </div>
          <div className="text-2xl font-bold text-emerald-700">{s.positive_events}</div>
        </div>
        <div className="bg-white border border-rose-200 rounded-xl p-4">
          <div className="text-xs text-rose-600 flex items-center gap-1">
            <TrendingDown className="w-3.5 h-3.5" /> Penalties
          </div>
          <div className="text-2xl font-bold text-rose-700">{s.negative_events}</div>
        </div>
        <div className="bg-white border border-amber-200 rounded-xl p-4">
          <div className="text-xs text-amber-600 flex items-center gap-1">
            <Trash2 className="w-3.5 h-3.5" /> Cache Evictions
          </div>
          <div className="text-2xl font-bold text-amber-700">{s.cache_evictions}</div>
        </div>
        <div className="bg-white border border-violet-200 rounded-xl p-4">
          <div className="text-xs text-violet-600">Avg Reward</div>
          <div className="text-2xl font-bold text-violet-700">{s.avg_reward}</div>
        </div>
      </div>

      {/* Continuous Event Ledger */}
      <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200 font-semibold text-sm text-slate-800">
          Continuous User Reward / Penalty Ledger
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 text-slate-600 text-xs uppercase">
              <tr>
                <th className="px-4 py-2.5">User</th>
                <th className="px-4 py-2.5">Intent</th>
                <th className="px-4 py-2.5">Rating</th>
                <th className="px-4 py-2.5">Reward / Delta</th>
                <th className="px-4 py-2.5">Chunks</th>
                <th className="px-4 py-2.5">Cache</th>
                <th className="px-4 py-2.5">Text Feedback</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data?.events?.length ? (
                data.events.map((ev) => (
                  <tr key={ev.id} className="hover:bg-slate-50">
                    <td className="px-4 py-2.5 font-medium text-slate-800 flex items-center gap-1.5">
                      <User className="w-3.5 h-3.5 text-slate-400" />
                      {ev.user_identifier}
                    </td>
                    <td className="px-4 py-2.5 text-slate-600">{ev.intent}</td>
                    <td className="px-4 py-2.5">{ev.rating} / 5</td>
                    <td className="px-4 py-2.5">
                      <span
                        className={`px-2 py-0.5 rounded-full text-xs font-semibold ${
                          ev.reward > 0
                            ? "bg-emerald-100 text-emerald-700"
                            : ev.reward < 0
                            ? "bg-rose-100 text-rose-700"
                            : "bg-slate-100 text-slate-600"
                        }`}
                      >
                        {ev.reward > 0 ? `+${ev.reward}` : ev.reward} (Δ{ev.reward_delta >= 0 ? `+${ev.reward_delta}` : ev.reward_delta})
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-slate-600">{ev.chunks_affected}</td>
                    <td className="px-4 py-2.5">
                      {ev.cache_evicted ? (
                        <span className="text-xs font-medium text-amber-700 bg-amber-100 px-2 py-0.5 rounded">Evicted</span>
                      ) : (
                        <span className="text-xs text-slate-400">—</span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-slate-600 max-w-xs truncate">
                      {ev.feedback_text || "—"}
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-400">
                    No RL feedback events recorded yet. Rate a response in the chat UI to see live updates!
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
