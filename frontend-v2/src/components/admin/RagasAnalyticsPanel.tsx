"use client";

import React, { useState, useEffect } from "react";
import {
  Award,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Play,
  Download,
  Filter,
  RefreshCw,
  Search,
  Eye,
  FileText,
  Clock,
  Layers,
  Sparkles,
  ChevronRight,
  TrendingUp,
  Cpu,
  Database,
  ShieldCheck,
  X,
} from "lucide-react";
import { getApiUrl } from "@/lib/api-config";

interface MetricScores {
  faithfulness?: number;
  answer_relevancy?: number;
  context_precision?: number;
  context_recall?: number;
  answer_correctness?: number;
}

interface EvaluationRun {
  id: string;
  created_at: string;
  model_version: string;
  prompt_version: string;
  embedding_model: string;
  dataset_version: string;
  total_samples: number;
  faithfulness_score?: number;
  answer_relevancy_score?: number;
  context_precision_score?: number;
  context_recall_score?: number;
  answer_correctness_score?: number;
  overall_score?: number;
  passed_quality_gate: boolean;
  duration_seconds: number;
  triggered_by: string;
  status: string;
  thresholds?: Record<string, number>;
}

interface EvaluationItem {
  id: string;
  question: string;
  category: string;
  ground_truth: string;
  generated_answer: string;
  retrieved_contexts: string[];
  faithfulness?: number;
  answer_relevancy?: number;
  context_precision?: number;
  context_recall?: number;
  answer_correctness?: number;
  passed_gate: boolean;
  error_details?: string;
}

interface TrendPoint {
  run_id: string;
  date: string;
  model: string;
  faithfulness: number;
  answer_relevancy: number;
  context_precision: number;
  context_recall: number;
  answer_correctness: number;
  overall: number;
  passed: boolean;
}

