"use client";

import { useEffect, useState } from "react";
import { Activity, Clock, MessageSquare, ThumbsUp, Layers, RefreshCw, AlertTriangle, ShieldCheck, Database, Cpu, CheckCircle2, AlertCircle } from "lucide-react";
import { getApiUrl } from "@/lib/api-config";

interface ChatLogInfo {
  id: string;
  question: string;
  answer: string;
  intent: string;
  confidence: number;
  response_time_ms: number;
  was_helpful: boolean | null;
  created_at: string;
}

interface AnalyticsData {
  total_chats: number;
  total_documents: number;
  avg_response_time_ms: number;
  helpful_percentage: number;
  avg_confidence: number;
  hallucination_rate: number;
  top_categories: { name: string; count: number }[];
  recent_chats: ChatLogInfo[];
  system_health: {
    database: string;
    redis: string;
    ollama: string;
  };
}

export function AnalyticsPanel({ token }: { token: string }) {
  const [data, setData] = useState<AnalyticsData | null>(null);
  const [loading, setLoading] = useState(true);

  const fetchAnalytics = async () => {
    setLoading(true);
    try {
      const res = await fetch(getApiUrl("/admin/analytics"), {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        setData(await res.json());
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchAnalytics();
  }, [token]);

  if (loading && !data) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-blue-600" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Platform Analytics</h2>
          <p className="text-slate-500 text-sm mt-1">Comprehensive system performance and user engagement metrics</p>
        </div>
        <button
          onClick={fetchAnalytics}
          className="flex items-center gap-2 px-4 py-2 bg-white border border-slate-200 text-slate-600 rounded-lg hover:bg-slate-50 transition-colors text-sm font-medium shadow-sm"
        >
          <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {/* System Health Banner */}
      <div className="bg-slate-900 rounded-xl p-4 flex flex-wrap gap-6 items-center shadow-md">
        <div className="text-white text-sm font-semibold flex items-center gap-2 border-r border-slate-700 pr-6">
          <ShieldCheck className="w-5 h-5 text-emerald-400" /> System Health
        </div>
        <HealthPill name="PostgreSQL (pgvector)" status={data?.system_health.database} icon={<Database className="w-4 h-4" />} />
        <HealthPill name="Redis (Memory)" status={data?.system_health.redis} icon={<Layers className="w-4 h-4" />} />
        <HealthPill name="Ollama (LLM)" status={data?.system_health.ollama} icon={<Cpu className="w-4 h-4" />} />
      </div>

      {/* Key Metrics */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
        <StatCard title="Total Chats" value={data?.total_chats ?? 0} icon={<MessageSquare className="w-5 h-5 text-blue-600" />} />
        <StatCard title="Indexed Docs" value={data?.total_documents ?? 0} icon={<Layers className="w-5 h-5 text-indigo-600" />} />
        <StatCard title="Avg Latency" value={`${((data?.avg_response_time_ms ?? 0) / 1000).toFixed(2)}s`} icon={<Clock className="w-5 h-5 text-amber-600" />} />
        <StatCard title="Helpful Rating" value={data ? `${data.helpful_percentage.toFixed(1)}%` : "—"} icon={<ThumbsUp className="w-5 h-5 text-emerald-600" />} />
        <StatCard title="Avg Confidence" value={`${((data?.avg_confidence ?? 0) * 100).toFixed(1)}%`} icon={<ShieldCheck className="w-5 h-5 text-teal-600" />} />
        <StatCard title="Hallucination Risk" value={data ? `${data.hallucination_rate.toFixed(1)}%` : "—"} icon={<AlertTriangle className="w-5 h-5 text-red-600" />} danger={data != null && data.hallucination_rate > 5} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 mt-8">
        {/* Categories */}
        <div className="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm lg:col-span-1">
          <h3 className="text-sm font-bold text-slate-800 uppercase tracking-wider mb-4 flex items-center gap-2">
            <Activity className="w-4 h-4 text-blue-500" />
            Top Query Categories
          </h3>
          <div className="space-y-4">
            {data?.top_categories?.map((cat, i) => (
              <div key={i} className="flex items-center justify-between">
                <span className="text-sm font-medium text-slate-600 capitalize">{cat.name}</span>
                <div className="flex items-center gap-3">
                  <div className="w-32 h-2 bg-slate-100 rounded-full overflow-hidden">
                    <div
                      className="h-full bg-blue-500 rounded-full"
                      style={{
                        width: `${Math.max(5, (cat.count / Math.max(...data.top_categories.map(c => c.count))) * 100)}%`
                      }}
                    />
                  </div>
                  <span className="text-xs font-semibold text-slate-900 w-6 text-right">{cat.count}</span>
                </div>
              </div>
            ))}
            {(!data?.top_categories || data.top_categories.length === 0) && (
              <p className="text-slate-400 text-sm text-center py-4">No data available yet.</p>
            )}
          </div>
        </div>

        {/* Recent Chats Table */}
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm lg:col-span-2 overflow-hidden flex flex-col">
          <div className="p-6 border-b border-slate-100 flex justify-between items-center bg-slate-50/50">
            <h3 className="text-sm font-bold text-slate-800 uppercase tracking-wider flex items-center gap-2">
              <MessageSquare className="w-4 h-4 text-indigo-500" />
              Recent Conversations
            </h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-100 text-xs uppercase tracking-wider text-slate-500">
                  <th className="p-4 font-semibold">Query</th>
                  <th className="p-4 font-semibold">Intent</th>
                  <th className="p-4 font-semibold">Conf.</th>
                  <th className="p-4 font-semibold">Latency</th>
                  <th className="p-4 font-semibold text-center">Feedback</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data?.recent_chats?.map((chat) => (
                  <tr key={chat.id} className="hover:bg-slate-50/80 transition-colors">
                    <td className="p-4">
                      <p className="text-sm font-medium text-slate-900 line-clamp-1" title={chat.question}>{chat.question}</p>
                      <p className="text-xs text-slate-500 line-clamp-1 mt-0.5" title={chat.answer}>{chat.answer}</p>
                    </td>
                    <td className="p-4">
                      <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-slate-100 text-slate-600 border border-slate-200 capitalize">
                        {chat.intent}
                      </span>
                    </td>
                    <td className="p-4">
                      <div className="flex items-center gap-1.5">
                        <div className={`w-2 h-2 rounded-full ${chat.confidence > 0.7 ? "bg-emerald-500" : chat.confidence > 0.4 ? "bg-amber-500" : "bg-red-500"}`} />
                        <span className="text-sm text-slate-700">{(chat.confidence * 100).toFixed(0)}%</span>
                      </div>
                    </td>
                    <td className="p-4 text-sm text-slate-600">
                      {chat.response_time_ms < 1000 ? `${chat.response_time_ms}ms` : `${(chat.response_time_ms / 1000).toFixed(1)}s`}
                    </td>
                    <td className="p-4 text-center">
                      {chat.was_helpful === true ? (
                        <ThumbsUp className="w-4 h-4 text-emerald-500 mx-auto" />
                      ) : chat.was_helpful === false ? (
                        <ThumbsUp className="w-4 h-4 text-red-500 mx-auto rotate-180" />
                      ) : (
                        <span className="text-xs text-slate-300">-</span>
                      )}
                    </td>
                  </tr>
                ))}
                {(!data?.recent_chats || data.recent_chats.length === 0) && (
                  <tr>
                    <td colSpan={5} className="p-8 text-center text-slate-400 text-sm">No recent conversations.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}

function StatCard({ title, value, icon, danger }: any) {
  return (
    <div className={`bg-white p-5 rounded-2xl border ${danger ? 'border-red-200 shadow-red-100' : 'border-slate-200'} shadow-sm flex flex-col justify-between relative overflow-hidden`}>
      {danger && <div className="absolute top-0 right-0 w-16 h-16 bg-red-500/10 rounded-bl-full -z-10" />}
      <div className="flex justify-between items-start mb-3">
        <div className={`p-2 rounded-lg ${danger ? 'bg-red-50' : 'bg-slate-50'}`}>{icon}</div>
      </div>
      <div>
        <h4 className="text-slate-500 text-xs font-semibold uppercase tracking-wider mb-1">{title}</h4>
        <div className={`text-2xl font-bold ${danger ? 'text-red-600' : 'text-slate-900'}`}>{value}</div>
      </div>
    </div>
  );
}

function HealthPill({ name, status, icon }: any) {
  // status is undefined while data is loading — show a neutral spinner
  if (status === undefined || status === null) {
    return (
      <div className="flex items-center gap-2 text-sm">
        <span className="text-slate-400 flex items-center gap-1.5">{icon} {name}:</span>
        <span className="flex items-center gap-1 font-medium text-slate-500">
          <svg className="w-3.5 h-3.5 animate-spin" viewBox="0 0 24 24" fill="none">
            <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"/>
            <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z"/>
          </svg>
          CHECKING
        </span>
      </div>
    );
  }
  const isOk = status === "ok";
  return (
    <div className="flex items-center gap-2 text-sm">
      <span className="text-slate-400 flex items-center gap-1.5">{icon} {name}:</span>
      <span
        className={`flex items-center gap-1 font-medium ${
          isOk ? "text-emerald-400" : "text-red-400"
        }`}
        title={status}
      >
        {isOk ? <CheckCircle2 className="w-4 h-4" /> : <AlertCircle className="w-4 h-4" />}
        {isOk ? "OK" : "ERROR"}
      </span>
    </div>
  );
}
