"use strict";
"use client";

import { useEffect, useState, useMemo } from "react";
import { createPortal } from "react-dom";
import {
  MessageSquare,
  Clock,
  ShieldCheck,
  ThumbsUp,
  RefreshCw,
  ChevronLeft,
  ChevronRight,
  Activity,
  Copy,
  Check,
  Layers,
  ChevronDown,
  ChevronUp,
  Sparkles,
  FileText,
  Globe,
  Search,
  Maximize2,
  X,
  LayoutGrid,
  Table as TableIcon,
  Bot,
  User,
  Filter,
  CheckCircle2,
  AlertCircle,
  HelpCircle,
  SlidersHorizontal,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import { getApiUrl } from "@/lib/api-config";

export interface SourceChunk {
  id?: string;
  chunk_id?: string;
  chunk_index?: number;
  title?: string;
  filename?: string;
  chunk_text?: string;
  text?: string;
  category?: string;
  relevance_score?: number;
  source_type?: string;
  trust_score?: number;
  url?: string;
}

export interface ChatLogInfo {
  id: string;
  question: string;
  answer: string;
  intent: string;
  confidence: number;
  response_time_ms: number;
  was_helpful: boolean | null;
  created_at: string;
  session_id?: string;
  citations?: SourceChunk[];
  chunks_count?: number;
}

export function ChatHistoryPanel({ token }: { token: string }) {
  const [chats, setChats] = useState<ChatLogInfo[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState(1);
  const [viewMode, setViewMode] = useState<"cards" | "table">("cards");
  const [searchFilter, setSearchFilter] = useState("");
  const [intentFilter, setIntentFilter] = useState<string>("all");
  const [expandedChatIds, setExpandedChatIds] = useState<Record<string, boolean>>({});
  const [modalChat, setModalChat] = useState<ChatLogInfo | null>(null);
  const [modalActiveChunk, setModalActiveChunk] = useState<number>(0);
  const [modalSearchFilter, setModalSearchFilter] = useState("");
  const [loadingChunks, setLoadingChunks] = useState<Record<string, boolean>>({});
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [expandedChunkTexts, setExpandedChunkTexts] = useState<Record<string, boolean>>({});
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  // Lock body scroll and listen for Escape key when modal is open
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && modalChat) {
        setModalChat(null);
      }
    };
    if (modalChat) {
      document.body.style.overflow = "hidden";
      window.addEventListener("keydown", handleKeyDown);
    } else {
      document.body.style.overflow = "";
    }
    return () => {
      document.body.style.overflow = "";
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [modalChat]);

  const limit = 30;

  const fetchChats = async (currentPage: number) => {
    setLoading(true);
    try {
      const res = await fetch(
        getApiUrl(`/admin/chats?limit=${limit}&offset=${(currentPage - 1) * limit}`),
        {
          headers: { Authorization: `Bearer ${token}` },
        }
      );
      if (res.ok) {
        const data = await res.json();
        setChats(data.chats || []);
        setTotal(data.total || 0);
      }
    } catch (err) {
      console.error("Failed to load chat history:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchChats(page);
  }, [page, token]);

  const totalPages = Math.ceil(total / limit);

  // Fetch complete 8 source chunks for a specific chat if not already loaded with full text
  const fetchChunksForChat = async (chatId: string) => {
    if (loadingChunks[chatId]) return;
    setLoadingChunks((prev) => ({ ...prev, [chatId]: true }));
    try {
      const res = await fetch(getApiUrl(`/admin/chats/${chatId}/chunks`), {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        const chunks: SourceChunk[] = data.chunks || [];
        setChats((prev) =>
          prev.map((c) =>
            c.id === chatId
              ? { ...c, citations: chunks, chunks_count: chunks.length }
              : c
          )
        );
        if (modalChat && modalChat.id === chatId) {
          setModalChat((prev) =>
            prev ? { ...prev, citations: chunks, chunks_count: chunks.length } : null
          );
        }
      }
    } catch (err) {
      console.error(`Failed to fetch chunks for chat ${chatId}:`, err);
    } finally {
      setLoadingChunks((prev) => ({ ...prev, [chatId]: false }));
    }
  };

  const handleToggleExpandChunks = (chat: ChatLogInfo) => {
    const isCurrentlyExpanded = !!expandedChatIds[chat.id];
    setExpandedChatIds((prev) => ({ ...prev, [chat.id]: !isCurrentlyExpanded }));

    if (!isCurrentlyExpanded) {
      const hasDetailedChunks =
        chat.citations &&
        chat.citations.length > 0 &&
        chat.citations.some((c) => Boolean(c.chunk_text || c.text));

      if (!hasDetailedChunks) {
        fetchChunksForChat(chat.id);
      }
    }
  };

  const handleExpandAll = () => {
    const allExpanded: Record<string, boolean> = {};
    chats.forEach((c) => {
      allExpanded[c.id] = true;
      const hasDetailedChunks =
        c.citations &&
        c.citations.length > 0 &&
        c.citations.some((chunk) => Boolean(chunk.chunk_text || chunk.text));
      if (!hasDetailedChunks) {
        fetchChunksForChat(c.id);
      }
    });
    setExpandedChatIds(allExpanded);
  };

  const handleCollapseAll = () => {
    setExpandedChatIds({});
  };

  const handleOpenModal = (chat: ChatLogInfo) => {
    setModalChat(chat);
    setModalActiveChunk(0);
    setModalSearchFilter("");
    const hasDetailedChunks =
      chat.citations &&
      chat.citations.length > 0 &&
      chat.citations.some((c) => Boolean(c.chunk_text || c.text));

    if (!hasDetailedChunks) {
      fetchChunksForChat(chat.id);
    }
  };

  const copyToClipboard = (text: string, id: string) => {
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  const toggleChunkTextExpanded = (key: string) => {
    setExpandedChunkTexts((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  // Distinct intents for the filter dropdown
  const availableIntents = useMemo(() => {
    const set = new Set<string>();
    chats.forEach((c) => {
      if (c.intent) set.add(c.intent);
    });
    return Array.from(set);
  }, [chats]);

  // Filter chats on current page
  const filteredChats = useMemo(() => {
    return chats.filter((c) => {
      const matchesSearch =
        !searchFilter.trim() ||
        c.question.toLowerCase().includes(searchFilter.toLowerCase()) ||
        c.answer.toLowerCase().includes(searchFilter.toLowerCase()) ||
        c.intent?.toLowerCase().includes(searchFilter.toLowerCase());

      const matchesIntent =
        intentFilter === "all" ||
        c.intent?.toLowerCase() === intentFilter.toLowerCase();

      return matchesSearch && matchesIntent;
    });
  }, [chats, searchFilter, intentFilter]);

  // Helper for source trust badge
  const renderTrustBadge = (sourceType?: string, trustScore?: number) => {
    const isGolden = sourceType === "golden_knowledge" || (trustScore && trustScore >= 0.99);
    const isUploaded = sourceType === "uploaded" || (trustScore && trustScore >= 0.7 && trustScore < 0.99);

    if (isGolden) {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200 shadow-2xs">
          <Sparkles className="w-3 h-3 text-emerald-600" />
          Golden Knowledge
        </span>
      );
    }
    if (isUploaded) {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-blue-50 text-blue-700 border border-blue-200 shadow-2xs">
          <FileText className="w-3 h-3 text-blue-600" />
          Uploaded Document
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-slate-100 text-slate-700 border border-slate-200">
        <Globe className="w-3 h-3 text-slate-500" />
        Web Crawled
      </span>
    );
  };

  // Highlight query keywords in chunk text
  const highlightTerms = (text: string, query: string) => {
    if (!query.trim()) return text;
    const words = query
      .toLowerCase()
      .split(/\s+/)
      .filter((w) => w.length > 3 && !["what", "when", "where", "which", "about", "tell", "from"].includes(w));
    if (words.length === 0) return text;

    try {
      const regex = new RegExp(`(${words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
      const parts = text.split(regex);
      return parts.map((part, i) =>
        words.includes(part.toLowerCase()) ? (
          <mark key={i} className="bg-amber-100 text-amber-950 font-semibold px-0.5 rounded">
            {part}
          </mark>
        ) : (
          part
        )
      );
    } catch {
      return text;
    }
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* ── Top Header ────────────────────────────────────── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white p-6 rounded-2xl border border-slate-200/80 shadow-xs">
        <div>
          <h2 className="text-2xl font-bold text-slate-900 tracking-tight flex items-center gap-2.5">
            <span className="p-2 rounded-xl bg-indigo-600 text-white shadow-xs">
              <MessageSquare className="w-5 h-5" />
            </span>
            Complete Chat History & Grounding Chunks
          </h2>
          <p className="text-slate-500 text-sm mt-1.5 leading-relaxed">
            Review all queries and chatbot responses with the exact top 8 knowledge chunks retrieved from pgvector to ground each answer.
          </p>
        </div>

        {/* View Switcher & Refresh */}
        <div className="flex items-center gap-2 self-start sm:self-center">
          <div className="flex items-center bg-slate-100 p-1 rounded-xl border border-slate-200/70">
            <button
              onClick={() => setViewMode("cards")}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-all ${
                viewMode === "cards"
                  ? "bg-white text-indigo-700 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
              title="Spacious Cards View (Highly Readable)"
            >
              <LayoutGrid className="w-3.5 h-3.5" />
              Cards View
            </button>
            <button
              onClick={() => setViewMode("table")}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-all ${
                viewMode === "table"
                  ? "bg-white text-indigo-700 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
              title="Compact Table View"
            >
              <TableIcon className="w-3.5 h-3.5" />
              Table View
            </button>
          </div>

          <button
            onClick={() => fetchChats(page)}
            className="flex items-center gap-2 px-3.5 py-2 bg-white border border-slate-200 text-slate-700 rounded-xl hover:bg-slate-50 transition-colors text-xs font-semibold shadow-xs"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin text-indigo-600" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* ── Control Bar: Search, Filters, Bulk Actions, Pagination ── */}
      <div className="bg-white p-4 rounded-2xl border border-slate-200/80 shadow-xs flex flex-col md:flex-row items-center justify-between gap-3">
        {/* Left: Search & Filter */}
        <div className="flex flex-wrap items-center gap-2.5 w-full md:w-auto flex-1">
          {/* Search Box */}
          <div className="relative flex-1 sm:w-80 max-w-md">
            <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              placeholder="Search user query, chatbot response, intent..."
              value={searchFilter}
              onChange={(e) => setSearchFilter(e.target.value)}
              className="w-full pl-9 pr-8 py-2 bg-slate-50/80 border border-slate-200 rounded-xl text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-500 transition-all"
            />
            {searchFilter && (
              <button
                onClick={() => setSearchFilter("")}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          {/* Intent Filter Dropdown */}
          {availableIntents.length > 0 && (
            <div className="flex items-center gap-1.5 bg-slate-50/80 border border-slate-200 rounded-xl px-2.5 py-1 text-xs">
              <Filter className="w-3 h-3 text-slate-400" />
              <select
                value={intentFilter}
                onChange={(e) => setIntentFilter(e.target.value)}
                className="bg-transparent text-slate-700 text-xs font-medium focus:outline-none capitalize py-1 cursor-pointer"
              >
                <option value="all">All Intents ({availableIntents.length})</option>
                {availableIntents.map((intent) => (
                  <option key={intent} value={intent} className="capitalize">
                    {intent}
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* Quick Expand / Collapse all */}
          {viewMode === "cards" && (
            <div className="flex items-center gap-1.5">
              <button
                onClick={handleExpandAll}
                className="px-2.5 py-1.5 rounded-lg text-[11px] font-semibold text-slate-600 hover:text-indigo-600 hover:bg-indigo-50/60 border border-slate-200 transition-colors"
              >
                Expand All Chunks
              </button>
              <button
                onClick={handleCollapseAll}
                className="px-2.5 py-1.5 rounded-lg text-[11px] font-semibold text-slate-600 hover:text-slate-900 hover:bg-slate-100 border border-slate-200 transition-colors"
              >
                Collapse All
              </button>
            </div>
          )}
        </div>

        {/* Right: Pagination */}
        <div className="flex items-center gap-2 self-end md:self-auto shrink-0">
          <span className="text-xs text-slate-500 font-medium mr-1">
            Showing <strong className="text-slate-800">{filteredChats.length}</strong> of {total}
          </span>
          <button
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            disabled={page === 1 || loading}
            className="p-1.5 rounded-lg bg-white border border-slate-200 text-slate-600 hover:bg-slate-50 disabled:opacity-40 transition-colors shadow-2xs"
            title="Previous Page"
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
          <span className="text-xs font-semibold text-slate-700 px-2.5 py-1 bg-slate-50 border border-slate-200 rounded-lg">
            Page {page} / {totalPages || 1}
          </span>
          <button
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            disabled={page === totalPages || totalPages === 0 || loading}
            className="p-1.5 rounded-lg bg-white border border-slate-200 text-slate-600 hover:bg-slate-50 disabled:opacity-40 transition-colors shadow-2xs"
            title="Next Page"
          >
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* ── Main View (Cards View or Table View) ─────────────── */}
      {loading && chats.length === 0 ? (
        <div className="bg-white rounded-2xl border border-slate-200/80 p-16 text-center shadow-xs">
          <div className="flex flex-col items-center justify-center gap-3">
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-indigo-600" />
            <p className="text-sm font-medium text-slate-600">Loading conversation history...</p>
          </div>
        </div>
      ) : filteredChats.length === 0 ? (
        <div className="bg-white rounded-2xl border border-slate-200/80 p-16 text-center shadow-xs">
          <div className="flex flex-col items-center justify-center gap-2 text-slate-400">
            <MessageSquare className="w-8 h-8 text-slate-300" />
            <p className="text-sm font-semibold text-slate-600">No conversations found</p>
            <p className="text-xs text-slate-400">
              {searchFilter || intentFilter !== "all"
                ? "Try adjusting your search query or intent filter."
                : "No conversation history logged yet."}
            </p>
          </div>
        </div>
      ) : viewMode === "cards" ? (
        /* ═════════════════════════════════════════════════════════
           CARDS VIEW: Spacious, Beautiful & Ultra-Readable
           ═════════════════════════════════════════════════════════ */
        <div className="space-y-4">
          {filteredChats.map((chat, idx) => {
            const isExpanded = !!expandedChatIds[chat.id];
            const isLoadingThis = !!loadingChunks[chat.id];
            const chunks = chat.citations || [];
            const chunkCount = chunks.length > 0 ? chunks.length : chat.chunks_count || 0;

            return (
              <div
                key={chat.id}
                className="bg-white rounded-2xl border border-slate-200/90 shadow-xs hover:border-slate-300 transition-all overflow-hidden"
              >
                {/* 1. Header Ribbon: User Query & Metadata Badges */}
                <div className="p-5 sm:p-6 border-b border-slate-100 bg-gradient-to-r from-slate-50/80 via-white to-slate-50/40 flex flex-col md:flex-row md:items-start justify-between gap-4">
                  {/* Left: User Query */}
                  <div className="space-y-1.5 flex-1">
                    <div className="flex items-center gap-2 text-[11px] font-bold text-slate-500 uppercase tracking-wider">
                      <span className="p-1 rounded-md bg-indigo-50 text-indigo-600">
                        <User className="w-3.5 h-3.5" />
                      </span>
                      <span>User Query #{((page - 1) * limit) + idx + 1}</span>
                      <span className="text-slate-300">•</span>
                      <span className="text-slate-400 font-mono font-normal">
                        {new Date(chat.created_at).toLocaleString()}
                      </span>
                    </div>
                    <h3 className="text-base sm:text-lg font-bold text-slate-900 leading-snug break-words">
                      "{chat.question}"
                    </h3>
                  </div>

                  {/* Right: Metadata Pills */}
                  <div className="flex items-center flex-wrap gap-2 shrink-0">
                    {/* Intent */}
                    <span className="inline-flex items-center px-2.5 py-1 rounded-lg text-xs font-semibold bg-indigo-50 text-indigo-700 border border-indigo-100 capitalize">
                      {chat.intent || "general"}
                    </span>

                    {/* Confidence */}
                    <div
                      className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-bold border ${
                        chat.confidence > 0.7
                          ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                          : chat.confidence > 0.4
                          ? "bg-amber-50 text-amber-700 border-amber-200"
                          : "bg-red-50 text-red-700 border-red-200"
                      }`}
                      title="Confidence Score"
                    >
                      <ShieldCheck className="w-3.5 h-3.5" />
                      {(chat.confidence * 100).toFixed(0)}% Conf
                    </div>

                    {/* Latency */}
                    <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold bg-slate-100 text-slate-700 border border-slate-200">
                      <Clock className="w-3 h-3 text-slate-500" />
                      {chat.response_time_ms < 1000
                        ? `${chat.response_time_ms}ms`
                        : `${(chat.response_time_ms / 1000).toFixed(1)}s`}
                    </span>

                    {/* Feedback */}
                    {chat.was_helpful === true ? (
                      <span className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                        <ThumbsUp className="w-3 h-3 text-emerald-600" /> Helpful
                      </span>
                    ) : chat.was_helpful === false ? (
                      <span className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-xs font-semibold bg-red-50 text-red-700 border border-red-200">
                        <ThumbsUp className="w-3 h-3 rotate-180 text-red-600" /> Not Helpful
                      </span>
                    ) : null}

                    {/* Session / Trace ID */}
                    {chat.session_id && (
                      <button
                        onClick={() => copyToClipboard(chat.session_id!, `trace-${chat.id}`)}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-mono text-slate-600 bg-white border border-slate-200 hover:bg-slate-50 transition-colors"
                        title={`Copy Session ID: ${chat.session_id}`}
                      >
                        <Activity className="w-3 h-3 text-indigo-500" />
                        <span className="truncate max-w-[80px]">{chat.session_id}</span>
                        {copiedId === `trace-${chat.id}` ? (
                          <Check className="w-3 h-3 text-emerald-600" />
                        ) : (
                          <Copy className="w-3 h-3 text-slate-400" />
                        )}
                      </button>
                    )}
                  </div>
                </div>

                {/* 2. Chatbot Response: Wide, Spacious & Fully Formatted */}
                <div className="p-5 sm:p-6 bg-white space-y-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2 text-xs font-bold text-slate-600 uppercase tracking-wider">
                      <span className="p-1 rounded-md bg-emerald-50 text-emerald-700">
                        <Bot className="w-3.5 h-3.5" />
                      </span>
                      <span>Chatbot AI Response</span>
                    </div>

                    <button
                      onClick={() => copyToClipboard(chat.answer, `answer-${chat.id}`)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium text-slate-500 hover:text-indigo-600 hover:bg-indigo-50/50 transition-colors border border-transparent hover:border-indigo-100"
                      title="Copy response markdown"
                    >
                      {copiedId === `answer-${chat.id}` ? (
                        <>
                          <Check className="w-3.5 h-3.5 text-emerald-600" />
                          <span className="text-emerald-600 font-semibold">Copied Response!</span>
                        </>
                      ) : (
                        <>
                          <Copy className="w-3.5 h-3.5" />
                          <span>Copy Response</span>
                        </>
                      )}
                    </button>
                  </div>

                  {/* Complete, wide markdown response container */}
                  <div className="p-5 rounded-xl bg-slate-50/80 border border-slate-200/80 text-slate-800 text-sm leading-relaxed prose prose-slate max-w-none shadow-2xs font-normal selection:bg-indigo-100">
                    <ReactMarkdown>{chat.answer}</ReactMarkdown>
                  </div>
                </div>

                {/* 3. Grounding Sources Action Bar */}
                <div className="px-5 sm:px-6 py-3.5 bg-slate-50/60 border-t border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => handleToggleExpandChunks(chat)}
                      className={`inline-flex items-center gap-2 px-3.5 py-1.5 rounded-xl text-xs font-semibold transition-all shadow-xs border ${
                        isExpanded
                          ? "bg-indigo-600 text-white border-indigo-600 shadow-indigo-100"
                          : "bg-white text-indigo-700 border-indigo-200 hover:bg-indigo-50 hover:border-indigo-300"
                      }`}
                    >
                      <Layers className={`w-3.5 h-3.5 ${isLoadingThis ? "animate-spin" : ""}`} />
                      <span>
                        {isLoadingThis
                          ? "Loading Chunks..."
                          : isExpanded
                          ? `Hide Source Chunks (${chunkCount > 0 ? chunkCount : "8"})`
                          : `View ${chunkCount > 0 ? chunkCount : "8"} Source Chunks Used`}
                      </span>
                      {isExpanded ? (
                        <ChevronUp className="w-3.5 h-3.5" />
                      ) : (
                        <ChevronDown className="w-3.5 h-3.5" />
                      )}
                    </button>

                    <button
                      onClick={() => handleOpenModal(chat)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold text-slate-700 bg-white border border-slate-200 hover:bg-slate-50 hover:text-slate-900 transition-colors shadow-xs"
                      title="Inspect all chunks in Deep Dive Fullscreen Modal"
                    >
                      <Maximize2 className="w-3.5 h-3.5 text-slate-500" />
                      <span>Deep Dive Inspector</span>
                    </button>
                  </div>

                  <span className="text-[11px] text-slate-500 italic">
                    {chunkCount > 0
                      ? `${chunkCount} chunks retrieved and ranked by cross-encoder`
                      : "Click to load and inspect source chunks"}
                  </span>
                </div>

                {/* 4. Expanded Source Chunks Grid */}
                {isExpanded && (
                  <div className="p-5 sm:p-6 bg-gradient-to-b from-indigo-50/40 to-slate-50/60 border-t border-indigo-100/90 space-y-4">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <div className="p-1.5 rounded-lg bg-indigo-600 text-white shadow-2xs">
                          <Layers className="w-4 h-4" />
                        </div>
                        <div>
                          <h4 className="text-sm font-bold text-slate-900">
                            Exact Source Chunks ({chunks.length}) Fed Into LLM Context
                          </h4>
                          <p className="text-xs text-slate-500">
                            The chatbot synthesized the response above directly from these chunks. Ordered by relevance score.
                          </p>
                        </div>
                      </div>
                    </div>

                    {isLoadingThis ? (
                      <div className="p-10 text-center bg-white rounded-xl border border-indigo-100 flex flex-col items-center justify-center gap-2.5">
                        <div className="animate-spin rounded-full h-7 w-7 border-b-2 border-indigo-600" />
                        <span className="text-xs font-medium text-slate-600">
                          Retrieving and formatting the 8 source chunks...
                        </span>
                      </div>
                    ) : chunks.length === 0 ? (
                      <div className="p-6 text-center bg-white rounded-xl border border-slate-200 text-slate-500 text-xs">
                        No grounding chunks recorded for this response (e.g. greeting or hardcoded reply).
                      </div>
                    ) : (
                      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                        {chunks.map((chunk, chunkIdx) => {
                          const chunkText = chunk.chunk_text || chunk.text || "";
                          const filename = chunk.filename || chunk.title || "Document";
                          const score = chunk.relevance_score ?? 0;
                          const isTextExpanded = expandedChunkTexts[`${chat.id}-${chunkIdx}`];
                          const isLong = chunkText.length > 300;

                          return (
                            <div
                              key={chunkIdx}
                              className="bg-white rounded-xl border border-slate-200/90 shadow-xs hover:border-indigo-300 hover:shadow-sm transition-all p-4 flex flex-col justify-between"
                            >
                              <div>
                                {/* Chunk Card Header */}
                                <div className="flex items-start justify-between gap-2 pb-2.5 mb-2.5 border-b border-slate-100">
                                  <div className="flex items-center gap-2 flex-wrap">
                                    <span className="px-2 py-0.5 rounded-md bg-slate-900 text-white font-mono text-[11px] font-bold">
                                      #{chunkIdx + 1}
                                    </span>
                                    <span
                                      className="text-xs font-bold text-slate-900 truncate max-w-[220px]"
                                      title={filename}
                                    >
                                      {filename}
                                    </span>
                                    {typeof chunk.chunk_index === "number" && (
                                      <span className="text-[11px] text-slate-400 font-mono">
                                        [Chunk #{chunk.chunk_index}]
                                      </span>
                                    )}
                                  </div>
                                  <div className="flex items-center gap-1.5 shrink-0">
                                    {renderTrustBadge(chunk.source_type, chunk.trust_score)}
                                    <span
                                      className="px-2 py-0.5 rounded-full text-xs font-bold bg-indigo-50 text-indigo-700 border border-indigo-100"
                                      title="Relevance / Rerank Score"
                                    >
                                      Score: {score.toFixed(3)}
                                    </span>
                                  </div>
                                </div>

                                {/* Chunk Content Body */}
                                <div className="p-3.5 rounded-lg bg-slate-50/80 border border-slate-100 font-sans text-xs text-slate-700 leading-relaxed break-words whitespace-pre-wrap">
                                  {chunkText ? (
                                    isLong && !isTextExpanded ? (
                                      <>
                                        {highlightTerms(chunkText.slice(0, 300), chat.question)}
                                        <span className="text-slate-400">...</span>
                                      </>
                                    ) : (
                                      highlightTerms(chunkText, chat.question)
                                    )
                                  ) : (
                                    <span className="italic text-slate-400">
                                      (Reference cited from {filename})
                                    </span>
                                  )}
                                </div>

                                {isLong && (
                                  <button
                                    onClick={() => toggleChunkTextExpanded(`${chat.id}-${chunkIdx}`)}
                                    className="mt-2 text-indigo-600 hover:text-indigo-800 text-[11px] font-bold flex items-center gap-1"
                                  >
                                    {isTextExpanded ? "Show Less" : "Show Full Chunk Content"}
                                  </button>
                                )}
                              </div>

                              {/* Chunk Card Footer */}
                              <div className="mt-3 pt-2.5 border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-500">
                                <div className="flex items-center gap-2">
                                  {chunk.category && (
                                    <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-600 text-[10px] font-semibold capitalize">
                                      {chunk.category}
                                    </span>
                                  )}
                                  <span>{chunkText ? `${chunkText.length} characters` : ""}</span>
                                </div>
                                {chunkText && (
                                  <button
                                    onClick={() => copyToClipboard(chunkText, `chunk-${chat.id}-${chunkIdx}`)}
                                    className="inline-flex items-center gap-1 text-slate-500 hover:text-indigo-600 transition-colors font-semibold"
                                    title="Copy Chunk Text"
                                  >
                                    {copiedId === `chunk-${chat.id}-${chunkIdx}` ? (
                                      <>
                                        <Check className="w-3.5 h-3.5 text-emerald-600" />
                                        <span className="text-emerald-600 font-bold">Copied!</span>
                                      </>
                                    ) : (
                                      <>
                                        <Copy className="w-3.5 h-3.5" />
                                        <span>Copy Chunk</span>
                                      </>
                                    )}
                                  </button>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      ) : (
        /* ═════════════════════════════════════════════════════════
           TABLE VIEW: Fixed Single <tbody> (No Misalignment)
           ═════════════════════════════════════════════════════════ */
        <div className="bg-white rounded-2xl border border-slate-200/90 shadow-xs overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse table-fixed">
              <thead>
                <tr className="bg-slate-50/90 border-b border-slate-200 text-xs uppercase tracking-wider text-slate-600">
                  <th className="p-4 font-bold w-1/4">User Query</th>
                  <th className="p-4 font-bold w-1/2">Chatbot Response</th>
                  <th className="p-4 font-bold w-1/4">Metadata & Source Chunks</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredChats.map((chat) => {
                  const isExpanded = !!expandedChatIds[chat.id];
                  const isLoadingThis = !!loadingChunks[chat.id];
                  const chunks = chat.citations || [];
                  const chunkCount = chunks.length > 0 ? chunks.length : chat.chunks_count || 0;

                  return (
                    <tr
                      key={chat.id}
                      className={`align-top transition-colors ${
                        isExpanded ? "bg-indigo-50/30" : "hover:bg-slate-50/60"
                      }`}
                    >
                      {/* Column 1: Query & Timestamp */}
                      <td className="p-4 align-top">
                        <div className="space-y-1.5">
                          <p className="text-sm font-bold text-slate-900 break-words leading-snug">
                            {chat.question}
                          </p>
                          <span className="text-[11px] text-slate-400 font-mono block">
                            {new Date(chat.created_at).toLocaleString()}
                          </span>
                        </div>
                      </td>

                      {/* Column 2: Chatbot Response (Spacious & Clean) */}
                      <td className="p-4 align-top">
                        <div className="p-4 rounded-xl bg-slate-50/80 border border-slate-200/80 text-sm text-slate-800 leading-relaxed break-words prose prose-slate max-w-none shadow-2xs">
                          <ReactMarkdown>{chat.answer}</ReactMarkdown>
                        </div>
                      </td>

                      {/* Column 3: Metadata & Source Chunks Toggle */}
                      <td className="p-4 align-top">
                        <div className="space-y-3">
                          {/* Metadata chips */}
                          <div className="space-y-1.5 text-xs">
                            <div className="flex items-center gap-1.5">
                              <span className="font-semibold text-slate-500 w-16">Intent:</span>
                              <span className="px-2 py-0.5 rounded font-semibold bg-indigo-50 text-indigo-700 border border-indigo-100 capitalize text-[11px]">
                                {chat.intent || "general"}
                              </span>
                            </div>
                            <div className="flex items-center gap-1.5">
                              <span className="font-semibold text-slate-500 w-16">Conf:</span>
                              <span className="font-bold text-emerald-600">
                                {(chat.confidence * 100).toFixed(0)}%
                              </span>
                            </div>
                            <div className="flex items-center gap-1.5">
                              <span className="font-semibold text-slate-500 w-16">Latency:</span>
                              <span className="text-slate-600 font-medium">
                                {chat.response_time_ms < 1000
                                  ? `${chat.response_time_ms}ms`
                                  : `${(chat.response_time_ms / 1000).toFixed(1)}s`}
                              </span>
                            </div>
                          </div>

                          {/* Toggle Chunks Button */}
                          <div className="pt-2 border-t border-slate-100 flex flex-col gap-1.5">
                            <button
                              onClick={() => handleToggleExpandChunks(chat)}
                              className={`w-full inline-flex items-center justify-between px-3 py-1.5 rounded-lg text-xs font-semibold border transition-all ${
                                isExpanded
                                  ? "bg-indigo-600 text-white border-indigo-600"
                                  : "bg-white text-indigo-700 border-indigo-200 hover:bg-indigo-50"
                              }`}
                            >
                              <div className="flex items-center gap-1.5">
                                <Layers className="w-3.5 h-3.5" />
                                <span>{chunkCount > 0 ? `${chunkCount} Chunks` : "8 Chunks"}</span>
                              </div>
                              {isExpanded ? (
                                <ChevronUp className="w-3.5 h-3.5" />
                              ) : (
                                <ChevronDown className="w-3.5 h-3.5" />
                              )}
                            </button>

                            <button
                              onClick={() => handleOpenModal(chat)}
                              className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium text-slate-700 bg-white border border-slate-200 hover:bg-slate-50"
                            >
                              <Maximize2 className="w-3 h-3 text-slate-500" />
                              <span>Inspect Fullscreen</span>
                            </button>
                          </div>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ── Deep-Dive Fullscreen Modal Inspector for 8 Chunks (Portaled to document.body) ─── */}
      {mounted && modalChat && createPortal(
        <div 
          className="fixed inset-0 z-[9999] flex items-center justify-center p-4 sm:p-6 bg-slate-950/75 backdrop-blur-sm animate-in fade-in duration-200"
          onClick={(e) => {
            if (e.target === e.currentTarget) setModalChat(null);
          }}
        >
          <div 
            className="bg-white rounded-2xl border border-slate-200 shadow-2xl w-full max-w-5xl max-h-[90vh] flex flex-col overflow-hidden relative z-[10000]"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Modal Header */}
            <div className="p-5 border-b border-slate-200 flex items-center justify-between bg-slate-50">
              <div className="flex items-center gap-3">
                <div className="p-2 rounded-xl bg-indigo-600 text-white shadow-sm">
                  <Layers className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-base font-bold text-slate-900">
                    Source Chunks Inspector ({modalChat.citations?.length || 0} Chunks)
                  </h3>
                  <p className="text-xs text-slate-500">
                    Inspecting knowledge chunks utilized by the RAG pipeline to generate the answer.
                  </p>
                </div>
              </div>
              <button
                onClick={() => setModalChat(null)}
                className="p-2 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Modal Sub-Header: Question & Answer Preview */}
            <div className="p-4 bg-indigo-50/50 border-b border-indigo-100 flex flex-col md:flex-row gap-4 text-xs">
              <div className="flex-1 space-y-1">
                <span className="font-bold text-slate-500 uppercase tracking-wider text-[10px]">
                  User Query:
                </span>
                <p className="font-semibold text-slate-900 text-sm">{modalChat.question}</p>
              </div>
              <div className="flex-1 space-y-1 max-h-24 overflow-y-auto">
                <span className="font-bold text-slate-500 uppercase tracking-wider text-[10px]">
                  Chatbot Response:
                </span>
                <p className="text-slate-700 text-xs line-clamp-3">{modalChat.answer}</p>
              </div>
            </div>

            {/* Modal Body: Tabs & Chunk Viewer */}
            <div className="flex-1 overflow-hidden flex flex-col md:flex-row">
              {/* Left Column: Chunk Navigation List */}
              <div className="w-full md:w-80 border-r border-slate-200 bg-slate-50/60 p-3 overflow-y-auto space-y-2">
                <div className="flex items-center justify-between px-1 mb-2">
                  <span className="text-[11px] font-bold text-slate-500 uppercase tracking-wider">
                    Ranked Chunks
                  </span>
                  <span className="text-[10px] text-slate-400">
                    {modalChat.citations?.length || 0} Total
                  </span>
                </div>

                {loadingChunks[modalChat.id] ? (
                  <div className="p-6 text-center text-xs text-slate-500 flex flex-col items-center gap-2">
                    <div className="animate-spin rounded-full h-5 w-5 border-b-2 border-indigo-600" />
                    <span>Loading chunks...</span>
                  </div>
                ) : !modalChat.citations || modalChat.citations.length === 0 ? (
                  <div className="p-4 text-center text-xs text-slate-400">No chunks recorded.</div>
                ) : (
                  modalChat.citations.map((ch, idx) => {
                    const isSelected = modalActiveChunk === idx;
                    const filename = ch.filename || ch.title || "Document";
                    return (
                      <button
                        key={idx}
                        onClick={() => setModalActiveChunk(idx)}
                        className={`w-full text-left p-3 rounded-xl border transition-all flex flex-col gap-1.5 ${
                          isSelected
                            ? "bg-white border-indigo-500 shadow-sm ring-2 ring-indigo-500/10"
                            : "bg-white/80 border-slate-200 hover:bg-white hover:border-slate-300"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-1 w-full">
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
                              isSelected ? "bg-indigo-600 text-white" : "bg-slate-200 text-slate-700"
                            }`}
                          >
                            #{idx + 1}
                          </span>
                          <span className="text-[11px] font-semibold text-indigo-600 font-mono">
                            {(ch.relevance_score ?? 0).toFixed(3)}
                          </span>
                        </div>
                        <p className="text-xs font-semibold text-slate-800 truncate w-full" title={filename}>
                          {filename}
                        </p>
                        <div className="flex items-center justify-between text-[10px] text-slate-500">
                          <span className="capitalize">{ch.source_type?.replace("_", " ") || "Uploaded"}</span>
                          {typeof ch.chunk_index === "number" && <span>Chunk #{ch.chunk_index}</span>}
                        </div>
                      </button>
                    );
                  })
                )}
              </div>

              {/* Right Column: Active Chunk Detail Viewer */}
              <div className="flex-1 p-6 overflow-y-auto flex flex-col justify-between bg-white">
                {modalChat.citations && modalChat.citations[modalActiveChunk] ? (
                  (() => {
                    const activeChunk = modalChat.citations[modalActiveChunk];
                    const activeText = activeChunk.chunk_text || activeChunk.text || "";
                    const activeFilename = activeChunk.filename || activeChunk.title || "Document";

                    return (
                      <div className="space-y-4">
                        {/* Active Chunk Header */}
                        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-slate-100">
                          <div>
                            <div className="flex items-center gap-2">
                              <span className="px-2.5 py-1 rounded-lg bg-slate-900 text-white font-mono text-xs font-bold">
                                Chunk Rank #{modalActiveChunk + 1}
                              </span>
                              <h4 className="text-base font-bold text-slate-900">{activeFilename}</h4>
                            </div>
                            <p className="text-xs text-slate-500 mt-1">
                              {typeof activeChunk.chunk_index === "number"
                                ? `Section Chunk #${activeChunk.chunk_index}`
                                : "Knowledge Base Section"}
                              {activeChunk.category ? ` • Category: ${activeChunk.category}` : ""}
                            </p>
                          </div>
                          <div className="flex items-center gap-2">
                            {renderTrustBadge(activeChunk.source_type, activeChunk.trust_score)}
                            <span className="px-3 py-1 rounded-full text-xs font-bold bg-indigo-50 text-indigo-700 border border-indigo-200">
                              Score: {(activeChunk.relevance_score ?? 0).toFixed(3)}
                            </span>
                          </div>
                        </div>

                        {/* Search in this chunk */}
                        <div className="flex items-center gap-2">
                          <div className="relative flex-1">
                            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                            <input
                              type="text"
                              placeholder="Search words inside this chunk text..."
                              value={modalSearchFilter}
                              onChange={(e) => setModalSearchFilter(e.target.value)}
                              className="w-full pl-9 pr-3 py-1.5 bg-slate-50 border border-slate-200 rounded-lg text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-500"
                            />
                            {modalSearchFilter && (
                              <button
                                onClick={() => setModalSearchFilter("")}
                                className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                              >
                                <X className="w-3 h-3" />
                              </button>
                            )}
                          </div>
                          <button
                            onClick={() => copyToClipboard(activeText, "modal-chunk-active")}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 transition-colors shadow-xs"
                          >
                            {copiedId === "modal-chunk-active" ? (
                              <>
                                <Check className="w-3.5 h-3.5 text-emerald-600" />
                                <span className="text-emerald-600">Copied!</span>
                              </>
                            ) : (
                              <>
                                <Copy className="w-3.5 h-3.5 text-slate-500" />
                                <span>Copy Text</span>
                              </>
                            )}
                          </button>
                        </div>

                        {/* Full Chunk Text */}
                        <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 text-sm text-slate-800 leading-relaxed font-mono whitespace-pre-wrap max-h-[48vh] overflow-y-auto selection:bg-indigo-100">
                          {activeText ? (
                            highlightTerms(activeText, modalSearchFilter || modalChat.question)
                          ) : (
                            <span className="text-slate-400 italic">No text content available for this citation.</span>
                          )}
                        </div>

                        {/* Chunk Stats Footer */}
                        <div className="flex items-center justify-between text-xs text-slate-500 pt-2 border-t border-slate-100">
                          <span>
                            Length: {activeText.length} characters • ~{Math.ceil(activeText.split(/\s+/).length)} words
                          </span>
                          {activeChunk.chunk_id && (
                            <span className="font-mono text-[10px] text-slate-400">
                              Chunk ID: {activeChunk.chunk_id}
                            </span>
                          )}
                        </div>
                      </div>
                    );
                  })()
                ) : (
                  <div className="p-12 text-center text-slate-400 text-sm">
                    Select a chunk from the left panel to inspect its full text.
                  </div>
                )}
              </div>
            </div>

            {/* Modal Footer */}
            <div className="p-4 border-t border-slate-200 bg-slate-50 flex items-center justify-between">
              <span className="text-xs text-slate-500">
                Grounding chunks are extracted using Hybrid Dense + BM25 Retrieval and scored by Cross-Encoder Reranker.
              </span>
              <button
                onClick={() => setModalChat(null)}
                className="px-4 py-2 rounded-xl bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800 transition-colors"
              >
                Close Inspector
              </button>
            </div>
          </div>
        </div>,
        document.body
      )}
    </div>
  );
}
