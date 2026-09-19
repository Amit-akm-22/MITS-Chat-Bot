"use client";

import { useState, useEffect } from "react";
import { Upload, Globe, CheckCircle2, AlertCircle, Loader2, Sparkles, Server, FileText, Database, X, Trash2 } from "lucide-react";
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

export function KnowledgeManager({ token }: { token: string }) {
  const [file, setFile] = useState<File | null>(null);
  const [uploadMethod, setUploadMethod] = useState<"file" | "paste">("file");
  const [pastedText, setPastedText] = useState("");
  const [pastedTitle, setPastedTitle] = useState("");
  const [uploadStatus, setUploadStatus] = useState<"idle" | "uploading" | "success" | "error">("idle");
  const [crawlStatus, setCrawlStatus] = useState<"idle" | "crawling" | "success" | "error">("idle");
  const [crawlUrl, setCrawlUrl] = useState("https://web.mitsgwalior.in/");

  const [documents, setDocuments] = useState<DocumentData[]>([]);
  const [selectedDoc, setSelectedDoc] = useState<DocumentData | null>(null);
  const [chunks, setChunks] = useState<DocumentChunk[]>([]);
  const [loadingDocs, setLoadingDocs] = useState(true);
  const [loadingChunks, setLoadingChunks] = useState(false);

  const fetchDocuments = async () => {
    try {
      const res = await fetch(getApiUrl("/admin/documents"), {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        setDocuments(await res.json());
      }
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
        headers: { Authorization: `Bearer ${token}` }
      });
      if (res.ok) {
        fetchDocuments();
      } else {
        alert("Failed to delete document.");
      }
    } catch (err) {
      console.error(err);
      alert("An error occurred while deleting the document.");
    }
  };

  useEffect(() => {
    fetchDocuments();
  }, [token]);

  const fetchChunks = async (docId: string) => {
    setLoadingChunks(true);
    try {
      const res = await fetch(getApiUrl(`/admin/documents/${docId}/chunks`), {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        setChunks(await res.json());
      }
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
      const filename = pastedTitle.trim() ? `${pastedTitle.replace(/[^a-z0-9]/gi, '_').toLowerCase()}.md` : "pasted_knowledge.md";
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
        }, 3000);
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
    setCrawlStatus("crawling");
    try {
      const res = await fetch(getApiUrl(`/admin/crawl?url=${encodeURIComponent(crawlUrl)}`), {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        setCrawlStatus("success");
        setTimeout(() => setCrawlStatus("idle"), 3000);
      } else {
        throw new Error("Crawl failed");
      }
    } catch (err) {
      console.error(err);
      setCrawlStatus("error");
      setTimeout(() => setCrawlStatus("idle"), 3000);
    }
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
                const fullPrompt = `You are an expert Data Engineer specializing in Retrieval-Augmented Generation (RAG) vector embeddings. I am building a highly accurate AI Chatbot for Madhav Institute of Technology & Science (MITS Gwalior).\n\nI am going to provide you with raw, copy-pasted text from a website, document, or syllabus. Your job is to clean, structure, and convert this raw text into a pristine, highly-semantic "Golden Knowledge" Markdown file optimized for our Recursive Character Text Splitter and pgvector storage.\n\nFollow these strict rules:\n\n1. FRONTMATTER: You MUST start the file with a YAML frontmatter block containing metadata. Include: title, url (if known, else "unknown"), date (current year or "unknown"), and an array of 5-8 highly relevant tags.\n2. SEMANTIC STRUCTURE: Use clear, hierarchical Markdown headings (H2 ##, H3 ###). Our chunker uses headings and double-newlines as semantic boundaries. Group related concepts under descriptive headings so they are chunked together.\n3. ENTITY PROFILES (CRITICAL): If you are listing people, faculty, courses, or events, use a separate ### heading for each entity (e.g. ### Dr. John Doe) and place all their details (email, phone, bio) immediately underneath it. Do not use giant tables for profiles; use individual heading blocks so the chunker packs them perfectly.\n4. NO HALLUCINATIONS: Do NOT add information that is not present in the source text. \n5. REMOVE JUNK: Strip out navigation menus, footer links, cookie banners, "click here", and irrelevant UI text that got caught in the copy-paste.\n6. CONTEXTUALIZE: MITS is "Madhav Institute of Technology & Science, Gwalior". Ensure the context makes it clear it is talking about MITS Gwalior so the vector embedding captures the semantic meaning properly.\n\nHere is the raw text to convert:\n\n[PASTE YOUR RAW MITS WEBSITE TEXT HERE]`;
                navigator.clipboard.writeText(fullPrompt);
                target.innerText = "Copied!";
                setTimeout(() => target.innerText = "Copy Prompt", 2000);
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
            
            {/* Method Toggle */}
            <div className="flex bg-slate-100/80 p-1.5 rounded-xl shadow-inner">
              <button
                onClick={() => setUploadMethod("file")}
                className={`px-4 py-1.5 text-xs font-bold rounded-lg transition-all ${
                  uploadMethod === "file" ? "bg-white text-indigo-600 shadow-sm" : "text-slate-500 hover:text-slate-700"
                }`}
              >
                File
              </button>
              <button
                onClick={() => setUploadMethod("paste")}
                className={`px-4 py-1.5 text-xs font-bold rounded-lg transition-all ${
                  uploadMethod === "paste" ? "bg-white text-indigo-600 shadow-sm" : "text-slate-500 hover:text-slate-700"
                }`}
              >
                Paste
              </button>
            </div>
          </div>
          
          <p className="text-sm text-slate-500 mb-8 leading-relaxed">
            Add curated Markdown content to bypass the crawler and ingest data directly into the pgvector database with a maximum trust score.
          </p>

          <div className="flex-1">
            {uploadMethod === "file" ? (
              <div className="border-2 border-dashed border-indigo-100/80 rounded-2xl p-10 text-center hover:bg-indigo-50/30 hover:border-indigo-300 transition-all duration-300 h-full flex flex-col justify-center items-center group/dropzone cursor-pointer">
                <input
                  type="file"
                  accept=".md,.txt,.markdown"
                  onChange={(e) => setFile(e.target.files?.[0] || null)}
                  className="hidden"
                  id="file-upload"
                />
                <label
                  htmlFor="file-upload"
                  className="cursor-pointer flex flex-col items-center gap-4 w-full"
                >
                  <div className="bg-indigo-50 p-4 rounded-full group-hover/dropzone:scale-110 group-hover/dropzone:bg-indigo-100 transition-transform duration-300">
                    <Upload className="w-8 h-8 text-indigo-500" />
                  </div>
                  <div className="flex flex-col items-center">
                    <span className="text-sm font-bold text-slate-700 group-hover/dropzone:text-indigo-700 transition-colors">
                      {file ? file.name : "Select a Markdown file"}
                    </span>
                    <span className="text-xs text-slate-400 mt-1">{file ? "Ready to upload" : "Drag and drop or click to browse"}</span>
                  </div>
                </label>
              </div>
            ) : (
              <div className="space-y-4 h-full flex flex-col animate-in fade-in duration-300">
                <input
                  type="text"
                  placeholder="Document Title (e.g., MITS History)"
                  value={pastedTitle}
                  onChange={(e) => setPastedTitle(e.target.value)}
                  className="w-full bg-slate-50 border border-slate-200 rounded-xl py-3 px-4 text-sm font-medium outline-none focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 transition-all"
                />
                <textarea
                  placeholder="Paste your perfectly formatted markdown here..."
                  value={pastedText}
                  onChange={(e) => setPastedText(e.target.value)}
                  className="w-full flex-1 bg-slate-50 border border-slate-200 rounded-xl py-4 px-4 text-sm outline-none focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 transition-all min-h-[180px] resize-none font-mono text-xs custom-scrollbar"
                />
              </div>
            )}
          </div>

          <button
            onClick={handleUpload}
            disabled={(uploadMethod === "file" && !file) || (uploadMethod === "paste" && !pastedText.trim()) || uploadStatus === "uploading"}
            className="w-full mt-8 bg-slate-900 hover:bg-indigo-600 disabled:bg-slate-100 disabled:text-slate-400 text-white font-bold py-3.5 rounded-xl transition-all duration-300 shadow-lg disabled:shadow-none flex items-center justify-center gap-2 group/btn"
          >
            {uploadStatus === "uploading" ? (
              <><Loader2 className="w-5 h-5 animate-spin" /> Indexing Vectors...</>
            ) : uploadStatus === "success" ? (
              <><CheckCircle2 className="w-5 h-5 text-emerald-400" /> Successfully Ingested</>
            ) : uploadStatus === "error" ? (
              <><AlertCircle className="w-5 h-5 text-red-400" /> Injection Failed</>
            ) : (
              <>
                <Upload className="w-4 h-4 group-hover/btn:-translate-y-0.5 transition-transform" />
                {uploadMethod === "file" ? "Process & Inject File" : "Process & Inject Text"}
              </>
            )}
          </button>
        </div>

        {/* Smart Crawler Card */}
        <div className="bg-white p-8 rounded-[2rem] border border-slate-100 shadow-[0_8px_30px_rgb(0,0,0,0.04)] hover:shadow-[0_20px_40px_rgb(0,0,0,0.06)] transition-all duration-500 flex flex-col relative overflow-hidden">
          <div className="absolute top-0 left-0 w-full h-1.5 bg-gradient-to-r from-emerald-400 to-teal-500"></div>
          
          <div className="flex items-center gap-4 mb-6">
            <div className="bg-gradient-to-br from-emerald-50 to-emerald-100/50 p-3 rounded-2xl text-emerald-600 shadow-inner">
              <Globe className="w-6 h-6" />
            </div>
            <div>
              <h3 className="text-xl font-bold text-slate-900">Smart Crawler Trigger</h3>
              <p className="text-xs text-slate-500 font-medium">Automated Scraping</p>
            </div>
          </div>
          
          <p className="text-sm text-slate-500 mb-8 leading-relaxed">
            Trigger the AI web scraper to crawl the official MITS website. This runs as a background celery task and automatically vectorizes outdated content.
          </p>

          <div className="space-y-5 flex-1">
            <div>
              <label className="text-[10px] font-bold text-slate-400 uppercase tracking-widest ml-1 mb-1.5 block">Target Entry URL</label>
              <input
                type="text"
                value={crawlUrl}
                onChange={(e) => setCrawlUrl(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded-xl py-3.5 px-4 outline-none focus:border-emerald-500 focus:ring-4 focus:ring-emerald-500/10 transition-all text-sm font-medium text-slate-700"
              />
            </div>
            
            <div className="bg-amber-50/80 border border-amber-200/50 rounded-2xl p-5 flex gap-4 items-start">
              <div className="bg-amber-100 p-2 rounded-full mt-0.5">
                <AlertCircle className="w-4 h-4 text-amber-600 flex-shrink-0" />
              </div>
              <p className="text-xs text-amber-800 leading-relaxed font-medium">
                Full site crawls may take several minutes and consume significant GPU processing power for embedding. Only run this during off-peak hours to avoid impacting chat latency.
              </p>
            </div>
          </div>

          <button
            onClick={handleCrawl}
            disabled={crawlStatus === "crawling"}
            className="w-full mt-8 bg-slate-900 hover:bg-emerald-600 disabled:bg-slate-100 disabled:text-slate-400 text-white font-bold py-3.5 rounded-xl transition-all duration-300 shadow-lg disabled:shadow-none flex items-center justify-center gap-2 group/btn"
          >
            {crawlStatus === "crawling" ? (
              <><Loader2 className="w-5 h-5 animate-spin" /> Crawler Initialized...</>
            ) : crawlStatus === "success" ? (
              <><CheckCircle2 className="w-5 h-5 text-emerald-400" /> Background Task Started</>
            ) : crawlStatus === "error" ? (
              <><AlertCircle className="w-5 h-5 text-red-400" /> Trigger Failed</>
            ) : (
              <>
                <Globe className="w-4 h-4 group-hover/btn:animate-pulse" />
                Initialize Web Crawl
              </>
            )}
          </button>
        </div>
      </div>

      {/* Document Management Viewer */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden flex flex-col mt-8">
        <div className="p-6 border-b border-slate-100 flex justify-between items-center bg-slate-50/50">
          <div>
            <h3 className="text-sm font-bold text-slate-800 uppercase tracking-wider flex items-center gap-2">
              <Database className="w-4 h-4 text-indigo-500" />
              Ingested Documents & Vectors
            </h3>
            <p className="text-xs text-slate-500 mt-1">Click a document to view its vectorized chunks</p>
          </div>
          <button
            onClick={fetchDocuments}
            className="text-xs px-3 py-1.5 border border-slate-200 rounded-lg text-slate-600 hover:bg-slate-50"
          >
            Refresh List
          </button>
        </div>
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
                    <td className="p-4">
                      <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-slate-100 text-slate-600 border border-slate-200 capitalize">
                        {doc.category}
                      </span>
                    </td>
                    <td className="p-4 text-sm text-slate-600">{doc.chunk_count}</td>
                    <td className="p-4 text-sm text-slate-500">{new Date(doc.created_at).toLocaleDateString()}</td>
                    <td className="p-4 text-right">
                      <div className="flex items-center justify-end gap-2">
                        <button
                          onClick={() => {
                            setSelectedDoc(doc);
                            fetchChunks(doc.id);
                          }}
                          className="text-xs px-3 py-1.5 bg-indigo-50 text-indigo-600 font-semibold rounded-lg hover:bg-indigo-100 transition-colors"
                        >
                          View Chunks
                        </button>
                        <button
                          onClick={() => handleDeleteDocument(doc.id)}
                          className="p-1.5 text-red-400 hover:text-red-600 hover:bg-red-50 rounded-lg transition-colors"
                          title="Delete Document"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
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
      </div>

      {/* Chunk Viewer Modal */}
      {selectedDoc && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 sm:p-6">
          <div className="absolute inset-0 bg-slate-900/60 backdrop-blur-sm" onClick={() => setSelectedDoc(null)}></div>
          <div className="relative bg-white rounded-2xl shadow-2xl w-full max-w-4xl max-h-[90vh] flex flex-col overflow-hidden animate-in zoom-in-95 duration-200">
            <div className="p-5 border-b border-slate-100 bg-slate-50 flex items-center justify-between">
              <div>
                <h3 className="font-bold text-slate-900 text-lg flex items-center gap-2">
                  <Database className="w-5 h-5 text-indigo-500" />
                  Vector Chunks
                </h3>
                <p className="text-sm text-slate-500 mt-0.5">{selectedDoc.filename}</p>
              </div>
              <button onClick={() => setSelectedDoc(null)} className="p-2 text-slate-400 hover:text-slate-600 rounded-lg hover:bg-slate-200/50">
                <X className="w-5 h-5" />
              </button>
            </div>
            
            <div className="flex-1 overflow-y-auto p-6 bg-slate-100/50 space-y-4 custom-scrollbar">
              {loadingChunks ? (
                <div className="flex justify-center p-12"><Loader2 className="w-8 h-8 animate-spin text-indigo-500" /></div>
              ) : chunks.length > 0 ? (
                chunks.map((chunk) => (
                  <div key={chunk.id} className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm relative overflow-hidden group">
                    <div className="absolute top-0 right-0 bg-slate-100 px-2 py-1 rounded-bl-lg text-[10px] font-bold text-slate-500 border-l border-b border-slate-200 flex gap-2">
                      <span>Chunk #{chunk.chunk_index}</span>
                      <span>•</span>
                      <span>{chunk.token_count} tokens</span>
                    </div>
                    <p className="text-sm text-slate-700 whitespace-pre-wrap font-mono leading-relaxed mt-2">{chunk.content}</p>
                  </div>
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
