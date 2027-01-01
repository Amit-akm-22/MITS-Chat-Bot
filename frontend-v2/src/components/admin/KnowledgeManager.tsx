"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import {
  Upload, Globe, CheckCircle2, AlertCircle, Loader2, Sparkles,
  Server, FileText, Database, X, Trash2, Search, ChevronDown,
  ChevronRight, Pencil, Save, XCircle, RefreshCw, Zap, Square, Activity
} from "lucide-react";
import { getApiUrl } from "@/lib/api-config";

interface DocumentData {
  id: string;
  filename: string;
  category: string;
  chunk_count: number;
  created_at: string;
}

interface DocumentChunk {
  id: string;
  chunk_index: number;
  content: string;
  token_count: number;
}

interface SearchMatchedChunk {
  id: string;
  chunk_index: number;
  content: string;
  token_count: number;
}

interface SearchDocumentResult extends DocumentData {
  matched_chunks: SearchMatchedChunk[];
}

interface CrawlEventLog {
  ts: string;
  level: string;
  message: string;
}

interface LiveCrawlState {
  job_id: string | null;
  status: string;
  is_running: boolean;
  phase: string;
  target_url: string;
  current_url: string;
  progress_percent: number;
  max_pages: number;
  visited_count: number;
  scraped_count: number;
  queue_remaining: number;
  remaining_estimate: number;
  discovered_total: number;
  pages_to_ingest: number;
  pages_ingested: number;
  chunks_indexed: number;
  duplicates_skipped: number;
  pdfs_discovered: number;
  errors_count: number;
  error_message: string | null;
  elapsed_seconds: number;
  cancel_requested: boolean;
  recent_events: CrawlEventLog[];
}

// ── Chunk Edit State per chunk id ──────────────────────────
interface ChunkEditState {
  editText: string;
  isSaving: boolean;
  saveResult: "success" | "error" | "warn" | null;
  saveMessage: string;
}