export function RagasAnalyticsPanel({ token }: { token: string }) {
  const [runs, setRuns] = useState<EvaluationRun[]>([]);
  const [trends, setTrends] = useState<TrendPoint[]>([]);
  const [selectedRun, setSelectedRun] = useState<EvaluationRun | null>(null);
  const [runItems, setRunItems] = useState<EvaluationItem[]>([]);
  const [categorySummary, setCategorySummary] = useState<Record<string, any>>({});
  const [loading, setLoading] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [triggering, setTriggering] = useState(false);
  const [triggerNotice, setTriggerNotice] = useState<string | null>(null);

  // Filters
  const [filterCategory, setFilterCategory] = useState<string>("all");
  const [filterGate, setFilterGate] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [itemFailedOnly, setItemFailedOnly] = useState<boolean>(false);

  // Active question modal
  const [inspectingItem, setInspectingItem] = useState<EvaluationItem | null>(null);

  // Fetch runs & trends
  const fetchData = async () => {
    setLoading(true);
    try {
      const [runsRes, trendsRes] = await Promise.all([
        fetch(getApiUrl("/admin/ragas/runs?page=1&page_size=20"), {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(getApiUrl("/admin/ragas/trends?limit=8"), {
          headers: { Authorization: `Bearer ${token}` },
        }),
      ]);

      if (runsRes.ok) {
        const data = await runsRes.json();
        setRuns(data.runs || []);
        if (data.runs?.length > 0 && !selectedRun) {
          fetchRunDetails(data.runs[0].id);
        }
      }

      if (trendsRes.ok) {
        const data = await trendsRes.json();
        setTrends(data.trends || []);
      }
    } catch (err) {
      console.error("Failed to fetch RAGAS evaluations:", err);
    } finally {
      setLoading(false);
    }
  };

  const fetchRunDetails = async (runId: string) => {
    setLoadingDetail(true);
    try {
      const res = await fetch(getApiUrl(`/admin/ragas/runs/${runId}`), {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        setSelectedRun(data.run);
        setRunItems(data.items || []);
        setCategorySummary(data.category_summary || {});
      }
    } catch (err) {
      console.error("Failed to load run details:", err);
    } finally {
      setLoadingDetail(false);
    }
  };

  const handleTriggerRun = async () => {
    setTriggering(true);
    setTriggerNotice(null);
    try {
      const res = await fetch(getApiUrl("/admin/ragas/trigger"), {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
      });
      if (res.ok) {
        const data = await res.json();
        setTriggerNotice(data.message || "Offline evaluation started in background.");
        setTimeout(() => fetchData(), 3000);
      }
    } catch (err) {
      console.error("Failed to trigger evaluation:", err);
    } finally {
      setTriggering(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [token]);

  const latestRun = runs[0] || null;

  // Filtered items in detail view
  const filteredItems = runItems.filter((it) => {
    if (itemFailedOnly && it.passed_gate) return false;
    if (filterCategory !== "all" && it.category.toLowerCase() !== filterCategory.toLowerCase()) {
      return false;
    }
    if (searchQuery) {
      const q = searchQuery.toLowerCase();
      return (
        it.question.toLowerCase().includes(q) ||
        it.ground_truth.toLowerCase().includes(q) ||
        it.generated_answer.toLowerCase().includes(q)
      );
    }
    return true;
  });

  return (
    <div className="space-y-6">
      {/* ── Top Header ────────────────────────────────────────── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <span className="p-2 rounded-xl bg-indigo-50 border border-indigo-200 text-indigo-600">
              <Award className="w-5 h-5" />
            </span>
            <h2 className="text-2xl font-bold text-slate-900">RAGAS Analytics & Quality Gate</h2>
          </div>
          <p className="text-slate-500 text-sm mt-1">
            Authoritative offline LLM benchmark across Admissions, Academics, Examination, Placements, Certificates, Fees, and Spelling.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            onClick={fetchData}
            disabled={loading}
            className="flex items-center gap-2 px-3.5 py-2 bg-white border border-slate-200 text-slate-700 rounded-xl hover:bg-slate-50 transition-colors text-sm font-semibold shadow-xs"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>

          <button
            onClick={handleTriggerRun}
            disabled={triggering}
            className="flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-xl transition-all text-sm font-semibold shadow-sm shadow-indigo-200"
          >
            <Play className={`w-4 h-4 ${triggering ? "animate-spin" : ""}`} />
            {triggering ? "Starting..." : "Run Evaluation Suite"}
          </button>
        </div>
      </div>

      {triggerNotice && (
        <div className="p-4 rounded-xl bg-indigo-50/90 border border-indigo-200 text-indigo-900 text-sm flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-indigo-600 shrink-0" />
            <span>{triggerNotice} (Refresh in a few seconds to view the new run).</span>
          </div>
          <button onClick={() => setTriggerNotice(null)} className="text-indigo-400 hover:text-indigo-600">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* ── Quality Gate Status Banner ────────────────────────── */}
      {latestRun && (
        <div
          className={`rounded-2xl p-5 border flex flex-col md:flex-row md:items-center justify-between gap-4 shadow-xs ${
            latestRun.passed_quality_gate
              ? "bg-gradient-to-r from-emerald-500/10 via-teal-500/5 to-transparent border-emerald-300"
              : "bg-gradient-to-r from-rose-500/10 via-amber-500/5 to-transparent border-rose-300"
          }`}
        >
          <div className="flex items-start md:items-center gap-3.5">
            <div
              className={`p-2.5 rounded-xl text-white ${
                latestRun.passed_quality_gate ? "bg-emerald-600" : "bg-rose-600"
              }`}
            >
              {latestRun.passed_quality_gate ? (
                <CheckCircle2 className="w-6 h-6" />
              ) : (
                <AlertTriangle className="w-6 h-6" />
              )}
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                  Latest Evaluation Quality Gate
                </span>
                <span
                  className={`px-2.5 py-0.5 rounded-full text-xs font-extrabold ${
                    latestRun.passed_quality_gate
                      ? "bg-emerald-100 text-emerald-800 border border-emerald-300"
                      : "bg-rose-100 text-rose-800 border border-rose-300"
                  }`}
                >
                  {latestRun.passed_quality_gate ? "PASSED (NO REGRESSION)" : "REGRESSION DETECTED"}
                </span>
              </div>
              <h3 className="text-base font-bold text-slate-900 mt-0.5">
                Overall Score: {(latestRun.overall_score ?? 0).toFixed(3)} / 1.000 — Model:{" "}
                <span className="font-mono text-indigo-700">{latestRun.model_version}</span>
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                Evaluated {latestRun.total_samples} samples across 7 core domains in {latestRun.duration_seconds}s
                (Triggered by: {latestRun.triggered_by.toUpperCase()})
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <a
              href={getApiUrl(`/admin/ragas/export/${latestRun.id}?format=json`)}
              target="_blank"
              rel="noreferrer"
              className="flex items-center gap-1.5 px-3 py-1.5 bg-white border border-slate-200 text-slate-700 rounded-lg text-xs font-bold hover:bg-slate-50"
            >
              <Download className="w-3.5 h-3.5" /> Export JSON
            </a>
            <a
              href={getApiUrl(`/admin/ragas/export/${latestRun.id}?format=csv`)}
              target="_blank"
              rel="noreferrer"
              className="flex items-center gap-1.5 px-3 py-1.5 bg-white border border-slate-200 text-slate-700 rounded-lg text-xs font-bold hover:bg-slate-50"
            >
              <FileText className="w-3.5 h-3.5" /> Export CSV
            </a>
          </div>
        </div>
      )}

      {/* ── 5 Core Ragas Metrics Cards ────────────────────────── */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3.5">
        <MetricCard
          title="Faithfulness"
          value={latestRun?.faithfulness_score}
          desc="Hallucination check: claims strictly grounded in retrieved chunks"
          threshold={latestRun?.thresholds?.faithfulness ?? 0.7}
        />
        <MetricCard
          title="Answer Relevancy"
          value={latestRun?.answer_relevancy_score}
          desc="Response conciseness & direct answer to user inquiry"
          threshold={latestRun?.thresholds?.answer_relevancy ?? 0.7}
        />
        <MetricCard
          title="Context Precision"
          value={latestRun?.context_precision_score}
          desc="Rank-weighted accuracy of retrieved knowledge chunks"
          threshold={latestRun?.thresholds?.context_precision ?? 0.6}
        />
        <MetricCard
          title="Context Recall"
          value={latestRun?.context_recall_score}
          desc="Coverage of verified MITS reference ground truth in retrieval"
          threshold={latestRun?.thresholds?.context_recall ?? 0.6}
        />
        <MetricCard
          title="Answer Correctness"
          value={latestRun?.answer_correctness_score}
          desc="Semantic & factual agreement with verified golden ground truth"
          threshold={latestRun?.thresholds?.answer_correctness ?? 0.65}
        />
      </div>

      {/* ── Score Trends Visualization ────────────────────────── */}
      {trends.length > 0 && (
        <div className="bg-white rounded-2xl p-5 border border-slate-200 shadow-xs space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <TrendingUp className="w-4 h-4 text-indigo-600" />
              <h3 className="text-sm font-bold text-slate-900 uppercase tracking-wider">
                Historical Benchmark Trends (Last {trends.length} Runs)
              </h3>
            </div>
            <span className="text-xs text-slate-400">Progression across builds & tuning</span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-4 lg:grid-cols-8 gap-2 pt-2">
            {trends.map((t, idx) => (
              <div
                key={idx}
                onClick={() => fetchRunDetails(t.run_id)}
                className={`p-3 rounded-xl border cursor-pointer transition-all ${
                  selectedRun?.id.startsWith(t.run_id)
                    ? "border-indigo-600 bg-indigo-50/50 shadow-xs"
                    : "border-slate-100 hover:border-slate-300 bg-slate-50/50"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-mono text-slate-400">#{t.run_id}</span>
                  <span
                    className={`w-2 h-2 rounded-full ${
                      t.passed ? "bg-emerald-500" : "bg-rose-500"
                    }`}
                  />
                </div>
                <div className="mt-1 text-base font-bold text-slate-900">
                  {t.overall.toFixed(3)}
                </div>
                <div className="text-[11px] text-slate-500 truncate">{t.date}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ── Evaluation Runs Table ─────────────────────────────── */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-xs overflow-hidden">
        <div className="p-4 border-b border-slate-100 flex items-center justify-between bg-slate-50/50">
          <div className="flex items-center gap-2">
            <Clock className="w-4 h-4 text-slate-500" />
            <h3 className="text-sm font-bold text-slate-800 uppercase tracking-wider">
              Evaluation Runs History
            </h3>
          </div>
          <span className="text-xs text-slate-500">{runs.length} runs recorded in PostgreSQL</span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-slate-600">
            <thead className="bg-slate-50 text-[11px] uppercase font-bold text-slate-400 border-b border-slate-100">
              <tr>
                <th className="py-3 px-4">Run ID / Date</th>
                <th className="py-3 px-4">Model & Config</th>
                <th className="py-3 px-4 text-center">Samples</th>
                <th className="py-3 px-4 text-center">Faithfulness</th>
                <th className="py-3 px-4 text-center">Relevancy</th>
                <th className="py-3 px-4 text-center">Precision</th>
                <th className="py-3 px-4 text-center">Recall</th>
                <th className="py-3 px-4 text-center">Correctness</th>
                <th className="py-3 px-4 text-center">Overall</th>
                <th className="py-3 px-4 text-center">Gate</th>
                <th className="py-3 px-4 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 font-sans">
              {runs.map((r) => {
                const isSelected = selectedRun?.id === r.id;
                return (
                  <tr
                    key={r.id}
                    onClick={() => fetchRunDetails(r.id)}
                    className={`hover:bg-indigo-50/40 cursor-pointer transition-colors ${
                      isSelected ? "bg-indigo-50/60 font-medium" : ""
                    }`}
                  >
                    <td className="py-3 px-4">
                      <div className="font-mono text-xs font-bold text-slate-900">
                        {r.id.slice(0, 8)}...
                      </div>
                      <div className="text-[11px] text-slate-400">
                        {r.created_at ? new Date(r.created_at).toLocaleString() : "—"}
                      </div>
                    </td>
                    <td className="py-3 px-4">
                      <div className="font-semibold text-slate-800">{r.model_version}</div>
                      <div className="text-[10px] text-slate-400">
                        {r.embedding_model} | {r.dataset_version}
                      </div>
                    </td>
                    <td className="py-3 px-4 text-center font-bold text-slate-700">
                      {r.total_samples}
                    </td>
                    <td className="py-3 px-4 text-center font-mono">
                      {r.faithfulness_score?.toFixed(3) ?? "—"}
                    </td>
                    <td className="py-3 px-4 text-center font-mono">
                      {r.answer_relevancy_score?.toFixed(3) ?? "—"}
                    </td>
                    <td className="py-3 px-4 text-center font-mono">
                      {r.context_precision_score?.toFixed(3) ?? "—"}
                    </td>
                    <td className="py-3 px-4 text-center font-mono">
                      {r.context_recall_score?.toFixed(3) ?? "—"}
                    </td>
                    <td className="py-3 px-4 text-center font-mono">
                      {r.answer_correctness_score?.toFixed(3) ?? "—"}
                    </td>
                    <td className="py-3 px-4 text-center font-mono font-bold text-indigo-700">
                      {r.overall_score?.toFixed(3) ?? "—"}
                    </td>
                    <td className="py-3 px-4 text-center">
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold ${
                          r.passed_quality_gate
                            ? "bg-emerald-100 text-emerald-800"
                            : "bg-rose-100 text-rose-800"
                        }`}
                      >
                        {r.passed_quality_gate ? "PASS" : "FAIL"}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-right">
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          fetchRunDetails(r.id);
                        }}
                        className="p-1.5 rounded-lg hover:bg-slate-200 text-slate-500"
                        title="Inspect Questions"
                      >
                        <ChevronRight className="w-4 h-4" />
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* ── Run Details & Question Investigation Panel ────────── */}
      {selectedRun && (
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-6 space-y-6">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-4 border-b border-slate-100">
            <div>
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs px-2 py-0.5 rounded-md bg-slate-900 text-white font-bold">
                  RUN {selectedRun.id.slice(0, 8)}
                </span>
                <span className="text-xs text-slate-400">
                  {new Date(selectedRun.created_at).toLocaleString()}
                </span>
              </div>
              <h3 className="text-lg font-bold text-slate-900 mt-1">
                Question-Level Investigation & Context Inspection
              </h3>
            </div>

            {/* Filter Controls */}
            <div className="flex flex-wrap items-center gap-2.5">
              <div className="relative">
                <Search className="w-3.5 h-3.5 absolute left-3 top-3 text-slate-400" />
                <input
                  type="text"
                  placeholder="Search questions..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="pl-8 pr-3 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-xl focus:outline-indigo-500 w-44"
                />
              </div>

              <select
                value={filterCategory}
                onChange={(e) => setFilterCategory(e.target.value)}
                className="px-3 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-xl font-medium text-slate-700"
              >
                <option value="all">All Domains</option>
                <option value="Admissions">Admissions</option>
                <option value="Academics">Academics</option>
                <option value="Examination">Examination</option>
                <option value="Placements">Placements</option>
                <option value="Certificates">Certificates</option>
                <option value="Fees">Fees</option>
                <option value="Spelling-Error">Spelling-Error</option>
              </select>

              <button
                onClick={() => setItemFailedOnly(!itemFailedOnly)}
                className={`px-3 py-1.5 text-xs rounded-xl font-semibold border transition-all ${
                  itemFailedOnly
                    ? "bg-rose-50 border-rose-300 text-rose-700"
                    : "bg-slate-50 border-slate-200 text-slate-600 hover:bg-slate-100"
                }`}
              >
                Failed Only
              </button>
            </div>
          </div>

          {/* Category Performance Breakdown Chips */}
          <div className="flex flex-wrap gap-2 pt-1">
            {Object.entries(categorySummary).map(([cat, summary]) => (
              <div
                key={cat}
                onClick={() => setFilterCategory(filterCategory === cat ? "all" : cat)}
                className={`p-2.5 rounded-xl border text-xs cursor-pointer transition-all ${
                  filterCategory.toLowerCase() === cat.toLowerCase()
                    ? "border-indigo-600 bg-indigo-50/50 shadow-2xs"
                    : "border-slate-100 bg-slate-50/60 hover:border-slate-200"
                }`}
              >
                <div className="flex items-center justify-between gap-3">
                  <span className="font-bold text-slate-800">{cat}</span>
                  <span
                    className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
                      summary.pass_rate >= 80
                        ? "bg-emerald-100 text-emerald-800"
                        : "bg-amber-100 text-amber-800"
                    }`}
                  >
                    {summary.pass_rate}% Pass
                  </span>
                </div>
                <div className="text-[11px] text-slate-400 mt-1">
                  Faith: {summary.avg_faithfulness ?? "—"} | Prec: {summary.avg_precision ?? "—"}
                </div>
              </div>
            ))}
          </div>

          {/* Questions Grid */}
          <div className="space-y-3 pt-2">
            {loadingDetail ? (
              <div className="p-12 text-center text-slate-400 flex flex-col items-center gap-2">
                <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-indigo-600" />
                <span className="text-xs">Loading question evaluations...</span>
              </div>
            ) : filteredItems.length === 0 ? (
              <div className="p-8 text-center text-slate-400 text-xs bg-slate-50 rounded-xl">
                No evaluation questions match the current filter.
              </div>
            ) : (
              filteredItems.map((item, idx) => (
                <div
                  key={item.id}
                  className="p-4 rounded-xl border border-slate-200/90 hover:border-indigo-300 transition-all bg-white shadow-2xs space-y-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 text-[11px] font-bold">
                        #{idx + 1}
                      </span>
                      <span className="px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-700 text-[11px] font-semibold">
                        {item.category}
                      </span>
                      <h4 className="text-sm font-bold text-slate-900">{item.question}</h4>
                    </div>

                    <div className="flex items-center gap-1.5">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                          item.passed_gate
                            ? "bg-emerald-100 text-emerald-800"
                            : "bg-rose-100 text-rose-800"
                        }`}
                      >
                        {item.passed_gate ? "PASS" : "NEEDS ATTENTION"}
                      </span>
                      <button
                        onClick={() => setInspectingItem(item)}
                        className="flex items-center gap-1 px-2.5 py-1 text-xs bg-slate-100 hover:bg-indigo-50 hover:text-indigo-600 rounded-lg font-semibold text-slate-600"
                      >
                        <Eye className="w-3.5 h-3.5" /> Inspect Contexts
                      </button>
                    </div>
                  </div>

                  {/* Metric Chips */}
                  <div className="flex flex-wrap gap-2 text-xs">
                    <ScoreChip label="Faithfulness" score={item.faithfulness} />
                    <ScoreChip label="Relevancy" score={item.answer_relevancy} />
                    <ScoreChip label="Precision" score={item.context_precision} />
                    <ScoreChip label="Recall" score={item.context_recall} />
                    <ScoreChip label="Correctness" score={item.answer_correctness} />
                  </div>

                  {/* Compare Answer vs Ground Truth preview */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1 text-xs">
                    <div className="p-3 rounded-lg bg-emerald-50/50 border border-emerald-100 text-slate-700">
                      <div className="font-bold text-emerald-800 mb-1 flex items-center gap-1">
                        <CheckCircle2 className="w-3 h-3" /> Verified Ground Truth
                      </div>
                      <p className="line-clamp-2 leading-relaxed">{item.ground_truth}</p>
                    </div>
                    <div className="p-3 rounded-lg bg-slate-50 border border-slate-100 text-slate-700">
                      <div className="font-bold text-slate-800 mb-1 flex items-center gap-1">
                        <Cpu className="w-3 h-3 text-indigo-600" /> LLM Generated Answer
                      </div>
                      <p className="line-clamp-2 leading-relaxed">{item.generated_answer}</p>
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* ── Modal: Deep Context & Item Inspection ─────────────── */}
      {inspectingItem && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-xs">
          <div className="bg-white rounded-2xl max-w-3xl w-full max-h-[85vh] flex flex-col shadow-2xl border border-slate-200 overflow-hidden">
            <div className="p-5 border-b border-slate-100 flex items-center justify-between bg-slate-50">
              <div>
                <span className="text-xs font-bold text-indigo-600 uppercase tracking-wider">
                  Question Detail & Grounding Audit
                </span>
                <h3 className="text-base font-bold text-slate-900 mt-0.5">
                  {inspectingItem.question}
                </h3>
              </div>
              <button
                onClick={() => setInspectingItem(null)}
                className="p-1.5 rounded-lg hover:bg-slate-200 text-slate-400 hover:text-slate-700"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-6 overflow-y-auto space-y-5 text-xs text-slate-700">
              {/* Metrics */}
              <div>
                <h4 className="font-bold text-slate-800 uppercase text-[11px] tracking-wider mb-2">
                  RAGAS Metric Scores
                </h4>
                <div className="flex flex-wrap gap-2">
                  <ScoreChip label="Faithfulness" score={inspectingItem.faithfulness} />
                  <ScoreChip label="Answer Relevancy" score={inspectingItem.answer_relevancy} />
                  <ScoreChip label="Context Precision" score={inspectingItem.context_precision} />
                  <ScoreChip label="Context Recall" score={inspectingItem.context_recall} />
                  <ScoreChip label="Answer Correctness" score={inspectingItem.answer_correctness} />
                </div>
              </div>

              {/* Ground Truth */}
              <div>
                <h4 className="font-bold text-emerald-800 uppercase text-[11px] tracking-wider mb-1.5">
                  Verified MITS Ground Truth
                </h4>
                <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 leading-relaxed whitespace-pre-wrap">
                  {inspectingItem.ground_truth}
                </div>
              </div>

              {/* Generated Answer */}
              <div>
                <h4 className="font-bold text-indigo-800 uppercase text-[11px] tracking-wider mb-1.5">
                  Chatbot Synthesized Answer
                </h4>
                <div className="p-3.5 rounded-xl bg-indigo-50/50 border border-indigo-200 text-slate-800 leading-relaxed whitespace-pre-wrap font-sans">
                  {inspectingItem.generated_answer}
                </div>
              </div>

              {/* Retrieved Context Chunks */}
              <div>
                <h4 className="font-bold text-slate-800 uppercase text-[11px] tracking-wider mb-1.5">
                  Exact Retrieved Chunks Fed into LLM Context ({inspectingItem.retrieved_contexts?.length || 0})
                </h4>
                <div className="space-y-2">
                  {inspectingItem.retrieved_contexts?.map((chunk, idx) => (
                    <div
                      key={idx}
                      className="p-3 rounded-lg bg-slate-50 border border-slate-200 font-mono text-[11px] text-slate-600 leading-relaxed break-words"
                    >
                      <span className="font-bold text-indigo-700 mr-2">[Chunk #{idx + 1}]</span>
                      {chunk}
                    </div>
                  ))}
                </div>
              </div>
            </div>

            <div className="p-4 border-t border-slate-100 bg-slate-50 flex justify-end">
              <button
                onClick={() => setInspectingItem(null)}
                className="px-4 py-2 bg-slate-900 text-white rounded-xl text-xs font-semibold hover:bg-slate-800"
              >
                Close Audit
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function MetricCard({
  title,
  value,
  desc,
  threshold,
}: {
  title: string;
  value?: number;
  desc: string;
  threshold: number;
}) {
  const isPass = value !== undefined && value >= threshold;
  return (
    <div className="p-4 rounded-2xl bg-white border border-slate-200 shadow-xs flex flex-col justify-between space-y-2">
      <div>
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold text-slate-500 uppercase tracking-wider">{title}</span>
          <span
            className={`w-2 h-2 rounded-full ${
              value === undefined
                ? "bg-slate-300"
                : isPass
                ? "bg-emerald-500"
                : "bg-rose-500"
            }`}
          />
        </div>
        <div className="text-2xl font-black text-slate-900 mt-1">
          {value !== undefined ? value.toFixed(3) : "—"}
        </div>
      </div>
      <div className="border-t border-slate-100 pt-2 text-[11px] text-slate-500 leading-tight">
        {desc}
      </div>
      <div className="text-[10px] text-slate-400">
        Quality Threshold: <span className="font-bold text-slate-600">{threshold.toFixed(2)}</span>
      </div>
    </div>
  );
}

function ScoreChip({ label, score }: { label: string; score?: number }) {
  const num = score ?? 0;
  const isHigh = num >= 0.7;
  return (
    <span
      className={`px-2.5 py-1 rounded-lg border font-mono text-[11px] flex items-center gap-1.5 ${
        isHigh
          ? "bg-emerald-50/70 border-emerald-200 text-emerald-800"
          : "bg-amber-50/70 border-amber-200 text-amber-800"
      }`}
    >
      <span className="font-sans font-semibold text-slate-600">{label}:</span>
      <span className="font-bold">{score !== undefined ? score.toFixed(3) : "—"}</span>
    </span>
  );
}
