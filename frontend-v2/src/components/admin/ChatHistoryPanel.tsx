"use strict";
"use client";

import { useEffect, useState } from "react";
import { MessageSquare, Clock, ShieldCheck, ThumbsUp, RefreshCw, ChevronLeft, ChevronRight, Activity, Copy } from "lucide-react";
import ReactMarkdown from "react-markdown";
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
  session_id?: string;
}

export function ChatHistoryPanel({ token }: { token: string }) {
  const [chats, setChats] = useState<ChatLogInfo[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState(1);
  const limit = 50;

  const fetchChats = async (currentPage: number) => {
    setLoading(true);
    try {
      const res = await fetch(getApiUrl(`/admin/chats?limit=${limit}&offset=${(currentPage - 1) * limit}`), {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        setChats(data.chats);
        setTotal(data.total);
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchChats(page);
  }, [page, token]);

  const totalPages = Math.ceil(total / limit);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Chat History</h2>
          <p className="text-slate-500 text-sm mt-1">View all user queries and chatbot responses in detail</p>
        </div>
        <button
          onClick={() => fetchChats(page)}
          className="flex items-center gap-2 px-4 py-2 bg-white border border-slate-200 text-slate-600 rounded-lg hover:bg-slate-50 transition-colors text-sm font-medium shadow-sm"
        >
          <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden flex flex-col">
        <div className="p-6 border-b border-slate-100 flex justify-between items-center bg-slate-50/50">
          <h3 className="text-sm font-bold text-slate-800 uppercase tracking-wider flex items-center gap-2">
            <MessageSquare className="w-4 h-4 text-indigo-500" />
            Complete Conversation Logs ({total})
          </h3>
          <div className="flex items-center gap-2">
            <button
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              disabled={page === 1 || loading}
              className="p-1.5 rounded bg-white border border-slate-200 text-slate-600 hover:bg-slate-50 disabled:opacity-50"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <span className="text-sm font-medium text-slate-600">
              Page {page} of {totalPages || 1}
            </span>
            <button
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              disabled={page === totalPages || totalPages === 0 || loading}
              className="p-1.5 rounded bg-white border border-slate-200 text-slate-600 hover:bg-slate-50 disabled:opacity-50"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
        
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="bg-slate-50 border-b border-slate-100 text-xs uppercase tracking-wider text-slate-500">
                <th className="p-4 font-semibold w-1/3">User Query</th>
                <th className="p-4 font-semibold w-5/12">Chatbot Response</th>
                <th className="p-4 font-semibold">Metadata</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading && chats.length === 0 ? (
                <tr>
                  <td colSpan={3} className="p-8 text-center">
                    <div className="flex justify-center">
                      <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-indigo-600" />
                    </div>
                  </td>
                </tr>
              ) : chats.length > 0 ? (
                chats.map((chat) => (
                  <tr key={chat.id} className="hover:bg-slate-50/50 transition-colors align-top">
                    <td className="p-4">
                      <div className="flex flex-col gap-2">
                        <p className="text-sm font-medium text-slate-900 break-words">{chat.question}</p>
                        <span className="text-xs text-slate-400 font-mono">
                          {new Date(chat.created_at).toLocaleString()}
                        </span>
                      </div>
                    </td>
                    <td className="p-4">
                      <div className="bg-slate-50 p-3 rounded-lg text-sm text-slate-700 break-words border border-slate-100 max-h-64 overflow-y-auto prose prose-sm prose-slate max-w-none">
                        <ReactMarkdown>{chat.answer}</ReactMarkdown>
                      </div>
                    </td>
                    <td className="p-4">
                      <div className="flex flex-col gap-2 text-xs">
                        <div className="flex items-center gap-1.5">
                          <span className="font-semibold text-slate-500 w-16">Intent:</span>
                          <span className="inline-flex items-center px-2 py-0.5 rounded font-medium bg-indigo-50 text-indigo-600 border border-indigo-100 capitalize">
                            {chat.intent}
                          </span>
                        </div>
                        <div className="flex items-center gap-1.5">
                          <span className="font-semibold text-slate-500 w-16">Conf:</span>
                          <div className={`flex items-center gap-1 font-medium ${chat.confidence > 0.7 ? "text-emerald-600" : chat.confidence > 0.4 ? "text-amber-600" : "text-red-600"}`}>
                            <ShieldCheck className="w-3.5 h-3.5" />
                            {(chat.confidence * 100).toFixed(0)}%
                          </div>
                        </div>
                        <div className="flex items-center gap-1.5">
                          <span className="font-semibold text-slate-500 w-16">Latency:</span>
                          <span className="text-slate-600 flex items-center gap-1">
                            <Clock className="w-3 h-3 text-slate-400" />
                            {chat.response_time_ms < 1000 ? `${chat.response_time_ms}ms` : `${(chat.response_time_ms / 1000).toFixed(1)}s`}
                          </span>
                        </div>
                        <div className="flex items-center gap-1.5 mt-1">
                          <span className="font-semibold text-slate-500 w-16">Feedback:</span>
                          {chat.was_helpful === true ? (
                            <span className="text-emerald-500 flex items-center gap-1 font-medium"><ThumbsUp className="w-3.5 h-3.5" /> Helpful</span>
                          ) : chat.was_helpful === false ? (
                            <span className="text-red-500 flex items-center gap-1 font-medium"><ThumbsUp className="w-3.5 h-3.5 rotate-180" /> Not Helpful</span>
                          ) : (
                            <span className="text-slate-400 italic">None</span>
                          )}
                        </div>
                        {chat.session_id && (
                          <div className="flex items-center gap-1.5 mt-2 pt-2 border-t border-slate-100">
                            <span className="font-semibold text-slate-500 w-16">Trace ID:</span>
                            <div className="flex items-center gap-2 text-slate-600 bg-slate-50 px-2 py-1 rounded border border-slate-200">
                              <Activity className="w-3.5 h-3.5 text-indigo-500" />
                              <span className="font-mono text-[10px] truncate w-24" title={chat.session_id}>{chat.session_id}</span>
                              <button 
                                onClick={() => navigator.clipboard.writeText(chat.session_id!)}
                                className="text-slate-400 hover:text-indigo-600 transition-colors ml-auto"
                                title="Copy Langfuse Session ID"
                              >
                                <Copy className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={3} className="p-8 text-center text-slate-400 text-sm">No chat history available.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