// ── Inline Chunk Card (shared between search results & modal) ──
function ChunkCard({
  chunk,
  searchQuery,
  token,
  onSaved,
}: {
  chunk: DocumentChunk | SearchMatchedChunk;
  searchQuery: string;
  token: string;
  onSaved: (chunkId: string, newContent: string, newTokenCount: number) => void;
}) {
  const [isEditing, setIsEditing] = useState(false);
  const [editText, setEditText] = useState(chunk.content);
  const [isSaving, setIsSaving] = useState(false);
  const [saveResult, setSaveResult] = useState<"success" | "error" | "warn" | null>(null);
  const [saveMessage, setSaveMessage] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // Auto-resize textarea
  useEffect(() => {
    if (isEditing && textareaRef.current) {
      textareaRef.current.style.height = "auto";
      textareaRef.current.style.height = `${textareaRef.current.scrollHeight}px`;
      textareaRef.current.focus();
    }
  }, [isEditing, editText]);

  const handleSave = async () => {
    const trimmed = editText.trim();
    if (!trimmed) return;
    if (trimmed === chunk.content) {
      setIsEditing(false);
      return;
    }

    setIsSaving(true);
    setSaveResult(null);

    try {
      const res = await fetch(getApiUrl(`/admin/chunks/${chunk.id}`), {
        method: "PATCH",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ content: trimmed }),
      });

      const data = await res.json();

      if (!res.ok) {
        setSaveResult("error");
        setSaveMessage(data.detail || "Failed to save chunk.");
      } else if (data.embedding_updated === false) {
        setSaveResult("warn");
        setSaveMessage(data.warning || "Saved but re-embedding failed.");
        onSaved(chunk.id, trimmed, data.token_count ?? trimmed.split(/\s+/).length);
        setTimeout(() => {
          setSaveResult(null);
          setIsEditing(false);
        }, 4000);
      } else {
        setSaveResult("success");
        setSaveMessage("Re-embedded & live!");
        onSaved(chunk.id, trimmed, data.token_count ?? trimmed.split(/\s+/).length);
        setTimeout(() => {
          setSaveResult(null);
          setIsEditing(false);
        }, 2000);
      }
    } catch (err) {
      setSaveResult("error");
      setSaveMessage("Network error. Please try again.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleCancel = () => {
    setEditText(chunk.content);
    setIsEditing(false);
    setSaveResult(null);
  };

  const highlightText = (text: string, query: string) => {
    if (!query.trim() || isEditing) return <span>{text}</span>;
    const escaped = query.replace(/[.*+?^${}()|[\\]\\]/g, "\\$&");
    const parts = text.split(new RegExp(`(${escaped})`, "gi"));
    return (
      <>
        {parts.map((part, i) =>
          part.toLowerCase() === query.toLowerCase() ? (
            <mark key={i} className="bg-amber-200 text-amber-950 rounded px-0.5 font-bold">
              {part}
            </mark>
          ) : (
            <span key={i}>{part}</span>
          )
        )}
      </>
    );
  };

  return (
    <div className="bg-white border border-slate-200 rounded-xl overflow-hidden shadow-xs group/chunk transition-all hover:border-indigo-200 hover:shadow-md">
      {/* Chunk Header */}
      <div className="flex items-center justify-between px-3.5 py-2 bg-slate-50 border-b border-slate-100">
        <div className="flex items-center gap-2 text-xs text-slate-500 font-mono">
          <span className="font-bold text-indigo-700 bg-indigo-50 border border-indigo-100 px-2 py-0.5 rounded text-[11px]">
            Chunk #{chunk.chunk_index}
          </span>
          <span className="text-slate-300">•</span>
          <span className="text-slate-500 text-[11px]">
            {isEditing
              ? `${editText.trim().split(/\s+/).filter(Boolean).length} tokens (editing)`
              : `${chunk.token_count} tokens`}
          </span>
          {saveResult === "success" && (
            <span className="inline-flex items-center gap-1 text-emerald-700 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded-full font-semibold text-[10px] animate-in fade-in">
              <Zap className="w-3 h-3" /> {saveMessage}
            </span>
          )}
          {saveResult === "warn" && (
            <span className="inline-flex items-center gap-1 text-amber-700 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded-full font-semibold text-[10px]">
              <AlertCircle className="w-3 h-3" /> {saveMessage}
            </span>
          )}
          {saveResult === "error" && (
            <span className="inline-flex items-center gap-1 text-red-700 bg-red-50 border border-red-200 px-2 py-0.5 rounded-full font-semibold text-[10px]">
              <XCircle className="w-3 h-3" /> {saveMessage}
            </span>
          )}
        </div>

        {/* Action buttons */}
        <div className="flex items-center gap-1.5">
          {isEditing ? (
            <>
              <button
                onClick={handleSave}
                disabled={isSaving}
                className="inline-flex items-center gap-1.5 px-3 py-1 text-xs font-bold bg-indigo-600 hover:bg-indigo-700 disabled:bg-indigo-300 text-white rounded-lg transition-colors shadow-sm"
                title="Save & re-embed"
              >
                {isSaving ? (
                  <><Loader2 className="w-3.5 h-3.5 animate-spin" /> Re-embedding...</>
                ) : (
                  <><Save className="w-3.5 h-3.5" /> Save & Re-embed</>
                )}
              </button>
              <button
                onClick={handleCancel}
                disabled={isSaving}
                className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-semibold text-slate-600 hover:text-slate-900 bg-white hover:bg-slate-100 border border-slate-200 rounded-lg transition-colors"
                title="Cancel edit"
              >
                <XCircle className="w-3.5 h-3.5" /> Cancel
              </button>
            </>
          ) : (
            <button
              onClick={() => {
                setEditText(chunk.content);
                setIsEditing(true);
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-semibold text-slate-500 hover:text-indigo-700 hover:bg-indigo-50 border border-slate-200 hover:border-indigo-200 rounded-lg transition-all opacity-0 group-hover/chunk:opacity-100"
              title="Edit chunk content"
            >
              <Pencil className="w-3.5 h-3.5" /> Edit
            </button>
          )}
        </div>
      </div>

      {/* Chunk Content */}
      <div className="p-4">
        {isEditing ? (
          <textarea
            ref={textareaRef}
            value={editText}
            onChange={(e) => setEditText(e.target.value)}
            disabled={isSaving}
            className="w-full text-sm text-slate-800 font-mono leading-relaxed resize-none bg-indigo-50/50 border border-indigo-300 rounded-lg p-3 outline-none focus:ring-2 focus:ring-indigo-500/30 focus:border-indigo-500 transition-all min-h-[80px] disabled:opacity-60"
            placeholder="Edit chunk content..."
            onKeyDown={(e) => {
              // Ctrl+Enter / Cmd+Enter saves
              if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                e.preventDefault();
                handleSave();
              }
              // Escape cancels
              if (e.key === "Escape") handleCancel();
            }}
          />
        ) : (
          <p className="text-sm text-slate-700 whitespace-pre-wrap font-mono leading-relaxed">
            {highlightText(chunk.content, searchQuery)}
          </p>
        )}

        {isEditing && (
          <p className="text-[10px] text-slate-400 mt-2 font-medium">
            💡 <kbd className="bg-slate-100 border border-slate-200 px-1 py-0.5 rounded text-[9px] font-mono">Ctrl+Enter</kbd> to save &nbsp;•&nbsp;
            <kbd className="bg-slate-100 border border-slate-200 px-1 py-0.5 rounded text-[9px] font-mono">Esc</kbd> to cancel
            &nbsp;•&nbsp; Saving will automatically re-embed the text and update the vector database.
          </p>
        )}
      </div>
    </div>
  );
}


export function KnowledgeManager({ token }: { token: string }) {
  const [file, setFile] = useState<File | null>(null);
  const [uploadMethod, setUploadMethod] = useState<"file" | "paste">("file");
  const [pastedText, setPastedText] = useState("");
  const [pastedTitle, setPastedTitle] = useState("");
  const [uploadStatus, setUploadStatus] = useState<"idle" | "uploading" | "success" | "error">("idle");
  const [crawlStatus, setCrawlStatus] = useState<"idle" | "crawling" | "success" | "error">("idle");
  const [crawlUrl, setCrawlUrl] = useState("https://web.mitsgwalior.in/");
  const [crawlMaxPages, setCrawlMaxPages] = useState<number>(150);
  const [liveCrawl, setLiveCrawl] = useState<LiveCrawlState | null>(null);
  const [isStoppingCrawl, setIsStoppingCrawl] = useState(false);
  const lastIngestedRefreshRef = useRef<number>(0);

  const [documents, setDocuments] = useState<DocumentData[]>([]);
  const [selectedDoc, setSelectedDoc] = useState<DocumentData | null>(null);
  const [chunks, setChunks] = useState<DocumentChunk[]>([]);
  const [loadingDocs, setLoadingDocs] = useState(true);
  const [loadingChunks, setLoadingChunks] = useState(false);

  // Single unified search state
  const [searchQuery, setSearchQuery] = useState("");
  const [isSearching, setIsSearching] = useState(false);
  const [searchResults, setSearchResults] = useState<SearchDocumentResult[] | null>(null);
  const [searchStats, setSearchStats] = useState<{ totalDocs: number; totalChunks: number } | null>(null);
  const [expandedDocIds, setExpandedDocIds] = useState<Record<string, boolean>>({});

  const toggleDocExpanded = (id: string) => {
    setExpandedDocIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  // ── Handle saved chunk from ChunkCard (update local state) ──
  const handleChunkSaved = useCallback((chunkId: string, newContent: string, newTokenCount: number) => {
    // Update in modal chunks list
    setChunks((prev) =>
      prev.map((c) =>
        c.id === chunkId ? { ...c, content: newContent, token_count: newTokenCount } : c
      )
    );
    // Update in search results
    setSearchResults((prev) =>
      prev
        ? prev.map((doc) => ({
            ...doc,
            matched_chunks: doc.matched_chunks.map((ch) =>
              ch.id === chunkId ? { ...ch, content: newContent, token_count: newTokenCount } : ch
            ),
          }))
        : null
    );
  }, []);

  const [crawlLogs, setCrawlLogs] = useState<Array<{ id: string; pages_processed: number; chunks_indexed: number; errors: number; elapsed_seconds: number; summary: string; created_at?: string | null }>>([]);

  const fetchDocuments = async () => {
    setLoadingDocs(true);
    try {
      const [res, logsRes] = await Promise.all([
        fetch(getApiUrl("/admin/documents"), { headers: { Authorization: `Bearer ${token}` } }),
        fetch(getApiUrl("/admin/crawl-logs?limit=5"), { headers: { Authorization: `Bearer ${token}` } }),
      ]);
      if (res.ok) setDocuments(await res.json());
      if (logsRes.ok) setCrawlLogs(await logsRes.json());
    } catch (err) {
      console.error(err);
    } finally {
      setLoadingDocs(false);
    }
  };

  const handleDeleteDocument = async (docId: string) => {
    if (!confirm("Are you sure you want to permanently delete this document and all its vector chunks?")) return;
    try {
      const res = await fetch(getApiUrl(`/admin/documents/${docId}`), {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        fetchDocuments();
        if (searchResults) setSearchResults((prev) => prev ? prev.filter((d) => d.id !== docId) : null);
      } else {
        alert("Failed to delete document.");
      }
    } catch (err) {
      console.error(err);
    }
  };

  const fetchCrawlStatus = useCallback(async () => {
    try {
      const res = await fetch(getApiUrl("/admin/crawl/status"), {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) return null;
      const data: LiveCrawlState = await res.json();
      setLiveCrawl(data);
      if (data.is_running) {
        setCrawlStatus("crawling");
        if (
          data.pages_ingested > lastIngestedRefreshRef.current &&
          (data.pages_ingested === 1 || data.pages_ingested - lastIngestedRefreshRef.current >= 2)
        ) {
          lastIngestedRefreshRef.current = data.pages_ingested;
          fetchDocuments();
        }
      } else if (data.status === "completed") {
        setCrawlStatus("idle");
        setIsStoppingCrawl(false);
        if (data.pages_ingested > 0 && lastIngestedRefreshRef.current !== -1) {
          lastIngestedRefreshRef.current = -1;
          fetchDocuments();
        }
      } else if (data.status === "cancelled" || data.status === "failed") {
        setCrawlStatus("idle");
        setIsStoppingCrawl(false);
        fetchDocuments();
      }
      return data;
    } catch (err) {
      console.error("Failed to fetch crawl status:", err);
      return null;
    }
  }, [token]);

  useEffect(() => {
    fetchDocuments();
    fetchCrawlStatus();
  }, [token]);

  useEffect(() => {
    if (!liveCrawl?.is_running && crawlStatus !== "crawling") return;
    const timer = setInterval(() => {
      fetchCrawlStatus();
    }, 1200);
    return () => clearInterval(timer);
  }, [liveCrawl?.is_running, crawlStatus, fetchCrawlStatus]);

  // Debounced unified search
  useEffect(() => {
    const q = searchQuery.trim();
    if (q.length < 2) {
      setSearchResults(null);
      setSearchStats(null);
      setIsSearching(false);
      return;
    }
    setIsSearching(true);
    const timer = setTimeout(async () => {
      try {
        const res = await fetch(getApiUrl(`/admin/documents/search?q=${encodeURIComponent(q)}`), {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (res.ok) {
          const data = await res.json();
          setSearchResults(data.documents);
          setSearchStats({ totalDocs: data.total_documents, totalChunks: data.total_chunks });
          const expanded: Record<string, boolean> = {};
          data.documents.forEach((d: SearchDocumentResult) => { expanded[d.id] = true; });
          setExpandedDocIds(expanded);
        }
      } catch (err) {
        console.error("Search error:", err);
      } finally {
        setIsSearching(false);
      }
    }, 300);
    return () => clearTimeout(timer);
  }, [searchQuery, token]);

  const fetchChunks = async (docId: string) => {
    setLoadingChunks(true);
    try {
      const res = await fetch(getApiUrl(`/admin/documents/${docId}/chunks`), {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) setChunks(await res.json());
    } catch (err) {
      console.error(err);
    } finally {
      setLoadingChunks(false);
    }
  };

  const handleUpload = async () => {
    let finalFile = file;
    if (uploadMethod === "paste") {
      if (!pastedText.trim()) return;
      const filename = pastedTitle.trim()
        ? `${pastedTitle.replace(/[^a-z0-9]/gi, "_").toLowerCase()}.md`
        : "pasted_knowledge.md";
      const blob = new Blob([pastedText], { type: "text/markdown" });
      finalFile = new File([blob], filename, { type: "text/markdown" });
    }
    if (!finalFile) return;
    setUploadStatus("uploading");
    const formData = new FormData();
    formData.append("file", finalFile);
    try {
      const res = await fetch(getApiUrl("/admin/upload-knowledge"), {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
        body: formData,
      });
      if (res.ok) {
        setUploadStatus("success");
        setTimeout(() => {
          setUploadStatus("idle");
          setFile(null);
          setPastedText("");
          setPastedTitle("");
          fetchDocuments();
        }, 2000);
      } else {
        throw new Error("Upload failed");
      }
    } catch (err) {
      console.error(err);
      setUploadStatus("error");
      setTimeout(() => setUploadStatus("idle"), 3000);
    }
  };

  const handleCrawl = async () => {
    lastIngestedRefreshRef.current = 0;
    setIsStoppingCrawl(false);
    setCrawlStatus("crawling");
    try {
      const res = await fetch(
        getApiUrl(`/admin/crawl?url=${encodeURIComponent(crawlUrl)}&max_pages=${crawlMaxPages}`),
        {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
        }
      );
      if (res.ok) {
        const data = await res.json();
        if (data.crawl) setLiveCrawl(data.crawl);
        await fetchCrawlStatus();
      } else {
        throw new Error("Crawl failed");
      }
    } catch (err) {
      setCrawlStatus("error");
      setTimeout(() => setCrawlStatus("idle"), 3000);
    }
  };

  const handleStopCrawl = async () => {
    setIsStoppingCrawl(true);
    try {
      const res = await fetch(getApiUrl("/admin/crawl/stop"), {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        if (data.crawl) setLiveCrawl(data.crawl);
      }
    } catch (err) {
      console.error("Failed to stop crawl:", err);
      setIsStoppingCrawl(false);
    }
  };

  const highlightDocText = (text: string, query: string) => {
    if (!query.trim()) return <span>{text}</span>;
    const escaped = query.replace(/[.*+?^${}()|[\\]\\]/g, "\\$&");
    const parts = text.split(new RegExp(`(${escaped})`, "gi"));
    return (
      <>
        {parts.map((part, i) =>
          part.toLowerCase() === query.toLowerCase() ? (
            <mark key={i} className="bg-amber-200 text-amber-950 rounded px-0.5 font-bold">{part}</mark>
          ) : (
            <span key={i}>{part}</span>
          )
        )}
      </>
    );
  };

  return (
    <div className="space-y-8 max-w-7xl mx-auto">
      {/* Premium Header */}
      <div className="flex flex-col gap-6 md:flex-row md:items-start md:justify-between relative">
        <div className="flex flex-col z-10">
          <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-indigo-50/80 border border-indigo-100/50 text-indigo-700 text-xs font-bold mb-4 w-max shadow-sm backdrop-blur-sm">
            <span className="relative flex h-2 w-2">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-indigo-400 opacity-75"></span>
              <span className="relative inline-flex rounded-full h-2 w-2 bg-indigo-600"></span>
            </span>
            System Ready
          </div>
          <h2 className="text-3xl md:text-4xl font-extrabold text-transparent bg-clip-text bg-gradient-to-r from-slate-900 via-indigo-900 to-slate-800 tracking-tight">
            Knowledge Management
          </h2>
          <p className="text-slate-500 text-sm mt-3 max-w-md leading-relaxed">
            Upload verified knowledge bases, index raw markdown, or trigger intelligent website crawls to keep the MITS AI ecosystem perfectly synced.
          </p>
        </div>

        {/* AI Prompt Helper Card */}
        <div className="bg-white/80 backdrop-blur-xl border border-indigo-100/60 rounded-3xl p-6 w-full md:max-w-xl shadow-[0_8px_30px_rgb(0,0,0,0.04)] relative overflow-hidden group">
          <div className="absolute top-0 right-0 w-40 h-40 bg-indigo-500/10 rounded-full blur-3xl -mr-10 -mt-10 pointer-events-none transition-all duration-700 group-hover:bg-indigo-500/20"></div>
          <h3 className="text-sm font-bold text-slate-800 flex items-center gap-2 mb-2 relative z-10">
            <Sparkles className="w-4 h-4 text-indigo-500" />
            AI Formatting Prompt
          </h3>
          <p className="text-xs text-slate-500 mb-4 relative z-10">
            Copy this prompt into ChatGPT/Claude along with raw MITS website text to generate perfect Markdown for the "Paste Text" tool below.
          </p>
          <div className="relative">
            <pre className="text-[10px] bg-slate-900 border border-slate-800 text-indigo-50 p-4 rounded-2xl overflow-y-auto max-h-48 whitespace-pre-wrap font-mono select-all cursor-text shadow-inner custom-scrollbar relative z-10 leading-relaxed">
              {`You are an expert Data Engineer specializing in Retrieval-Augmented Generation (RAG) vector embeddings. I am building a highly accurate AI Chatbot for Madhav Institute of Technology & Science (MITS Gwalior).

I am going to provide you with raw, copy-pasted text from a website, document, or syllabus. Your job is to clean, structure, and convert this raw text into a pristine, highly-semantic "Golden Knowledge" Markdown file optimized for our Recursive Character Text Splitter and pgvector storage.

Follow these strict rules:

1. FRONTMATTER: You MUST start the file with a YAML frontmatter block containing metadata. Include: title, url (if known, else "unknown"), date (current year or "unknown"), and an array of 5-8 highly relevant tags.
2. SEMANTIC STRUCTURE: Use clear, hierarchical Markdown headings (H2 ##, H3 ###). Our chunker uses headings and double-newlines as semantic boundaries. Group related concepts under descriptive headings so they are chunked together.
3. ENTITY PROFILES (CRITICAL): If you are listing people, faculty, courses, or events, use a separate ### heading for each entity (e.g. ### Dr. John Doe) and place all their details (email, phone, bio) immediately underneath it. Do not use giant tables for profiles; use individual heading blocks so the chunker packs them perfectly.
4. NO HALLUCINATIONS: Do NOT add information that is not present in the source text.
5. REMOVE JUNK: Strip out navigation menus, footer links, cookie banners, "click here", and irrelevant UI text that got caught in the copy-paste.
6. CONTEXTUALIZE: MITS is "Madhav Institute of Technology & Science, Gwalior". Ensure the context makes it clear it is talking about MITS Gwalior so the vector embedding captures the semantic meaning properly.

Here is the raw text to convert:

[PASTE YOUR RAW MITS WEBSITE TEXT HERE]`}
            </pre>
            <button
              onClick={(e) => {
                const target = e.currentTarget;
                const fullPrompt = `You are an expert Data Engineer specializing in Retrieval-Augmented Generation (RAG) vector embeddings...\n\n[PASTE YOUR RAW MITS WEBSITE TEXT HERE]`;
                navigator.clipboard.writeText(fullPrompt);
                target.innerText = "Copied!";
                setTimeout(() => (target.innerText = "Copy Prompt"), 2000);
              }}
              className="absolute top-3 right-3 bg-indigo-500 hover:bg-indigo-400 text-white text-[10px] font-bold py-1.5 px-3 rounded-lg opacity-0 group-hover:opacity-100 transition-all duration-300 shadow-lg z-20"
            >
              Copy Prompt
            </button>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-8 pt-4">
        {/* Golden Knowledge Upload Card */}
        <div className="bg-white p-8 rounded-[2rem] border border-slate-100 shadow-[0_8px_30px_rgb(0,0,0,0.04)] hover:shadow-[0_20px_40px_rgb(0,0,0,0.06)] transition-all duration-500 flex flex-col relative overflow-hidden group">
          <div className="absolute top-0 left-0 w-full h-1.5 bg-gradient-to-r from-indigo-500 to-purple-500"></div>
          <div className="flex items-center justify-between mb-6">
            <div className="flex items-center gap-4">
              <div className="bg-gradient-to-br from-indigo-50 to-indigo-100/50 p-3 rounded-2xl text-indigo-600 shadow-inner">
                <Server className="w-6 h-6" />
              </div>
              <div>
                <h3 className="text-xl font-bold text-slate-900">Golden Knowledge</h3>
                <p className="text-xs text-slate-500 font-medium">Vector DB Injection</p>
              </div>
            </div>
            <div className="flex bg-slate-100/80 p-1.5 rounded-xl shadow-inner">
              <button onClick={() => setUploadMethod("file")} className={`px-4 py-1.5 text-xs font-bold rounded-lg transition-all ${uploadMethod === "file" ? "bg-white text-indigo-600 shadow-sm" : "text-slate-500 hover:text-slate-700"}`}>File</button>
              <button onClick={() => setUploadMethod("paste")} className={`px-4 py-1.5 text-xs font-bold rounded-lg transition-all ${uploadMethod === "paste" ? "bg-white text-indigo-600 shadow-sm" : "text-slate-500 hover:text-slate-700"}`}>Paste</button>
            </div>
          </div>
          <p className="text-sm text-slate-500 mb-8 leading-relaxed">Add curated Markdown content to bypass the crawler and ingest data directly into the pgvector database with a maximum trust score.</p>
          <div className="flex-1">
            {uploadMethod === "file" ? (
              <div className="border-2 border-dashed border-indigo-100/80 rounded-2xl p-10 text-center hover:bg-indigo-50/30 hover:border-indigo-300 transition-all duration-300 h-full flex flex-col justify-center items-center group/dropzone cursor-pointer">
                <input type="file" accept=".md,.txt,.markdown" onChange={(e) => setFile(e.target.files?.[0] || null)} className="hidden" id="file-upload" />
                <label htmlFor="file-upload" className="cursor-pointer flex flex-col items-center gap-4 w-full">
                  <div className="bg-indigo-50 p-4 rounded-full group-hover/dropzone:scale-110 group-hover/dropzone:bg-indigo-100 transition-transform duration-300">
                    <Upload className="w-8 h-8 text-indigo-500" />
                  </div>
                  <div className="flex flex-col items-center">
                    <span className="text-sm font-bold text-slate-700 group-hover/dropzone:text-indigo-700 transition-colors">{file ? file.name : "Select a Markdown file"}</span>
                    <span className="text-xs text-slate-400 mt-1">{file ? "Ready to upload" : "Drag and drop or click to browse"}</span>
                  </div>
                </label>
              </div>
            ) : (
              <div className="space-y-4 h-full flex flex-col animate-in fade-in duration-300">
                <input type="text" placeholder="Document Title (e.g., MITS History)" value={pastedTitle} onChange={(e) => setPastedTitle(e.target.value)} className="w-full bg-slate-50 border border-slate-200 rounded-xl py-3 px-4 text-sm font-medium outline-none focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 transition-all" />
                <textarea placeholder="Paste your perfectly formatted markdown here..." value={pastedText} onChange={(e) => setPastedText(e.target.value)} className="w-full flex-1 bg-slate-50 border border-slate-200 rounded-xl py-4 px-4 text-sm outline-none focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 transition-all min-h-[180px] resize-none font-mono text-xs custom-scrollbar" />
              </div>
            )}
          </div>
          <button onClick={handleUpload} disabled={(uploadMethod === "file" && !file) || (uploadMethod === "paste" && !pastedText.trim()) || uploadStatus === "uploading"} className="w-full mt-8 bg-slate-900 hover:bg-indigo-600 disabled:bg-slate-100 disabled:text-slate-400 text-white font-bold py-3.5 rounded-xl transition-all duration-300 shadow-lg disabled:shadow-none flex items-center justify-center gap-2 group/btn">
            {uploadStatus === "uploading" ? (<><Loader2 className="w-5 h-5 animate-spin" /> Indexing Vectors...</>) : uploadStatus === "success" ? (<><CheckCircle2 className="w-5 h-5 text-emerald-400" /> Successfully Ingested</>) : uploadStatus === "error" ? (<><AlertCircle className="w-5 h-5 text-red-400" /> Injection Failed</>) : (<><Upload className="w-4 h-4 group-hover/btn:-translate-y-0.5 transition-transform" />{uploadMethod === "file" ? "Process & Inject File" : "Process & Inject Text"}</>)}
          </button>
        </div>

        {/* Smart Crawler Card */}
        <div className="bg-white p-8 rounded-[2rem] border border-slate-100 shadow-[0_8px_30px_rgb(0,0,0,0.04)] hover:shadow-[0_20px_40px_rgb(0,0,0,0.06)] transition-all duration-500 flex flex-col relative overflow-hidden">
          <div className="absolute top-0 left-0 w-full h-1.5 bg-gradient-to-r from-emerald-400 to-teal-500"></div>
          <div className="flex items-center gap-4 mb-6">
            <div className="bg-gradient-to-br from-emerald-50 to-emerald-100/50 p-3 rounded-2xl text-emerald-600 shadow-inner"><Globe className="w-6 h-6" /></div>
            <div>
              <h3 className="text-xl font-bold text-slate-900">Smart Crawler Trigger</h3>
              <p className="text-xs text-slate-500 font-medium">Automated Scraping</p>
            </div>
          </div>
          <p className="text-sm text-slate-500 mb-6 leading-relaxed">Trigger the AI web scraper to crawl the official MITS website and watch real-time progress as pages are discovered, chunked, and indexed into PostgreSQL.</p>
          <div className="space-y-4 flex-1">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="sm:col-span-2">
                <label className="text-[10px] font-bold text-slate-400 uppercase tracking-widest ml-1 mb-1.5 block">Target Entry URL</label>
                <input type="text" value={crawlUrl} onChange={(e) => setCrawlUrl(e.target.value)} disabled={Boolean(liveCrawl?.is_running)} className="w-full bg-slate-50 border border-slate-200 rounded-xl py-3 px-4 outline-none focus:border-emerald-500 focus:ring-4 focus:ring-emerald-500/10 transition-all text-sm font-medium text-slate-700 disabled:opacity-60" />
              </div>
              <div>
                <label className="text-[10px] font-bold text-slate-400 uppercase tracking-widest ml-1 mb-1.5 block">Page Limit</label>
                <select value={crawlMaxPages} onChange={(e) => setCrawlMaxPages(Number(e.target.value))} disabled={Boolean(liveCrawl?.is_running)} className="w-full bg-slate-50 border border-slate-200 rounded-xl py-3 px-3 outline-none focus:border-emerald-500 focus:ring-4 focus:ring-emerald-500/10 transition-all text-sm font-semibold text-slate-700 disabled:opacity-60">
                  <option value={50}>50 pages (Quick)</option>
                  <option value={150}>150 pages</option>
                  <option value={300}>300 pages (Full)</option>
                  <option value={500}>500 pages</option>
                </select>
              </div>
            </div>

            {liveCrawl && liveCrawl.status !== "idle" ? (
              <div className="bg-slate-50 border border-slate-200/80 rounded-2xl p-4 space-y-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-bold uppercase tracking-wider ${
                      liveCrawl.status === "completed"
                        ? "bg-emerald-100 text-emerald-700"
                        : liveCrawl.status === "failed"
                        ? "bg-red-100 text-red-700"
                        : liveCrawl.status === "cancelled"
                        ? "bg-amber-100 text-amber-700"
                        : "bg-indigo-100 text-indigo-700"
                    }`}>
                      {liveCrawl.is_running ? <Loader2 className="w-3 h-3 animate-spin" /> : <Activity className="w-3 h-3" />}
                      {liveCrawl.status}
                    </span>
                    <span className="text-xs font-semibold text-slate-600">{liveCrawl.elapsed_seconds}s elapsed</span>
                  </div>
                  <span className="text-sm font-extrabold text-emerald-700">{liveCrawl.progress_percent}%</span>
                </div>

                {/* Progress Bar */}
                <div className="w-full h-2.5 bg-slate-200 rounded-full overflow-hidden">
                  <div
                    className={`h-full transition-all duration-500 rounded-full ${
                      liveCrawl.status === "failed"
                        ? "bg-red-500"
                        : liveCrawl.status === "cancelled"
                        ? "bg-amber-500"
                        : "bg-gradient-to-r from-emerald-500 to-teal-500"
                    }`}
                    style={{ width: `${liveCrawl.progress_percent}%` }}
                  />
                </div>

                {/* What it is doing right now */}
                <div className="text-xs">
                  <p className="font-semibold text-slate-800 truncate" title={liveCrawl.phase}>{liveCrawl.phase}</p>
                  {liveCrawl.current_url && (
                    <p className="text-[11px] font-mono text-slate-500 truncate mt-0.5" title={liveCrawl.current_url}>
                      URL: {liveCrawl.current_url}
                    </p>
                  )}
                </div>

                {/* Done vs Left Counters */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  <div className="bg-white border border-slate-200/70 rounded-xl px-3 py-2">
                    <div className="text-[10px] font-bold uppercase text-slate-400">Done (Pages)</div>
                    <div className="text-sm font-extrabold text-slate-900">{liveCrawl.scraped_count} <span className="text-[11px] font-medium text-slate-400">/ {liveCrawl.max_pages}</span></div>
                  </div>
                  <div className="bg-white border border-slate-200/70 rounded-xl px-3 py-2">
                    <div className="text-[10px] font-bold uppercase text-slate-400">Left in Queue</div>
                    <div className="text-sm font-extrabold text-indigo-700">{liveCrawl.remaining_estimate} <span className="text-[11px] font-medium text-slate-400">({liveCrawl.queue_remaining} q)</span></div>
                  </div>
                  <div className="bg-white border border-slate-200/70 rounded-xl px-3 py-2">
                    <div className="text-[10px] font-bold uppercase text-slate-400">Stored DB</div>
                    <div className="text-sm font-extrabold text-emerald-700">{liveCrawl.pages_ingested} docs <span className="text-[11px] font-medium text-slate-400">({liveCrawl.chunks_indexed} ch)</span></div>
                  </div>
                  <div className="bg-white border border-slate-200/70 rounded-xl px-3 py-2">
                    <div className="text-[10px] font-bold uppercase text-slate-400">PDFs / Errors</div>
                    <div className="text-sm font-extrabold text-slate-800">{liveCrawl.pdfs_discovered} <span className="text-[11px] font-medium text-slate-400">pdf</span> / <span className={liveCrawl.errors_count > 0 ? "text-amber-600" : "text-slate-600"}>{liveCrawl.errors_count}</span></div>
                  </div>
                </div>

                {/* Live Activity Log */}
                {liveCrawl.recent_events && liveCrawl.recent_events.length > 0 && (
                  <div className="bg-slate-900 text-slate-200 rounded-xl p-3 max-h-32 overflow-y-auto font-mono text-[11px] space-y-1 custom-scrollbar">
                    {[...liveCrawl.recent_events].reverse().slice(0, 12).map((ev, i) => (
                      <div key={i} className="flex items-start gap-2 leading-snug">
                        <span className="text-slate-500 shrink-0">{ev.ts}</span>
                        <span className={
                          ev.level === "success" ? "text-emerald-400" :
                          ev.level === "warn" ? "text-amber-300" :
                          ev.level === "error" ? "text-red-400" : "text-slate-200"
                        }>{ev.message}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <div className="bg-amber-50/80 border border-amber-200/50 rounded-2xl p-5 flex gap-4 items-start">
                <div className="bg-amber-100 p-2 rounded-full mt-0.5"><AlertCircle className="w-4 h-4 text-amber-600 flex-shrink-0" /></div>
                <p className="text-xs text-amber-800 leading-relaxed font-medium">Full site crawls may take a few minutes depending on page limit. Click below to start and monitor every page &amp; chunk live.</p>
              </div>
            )}
          </div>

          <div className="mt-6 flex items-center gap-3">
            <button onClick={handleCrawl} disabled={Boolean(liveCrawl?.is_running) || crawlStatus === "crawling"} className="flex-1 bg-slate-900 hover:bg-emerald-600 disabled:bg-slate-100 disabled:text-slate-400 text-white font-bold py-3.5 rounded-xl transition-all duration-300 shadow-lg disabled:shadow-none flex items-center justify-center gap-2 group/btn">
              {(liveCrawl?.is_running || crawlStatus === "crawling") ? (<><Loader2 className="w-5 h-5 animate-spin" /> Crawling Live ({liveCrawl?.progress_percent ?? 0}%)...</>) : crawlStatus === "error" ? (<><AlertCircle className="w-5 h-5 text-red-400" /> Trigger Failed</>) : (<><Globe className="w-4 h-4 group-hover/btn:animate-pulse" /> Initialize Web Crawl</>)}
            </button>
            {liveCrawl?.is_running && (
              <button onClick={handleStopCrawl} disabled={isStoppingCrawl || liveCrawl.cancel_requested} className="px-4 py-3.5 rounded-xl bg-red-50 hover:bg-red-100 text-red-700 border border-red-200 font-bold text-xs flex items-center gap-1.5 transition-all disabled:opacity-50">
                <Square className="w-3.5 h-3.5 fill-current" />
                {isStoppingCrawl || liveCrawl.cancel_requested ? "Stopping..." : "Stop"}
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Recent Web Crawl Runs */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 mt-8">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-bold text-slate-800 uppercase tracking-wider">
            Recent Web Crawl Runs (Nightly 12:00 AM &amp; Manual)
          </h3>
          <span className="text-xs text-slate-400">Auto-deduplicated by content hash</span>
        </div>
        {crawlLogs.length ? (
          <div className="space-y-2">
            {crawlLogs.map((log) => (
              <div key={log.id} className="flex items-center justify-between text-xs bg-slate-50 border border-slate-100 rounded-xl px-3.5 py-2">
                <span className={`font-semibold ${log.chunks_indexed > 0 ? "text-emerald-700" : "text-slate-600"}`}>
                  {log.summary}
                </span>
                <span className="text-slate-400">
                  {log.elapsed_seconds}s • {log.created_at ? new Date(log.created_at).toLocaleString() : ""}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs text-slate-400">No crawl runs logged yet. Runs automatically at 12:00 AM or when you click Initialize Web Crawl.</p>
        )}
      </div>

      {/* ── Document Viewer + Unified Search ───────────────────────────── */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden flex flex-col mt-8">
        {/* Header with single search box */}
        <div className="p-6 border-b border-slate-100 flex flex-wrap gap-4 items-center justify-between bg-slate-50/50">
          <div>
            <h3 className="text-sm font-bold text-slate-800 uppercase tracking-wider flex items-center gap-2">
              <Database className="w-4 h-4 text-indigo-500" />
              Ingested Documents & Vectors
            </h3>
            <p className="text-xs text-slate-500 mt-1">
              Search filenames & chunk content — then <strong>edit any chunk</strong> to re-embed it live
            </p>
          </div>
          <div className="flex items-center gap-3 flex-1 justify-end max-w-xl">
            <div className="relative flex-1 min-w-[260px]">
              <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400 pointer-events-none" />
              <input
                id="unified-knowledge-search"
                type="text"
                placeholder="Search filenames & chunk content (e.g. robotics, fee, syllabus)..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="w-full pl-10 pr-9 py-2 text-xs md:text-sm border border-slate-200 rounded-xl bg-white focus:outline-none focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 transition-all font-medium text-slate-800 placeholder:text-slate-400 shadow-xs"
              />
              {isSearching ? (
                <Loader2 className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-indigo-500 animate-spin" />
              ) : searchQuery ? (
                <button onClick={() => setSearchQuery("")} className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700 p-1 rounded-full hover:bg-slate-100 transition-colors" title="Clear search">
                  <X className="w-3.5 h-3.5" />
                </button>
              ) : null}
            </div>
            <button onClick={fetchDocuments} className="text-xs px-3.5 py-2 border border-slate-200 rounded-xl text-slate-600 hover:bg-slate-50 whitespace-nowrap font-medium shadow-xs transition-colors">
              Refresh
            </button>
          </div>
        </div>

        {/* Search results summary */}
        {searchQuery.trim().length >= 2 && searchResults !== null && (
          <div className="px-6 py-3 bg-gradient-to-r from-indigo-50/90 via-purple-50/50 to-slate-50 border-b border-indigo-100/70 flex flex-wrap items-center justify-between gap-3 text-xs text-indigo-950">
            <div className="flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-indigo-600 shrink-0" />
              <span>
                Found <strong className="text-indigo-700">{searchStats?.totalChunks ?? 0}</strong> matching chunk{searchStats?.totalChunks !== 1 ? "s" : ""} across{" "}
                <strong className="text-indigo-700">{searchStats?.totalDocs ?? 0}</strong> document{searchStats?.totalDocs !== 1 ? "s" : ""} for &ldquo;
                <span className="font-semibold text-indigo-800">{searchQuery}</span>&rdquo;
              </span>
              <span className="text-slate-400 italic text-[11px]">— hover any chunk to edit & re-embed</span>
            </div>
            <div className="flex items-center gap-3">
              {searchResults.length > 0 && (
                <button
                  onClick={() => {
                    const allExpanded = searchResults.every((d) => expandedDocIds[d.id]);
                    const next: Record<string, boolean> = {};
                    searchResults.forEach((d) => { next[d.id] = !allExpanded; });
                    setExpandedDocIds(next);
                  }}
                  className="text-xs font-semibold text-indigo-600 hover:text-indigo-800 underline"
                >
                  {searchResults.every((d) => expandedDocIds[d.id]) ? "Collapse All" : "Expand All"}
                </button>
              )}
              <button onClick={() => setSearchQuery("")} className="text-xs font-semibold text-slate-500 hover:text-slate-800 px-2 py-0.5 rounded bg-white/80 border border-slate-200">
                Clear Search
              </button>
            </div>
          </div>
        )}

        {/* Search Results or Standard Table */}
        {searchResults !== null ? (
          <div className="p-6 space-y-4 max-h-[700px] overflow-y-auto custom-scrollbar">
            {isSearching && searchResults.length === 0 ? (
              <div className="p-12 text-center">
                <Loader2 className="w-6 h-6 animate-spin mx-auto text-indigo-500 mb-2" />
                <p className="text-xs text-slate-500">Searching all documents and chunk contents...</p>
              </div>
            ) : searchResults.length > 0 ? (
              searchResults.map((doc) => {
                const isExpanded = !!expandedDocIds[doc.id];
                return (
                  <div key={doc.id} className="border border-slate-200 rounded-2xl overflow-hidden bg-white shadow-xs hover:border-indigo-200 transition-all">
                    {/* Document header row */}
                    <div
                      className="p-4 bg-slate-50/70 hover:bg-slate-100/70 transition-colors flex flex-wrap items-center justify-between gap-3 cursor-pointer"
                      onClick={() => toggleDocExpanded(doc.id)}
                    >
                      <div className="flex items-center gap-3 min-w-0 flex-1">
                        <button type="button" className="p-1 text-slate-400 hover:text-slate-600 rounded transition-colors" onClick={(e) => { e.stopPropagation(); toggleDocExpanded(doc.id); }}>
                          {doc.matched_chunks.length > 0 ? (
                            isExpanded ? <ChevronDown className="w-4 h-4 text-indigo-600" /> : <ChevronRight className="w-4 h-4 text-slate-500" />
                          ) : <FileText className="w-4 h-4 text-slate-400" />}
                        </button>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="text-sm font-bold text-slate-900">{highlightDocText(doc.filename, searchQuery)}</span>
                            <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-semibold bg-slate-100 text-slate-600 border border-slate-200 capitalize">{highlightDocText(doc.category, searchQuery)}</span>
                          </div>
                          <div className="flex items-center gap-3 text-xs text-slate-500 mt-1 flex-wrap">
                            <span>{doc.chunk_count} total chunks</span>
                            <span>•</span>
                            <span>{new Date(doc.created_at).toLocaleDateString()}</span>
                            {doc.matched_chunks.length > 0 ? (
                              <span className="inline-flex items-center gap-1 font-bold text-indigo-700 bg-indigo-50 border border-indigo-200/60 px-2 py-0.5 rounded-full text-[11px]">
                                <Sparkles className="w-3 h-3 text-indigo-500" />
                                {doc.matched_chunks.length} matching chunk{doc.matched_chunks.length !== 1 ? "s" : ""}
                              </span>
                            ) : (
                              <span className="text-slate-400 italic text-[11px]">Filename match only</span>
                            )}
                          </div>
                        </div>
                      </div>
                      <div className="flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
                        <button onClick={() => { setSelectedDoc(doc); fetchChunks(doc.id); }} className="text-xs px-3 py-1.5 bg-indigo-50 text-indigo-600 font-semibold rounded-lg hover:bg-indigo-100 transition-colors">View All Chunks</button>
                        <button onClick={() => handleDeleteDocument(doc.id)} className="p-1.5 text-red-400 hover:text-red-600 hover:bg-red-50 rounded-lg transition-colors" title="Delete Document"><Trash2 className="w-4 h-4" /></button>
                      </div>
                    </div>

                    {/* Matching Chunks (Editable) */}
                    {isExpanded && doc.matched_chunks.length > 0 && (
                      <div className="p-4 bg-slate-50/40 border-t border-slate-100 space-y-3">
                        <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400 flex items-center justify-between">
                          <span className="flex items-center gap-1.5">
                            Matching Chunk Content ({doc.matched_chunks.length})
                            <span className="text-[9px] normal-case font-normal text-indigo-600 bg-indigo-50 border border-indigo-100 px-2 py-0.5 rounded-full">
                              Hover chunk → Edit button appears
                            </span>
                          </span>
                        </div>
                        {doc.matched_chunks.map((chunk) => (
                          <ChunkCard
                            key={chunk.id}
                            chunk={chunk}
                            searchQuery={searchQuery}
                            token={token}
                            onSaved={handleChunkSaved}
                          />
                        ))}
                      </div>
                    )}
                  </div>
                );
              })
            ) : (
              <div className="p-12 text-center">
                <Search className="w-10 h-10 text-slate-300 mx-auto mb-3" />
                <h4 className="text-sm font-bold text-slate-700">No results found for &ldquo;{searchQuery}&rdquo;</h4>
                <p className="text-xs text-slate-400 mt-1 max-w-sm mx-auto">Try searching for &ldquo;fees&rdquo;, &ldquo;scholarship&rdquo;, &ldquo;admissions&rdquo;, or &ldquo;syllabus&rdquo;.</p>
                <button onClick={() => setSearchQuery("")} className="mt-4 text-xs font-semibold text-indigo-600 hover:text-indigo-800 underline">Clear search and view all documents</button>
              </div>
            )}
          </div>
        ) : (
          <div className="overflow-x-auto max-h-96">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-100 text-xs uppercase tracking-wider text-slate-500 sticky top-0 z-10">
                  <th className="p-4 font-semibold">Document Source</th>
                  <th className="p-4 font-semibold">Category</th>
                  <th className="p-4 font-semibold">Chunks</th>
                  <th className="p-4 font-semibold">Ingested Date</th>
                  <th className="p-4 font-semibold text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {loadingDocs ? (
                  <tr><td colSpan={5} className="p-8 text-center"><Loader2 className="w-5 h-5 animate-spin mx-auto text-slate-400" /></td></tr>
                ) : documents.length > 0 ? (
                  documents.map((doc) => (
                    <tr key={doc.id} className="hover:bg-slate-50/50 transition-colors">
                      <td className="p-4">
                        <div className="flex items-center gap-2">
                          <FileText className="w-4 h-4 text-slate-400" />
                          <span className="text-sm font-medium text-slate-900">{doc.filename}</span>
                        </div>
                      </td>
                      <td className="p-4"><span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-slate-100 text-slate-600 border border-slate-200 capitalize">{doc.category}</span></td>
                      <td className="p-4 text-sm text-slate-600">{doc.chunk_count}</td>
                      <td className="p-4 text-sm text-slate-500">{new Date(doc.created_at).toLocaleDateString()}</td>
                      <td className="p-4 text-right">
                        <div className="flex items-center justify-end gap-2">
                          <button onClick={() => { setSelectedDoc(doc); fetchChunks(doc.id); }} className="text-xs px-3 py-1.5 bg-indigo-50 text-indigo-600 font-semibold rounded-lg hover:bg-indigo-100 transition-colors">View Chunks</button>
                          <button onClick={() => handleDeleteDocument(doc.id)} className="p-1.5 text-red-400 hover:text-red-600 hover:bg-red-50 rounded-lg transition-colors" title="Delete Document"><Trash2 className="w-4 h-4" /></button>
                        </div>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr><td colSpan={5} className="p-8 text-center text-slate-400 text-sm">No documents ingested yet.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* ── Chunk Viewer Modal (all chunks, editable) ───────────────── */}
      {selectedDoc && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 sm:p-6">
          <div className="absolute inset-0 bg-slate-900/60 backdrop-blur-sm" onClick={() => setSelectedDoc(null)}></div>
          <div className="relative bg-white rounded-2xl shadow-2xl w-full max-w-4xl max-h-[90vh] flex flex-col overflow-hidden animate-in zoom-in-95 duration-200">
            {/* Modal Header */}
            <div className="p-5 border-b border-slate-100 bg-slate-50 flex items-center justify-between">
              <div>
                <h3 className="font-bold text-slate-900 text-lg flex items-center gap-2">
                  <Database className="w-5 h-5 text-indigo-500" />
                  Vector Chunks
                  <span className="text-xs font-normal text-indigo-600 bg-indigo-50 border border-indigo-100 px-2 py-0.5 rounded-full ml-1">hover to edit & re-embed</span>
                </h3>
                <p className="text-sm text-slate-500 mt-0.5">
                  {selectedDoc.filename} &bull; <span className="text-indigo-600 font-semibold">{chunks.length} chunks</span>
                </p>
              </div>
              <button onClick={() => setSelectedDoc(null)} className="p-2 text-slate-400 hover:text-slate-600 rounded-lg hover:bg-slate-200/50 transition-colors">
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* How-to hint strip */}
            <div className="px-5 py-2 bg-indigo-50/70 border-b border-indigo-100 flex items-center gap-2 text-xs text-indigo-800">
              <Zap className="w-3.5 h-3.5 text-indigo-500 shrink-0" />
              <span>
                <strong>Hover</strong> any chunk card → click <strong>Edit</strong> → modify text → <strong>Save & Re-embed</strong>.
                The pipeline automatically updates the vector in pgvector and clears the semantic cache — no code changes needed.
              </span>
            </div>

            {/* Chunks list */}
            <div className="flex-1 overflow-y-auto p-5 bg-slate-100/50 space-y-3 custom-scrollbar">
              {loadingChunks ? (
                <div className="flex justify-center p-12"><Loader2 className="w-8 h-8 animate-spin text-indigo-500" /></div>
              ) : chunks.length > 0 ? (
                chunks.map((chunk) => (
                  <ChunkCard
                    key={chunk.id}
                    chunk={chunk}
                    searchQuery={searchQuery}
                    token={token}
                    onSaved={handleChunkSaved}
                  />
                ))
              ) : (
                <div className="text-center p-12 text-slate-500 font-medium">No chunks found for this document.</div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
