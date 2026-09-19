"use strict";
"use client";

import { useEffect, useState } from "react";
import { AlertOctagon, RefreshCw, FilePlus, ChevronRight, MessageSquare, Plus, Save, X } from "lucide-react";
import { getApiUrl } from "@/lib/api-config";

interface FailedQuery {
  id: string;
  question: string;
  answer: string;
  intent: string;
  confidence: number;
  was_helpful: boolean | null;
  created_at: string;
}

export function FailedQueriesPanel({ token }: { token: string }) {
  const [queries, setQueries] = useState<FailedQuery[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedQuery, setSelectedQuery] = useState<FailedQuery | null>(null);
  const [newAnswer, setNewAnswer] = useState("");
  const [category, setCategory] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchQueries = async () => {
    setLoading(true);
    try {
      const res = await fetch(getApiUrl("/admin/failed-queries"), {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        setQueries(await res.json());
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchQueries();
  }, [token]);

  const handleCreateFaq = async () => {
    if (!selectedQuery || !newAnswer.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const res = await fetch(getApiUrl("/admin/faqs"), {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          question: selectedQuery.question,
          answer: newAnswer,
          category: category || "general",
          priority: 100, // High priority to override bad RAG answers
        }),
      });

      if (!res.ok) throw new Error("Failed to create FAQ");
      
      // Remove the handled query from the list
      setQueries((q) => q.filter((item) => item.id !== selectedQuery.id));
      setSelectedQuery(null);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
            Action Needed <span className="bg-red-100 text-red-600 text-xs font-bold px-2 py-0.5 rounded-full">{queries.length}</span>
          </h2>
          <p className="text-slate-500 text-sm mt-1">Review unhelpful or low-confidence queries and teach the AI new golden knowledge</p>
        </div>
        <button
          onClick={fetchQueries}
          className="flex items-center gap-2 px-4 py-2 bg-white border border-slate-200 text-slate-600 rounded-lg hover:bg-slate-50 transition-colors text-sm font-medium shadow-sm"
        >
          <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* List of failed queries */}
        <div className="lg:col-span-1 bg-white rounded-2xl border border-slate-200 shadow-sm flex flex-col h-[calc(100vh-14rem)]">
          <div className="p-4 border-b border-slate-100 bg-slate-50 flex items-center gap-2">
            <AlertOctagon className="w-4 h-4 text-red-500" />
            <h3 className="font-semibold text-sm text-slate-800">Failed Queries</h3>
          </div>
          <div className="flex-1 overflow-y-auto p-2 space-y-1">
            {loading ? (
              <div className="p-4 text-center">
                <RefreshCw className="w-5 h-5 animate-spin mx-auto text-slate-400" />
              </div>
            ) : queries.length > 0 ? (
              queries.map((q) => (
                <button
                  key={q.id}
                  onClick={() => {
                    setSelectedQuery(q);
                    setNewAnswer("");
                    setCategory(q.intent || "general");
                  }}
                  className={`w-full text-left p-3 rounded-xl transition-all ${
                    selectedQuery?.id === q.id
                      ? "bg-red-50 border-red-200 border"
                      : "hover:bg-slate-50 border border-transparent"
                  }`}
                >
                  <div className="flex justify-between items-start mb-1">
                    <span className="text-xs font-semibold text-slate-500 font-mono">
                      {new Date(q.created_at).toLocaleDateString()}
                    </span>
                    {q.was_helpful === false && (
                      <span className="text-[10px] font-bold uppercase bg-red-100 text-red-600 px-1.5 py-0.5 rounded">
                        User Disliked
                      </span>
                    )}
                    {q.confidence < 0.4 && (
                      <span className="text-[10px] font-bold uppercase bg-amber-100 text-amber-600 px-1.5 py-0.5 rounded">
                        Low Conf: {(q.confidence * 100).toFixed(0)}%
                      </span>
                    )}
                  </div>
                  <p className="text-sm font-medium text-slate-900 line-clamp-2">{q.question}</p>
                </button>
              ))
            ) : (
              <div className="p-8 text-center text-slate-400 text-sm">
                No failed queries found! The AI is performing well.
              </div>
            )}
          </div>
        </div>

        {/* Action Panel */}
        <div className="lg:col-span-2">
          {selectedQuery ? (
            <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden animate-in fade-in slide-in-from-right-4 duration-300">
              <div className="p-4 border-b border-slate-100 bg-red-50/50 flex items-center justify-between">
                <h3 className="font-semibold text-sm text-slate-800 flex items-center gap-2">
                  <FilePlus className="w-4 h-4 text-red-500" />
                  Teach AI a New Answer
                </h3>
                <button onClick={() => setSelectedQuery(null)} className="text-slate-400 hover:text-slate-600">
                  <X className="w-5 h-5" />
                </button>
              </div>
              
              <div className="p-6 space-y-6">
                <div>
                  <label className="block text-xs font-bold text-slate-500 uppercase tracking-wider mb-2">Original User Question</label>
                  <div className="p-4 bg-slate-50 border border-slate-200 rounded-xl text-slate-900 font-medium">
                    {selectedQuery.question}
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-bold text-slate-500 uppercase tracking-wider mb-2">AI's Bad Response</label>
                  <div className="p-4 bg-red-50 border border-red-100 text-red-900 text-sm rounded-xl italic max-h-32 overflow-y-auto">
                    {selectedQuery.answer}
                  </div>
                </div>

                <div className="border-t border-slate-100 pt-6">
                  <label className="block text-xs font-bold text-blue-600 uppercase tracking-wider mb-2">Write the Correct Answer (Golden Knowledge)</label>
                  <p className="text-xs text-slate-500 mb-3">Writing this will instantly override the bad response for future users.</p>
                  <textarea
                    value={newAnswer}
                    onChange={(e) => setNewAnswer(e.target.value)}
                    placeholder="Enter the factual, verified answer here (Markdown supported)..."
                    className="w-full h-40 p-4 border border-slate-300 rounded-xl focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none transition-shadow text-sm"
                  />
                </div>

                <div className="flex gap-4">
                  <div className="flex-1">
                    <label className="block text-xs font-bold text-slate-500 uppercase tracking-wider mb-2">Category / Intent</label>
                    <input
                      type="text"
                      value={category}
                      onChange={(e) => setCategory(e.target.value)}
                      className="w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none text-sm"
                    />
                  </div>
                  <div className="flex items-end">
                    <button
                      onClick={handleCreateFaq}
                      disabled={saving || !newAnswer.trim()}
                      className="flex items-center gap-2 px-6 py-2.5 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50 transition-colors font-medium shadow-sm shadow-blue-500/20"
                    >
                      {saving ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
                      {saving ? "Saving..." : "Save to Golden Knowledge"}
                    </button>
                  </div>
                </div>
                
                {error && <div className="p-3 bg-red-50 text-red-600 text-sm rounded-lg border border-red-200">{error}</div>}
              </div>
            </div>
          ) : (
            <div className="h-full min-h-[400px] border-2 border-dashed border-slate-200 rounded-2xl flex flex-col items-center justify-center text-slate-400 bg-slate-50/50">
              <MessageSquare className="w-12 h-12 text-slate-300 mb-4" />
              <p className="font-medium text-slate-600">Select a failed query</p>
              <p className="text-sm">Click on any query from the list to review and correct it.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
