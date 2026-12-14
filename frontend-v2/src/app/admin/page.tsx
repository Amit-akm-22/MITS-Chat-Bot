"use client";

import { useState, useEffect } from "react";
import { LayoutDashboard, FileText, Database, ShieldAlert, LogOut, User, Bell, Activity, MessageSquare, Network, Award, TrendingUp, Menu } from "lucide-react";
import { AdminLogin } from "@/components/admin/AdminLogin";
import { AnalyticsPanel } from "@/components/admin/AnalyticsPanel";
import { ChatHistoryPanel } from "@/components/admin/ChatHistoryPanel";
import { FailedQueriesPanel } from "@/components/admin/FailedQueriesPanel";
import { KnowledgeManager } from "@/components/admin/KnowledgeManager";
import { KnowledgeGraphPanel } from "@/components/admin/KnowledgeGraphPanel";
import { FAQManager } from "@/components/admin/FAQManager";
import { SandboxPanel } from "@/components/admin/SandboxPanel";
import { RagasAnalyticsPanel } from "@/components/admin/RagasAnalyticsPanel";
import { RLAuditPanel } from "@/components/admin/RLAuditPanel";

export default function AdminDashboard() {
  const [token, setToken] = useState<string | null>(null);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [oauthError, setOauthError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"analytics" | "action_needed" | "chats" | "knowledge" | "graph" | "faqs" | "ragas" | "rl_audit" | "sandbox" | "langfuse">("analytics");
  const [notifOpen, setNotifOpen] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [alerts, setAlerts] = useState<Array<{ id: string; user_identifier: string; intent: string; rating: number; feedback_text?: string | null; cache_evicted: boolean }>>([]);

  useEffect(() => {
    if (!notifOpen) return;
    const timer = setTimeout(() => setNotifOpen(false), 5000);
    return () => clearTimeout(timer);
  }, [notifOpen]);

  useEffect(() => {
    // Check if token or error was passed in URL query (e.g. from Google OAuth callback)
    if (typeof window !== "undefined") {
      const urlParams = new URLSearchParams(window.location.search);
      const urlToken = urlParams.get("token");
      const urlErr = urlParams.get("error");

      if (urlToken) {
        localStorage.setItem("admin_token", urlToken);
        setToken(urlToken);
        setSessionExpired(false);
        setOauthError(null);
        window.history.replaceState({}, document.title, window.location.pathname);
      } else {
        const storedToken = localStorage.getItem("admin_token");
        if (storedToken) setToken(storedToken);
      }

      if (urlErr) {
        setOauthError(urlErr);
        window.history.replaceState({}, document.title, window.location.pathname);
      }
    }

    // Global interceptor for 401 Unauthorized (Session Expired)
    const originalFetch = window.fetch;
    window.fetch = async (...args) => {
      const response = await originalFetch(...args);
      if (response.status === 401 && args[0]?.toString().includes("/admin/")) {
        handleLogout(true);
      }
      return response;
    };

    return () => {
      window.fetch = originalFetch;
    };
  }, []);

  const handleLogout = (expired = false) => {
    localStorage.removeItem("admin_token");
    setToken(null);
    if (expired === true) {
      setSessionExpired(true);
    }
  };

  if (!token) {
    return (
      <div className="relative">
        {sessionExpired && (
          <div className="absolute top-4 left-1/2 -translate-x-1/2 z-50 bg-red-100 border border-red-400 text-red-700 px-6 py-3 rounded-lg flex items-center gap-3 shadow-xl animate-in slide-in-from-top-4 fade-in duration-300">
            <ShieldAlert className="w-5 h-5" />
            <span className="font-semibold text-sm">Your secure session has expired. Please log in again.</span>
          </div>
        )}
        <AdminLogin
          initialError={oauthError || undefined}
          onLogin={(t) => { setToken(t); setSessionExpired(false); setOauthError(null); }}
        />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#f8fafc] flex font-sans text-slate-900">
      {/* Sidebar */}
      <aside className={`${sidebarOpen ? "w-72" : "w-20"} bg-[#0f172a] text-slate-300 flex flex-col h-screen sticky top-0 shadow-2xl z-20 shrink-0 overflow-hidden transition-all duration-200`}>
        <div className="p-5 flex items-center justify-between gap-2 text-white border-b border-white/10 bg-white/5 backdrop-blur-md">
          {sidebarOpen && (
            <div className="flex items-center gap-3">
              <div className="bg-gradient-to-tr from-blue-600 to-indigo-500 p-2.5 rounded-xl shadow-lg shadow-blue-500/20">
                <ShieldAlert className="w-6 h-6 text-white" />
              </div>
              <div>
                <h1 className="font-bold text-lg tracking-tight">MITS Portal</h1>
                <p className="text-[10px] uppercase tracking-widest text-blue-300 font-semibold">Admin System</p>
              </div>
            </div>
          )}
          <button
            onClick={() => setSidebarOpen((v) => !v)}
            title={sidebarOpen ? "Collapse Sidebar" : "Expand Sidebar"}
            className={`p-2 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition-colors ${!sidebarOpen ? "mx-auto" : ""}`}
          >
            <Menu className="w-5 h-5" />
          </button>
        </div>

          <div className="px-4 py-6 text-xs font-bold uppercase tracking-wider text-slate-500">
            Main Menu
          </div>

          <nav className="flex-1 px-3 space-y-2 overflow-y-auto">
            <button
              onClick={() => setActiveTab("analytics")}
              className={`w-full flex items-center gap-3 px-4 py-3.5 rounded-xl transition-all duration-300 ${activeTab === "analytics"
                ? "bg-blue-600/10 text-blue-400 border border-blue-500/20 shadow-[0_0_15px_rgba(37,99,235,0.1)]"
                : "hover:bg-white/5 hover:text-white border border-transparent"
                }`}
            >
              <LayoutDashboard className={`w-5 h-5 ${activeTab === "analytics" ? "text-blue-400" : "text-slate-400"}`} />
              {sidebarOpen && <span className="font-semibold text-sm">Analytics & Logs</span>}
            </button>

            <button
              onClick={() => setActiveTab("action_needed")}
              className={`w-full flex items-center gap-3 px-4 py-3.5 rounded-xl transition-all duration-300 ${activeTab === "action_needed"
                ? "bg-red-600/10 text-red-500 border border-red-500/20 shadow-[0_0_15px_rgba(239,68,68,0.1)]"
                : "hover:bg-white/5 hover:text-white border border-transparent"
                }`}
            >
              <ShieldAlert className={`w-5 h-5 ${activeTab === "action_needed" ? "text-red-500" : "text-slate-400"}`} />
              {sidebarOpen && <span className="font-semibold text-sm">Action Needed</span>}
            </button>

            <button
              onClick={() => setActiveTab("chats")}
              className={`w-full flex items-center gap-3 px-4 py-3.5 rounded-xl transition-all duration-300 ${activeTab === "chats"
                ? "bg-purple-600/10 text-purple-400 border border-purple-500/20 shadow-[0_0_15px_rgba(147,51,234,0.1)]"
                : "hover:bg-white/5 hover:text-white border border-transparent"
                }`}
            >
              <MessageSquare className={`w-5 h-5 ${activeTab === "chats" ? "text-purple-400" : "text-slate-400"}`} />
              {sidebarOpen && <span className="font-semibold text-sm">Chat History</span>}
            </button>

            <button
              onClick={() => setActiveTab("knowledge")}
              className={`w-full flex items-center gap-3 px-4 py-3.5 rounded-xl transition-all duration-300 ${activeTab === "knowledge"
                ? "bg-indigo-600/10 text-indigo-400 border border-indigo-500/20 shadow-[0_0_15px_rgba(79,70,229,0.1)]"
                : "hover:bg-white/5 hover:text-white border border-transparent"
                }`}
            >
              <Database className={`w-5 h-5 ${activeTab === "knowledge" ? "text-indigo-400" : "text-slate-400"}`} />
              {sidebarOpen && <span className="font-semibold text-sm">Knowledge Base</span>}
            </button>

            <button
              onClick={() => setActiveTab("graph")}
              className={`w-full flex items-center gap-3 px-4 py-3.5 rounded-xl transition-all duration-300 ${activeTab === "graph"
                ? "bg-teal-600/10 text-teal-400 border border-teal-500/20 shadow-[0_0_15px_rgba(20,184,166,0.1)]"
                : "hover:bg-white/5 hover:text-white border border-transparent"
                }`}
            >
              <Network className={`w-5 h-5 ${activeTab === "graph" ? "text-teal-400" : "text-slate-400"}`} />
              {sidebarOpen && <span className="font-semibold text-sm">Knowledge Graph</span>}
            </button>

            <button
              onClick={() => setActiveTab("ragas")}
              className={`w-full flex items-center gap-3 px-4 py-3.5 rounded-xl transition-all duration-300 ${activeTab === "ragas"
                ? "bg-indigo-600/10 text-indigo-400 border border-indigo-500/20 shadow-[0_0_15px_rgba(99,102,241,0.1)]"
                : "hover:bg-white/5 hover:text-white border border-transparent"
                }`}
            >
              <Award className={`w-5 h-5 ${activeTab === "ragas" ? "text-indigo-400" : "text-slate-400"}`} />
              {sidebarOpen && <span className="font-semibold text-sm">RAGAS Analytics</span>}
            </button>

            <button
              onClick={() => setActiveTab("rl_audit")}
              className={`w-full flex items-center gap-3 px-4 py-3.5 rounded-xl transition-all duration-300 ${activeTab === "rl_audit"
                ? "bg-violet-600/10 text-violet-400 border border-violet-500/20 shadow-[0_0_15px_rgba(139,92,246,0.1)]"
                : "hover:bg-white/5 hover:text-white border border-transparent"
                }`}
            >
              <TrendingUp className={`w-5 h-5 ${activeTab === "rl_audit" ? "text-violet-400" : "text-slate-400"}`} />
              {sidebarOpen && <span className="font-semibold text-sm">RL Rewards &amp; Audit</span>}
            </button>

            <button
              onClick={() => setActiveTab("faqs")}
              className={`w-full flex items-center gap-3 px-4 py-3.5 rounded-xl transition-all duration-300 ${activeTab === "faqs"
                ? "bg-emerald-600/10 text-emerald-400 border border-emerald-500/20 shadow-[0_0_15px_rgba(16,185,129,0.1)]"
                : "hover:bg-white/5 hover:text-white border border-transparent"
                }`}
            >
              <FileText className={`w-5 h-5 ${activeTab === "faqs" ? "text-emerald-400" : "text-slate-400"}`} />
              {sidebarOpen && <span className="font-semibold text-sm">FAQ Manager</span>}
            </button>

            <button
              onClick={() => setActiveTab("langfuse")}
              className={`w-full flex items-center gap-3 px-4 py-3.5 rounded-xl transition-all duration-300 ${activeTab === "langfuse"
                ? "bg-amber-600/10 text-amber-400 border border-amber-500/20 shadow-[0_0_15px_rgba(245,158,11,0.1)]"
                : "hover:bg-white/5 hover:text-white border border-transparent"
                }`}
            >
              <Activity className={`w-5 h-5 ${activeTab === "langfuse" ? "text-amber-400" : "text-slate-400"}`} />
              {sidebarOpen && <span className="font-semibold text-sm">Langfuse</span>}
            </button>

            <button
              onClick={() => setActiveTab("sandbox")}
              className={`w-full flex items-center gap-3 px-4 py-3.5 rounded-xl transition-all duration-300 ${activeTab === "sandbox"
                ? "bg-cyan-600/10 text-cyan-400 border border-cyan-500/20 shadow-[0_0_15px_rgba(6,182,212,0.1)]"
                : "hover:bg-white/5 hover:text-white border border-transparent"
                }`}
            >
              <MessageSquare className={`w-5 h-5 ${activeTab === "sandbox" ? "text-cyan-400" : "text-slate-400"}`} />
              {sidebarOpen && <span className="font-semibold text-sm">Test AI Sandbox</span>}
            </button>
          </nav>

          <div className="p-4 mt-auto mb-4 mx-4 bg-white/5 rounded-2xl border border-white/10">
            <div className="flex items-center gap-3 mb-4">
              <div className="w-10 h-10 rounded-full bg-gradient-to-br from-slate-700 to-slate-800 flex items-center justify-center border border-slate-600">
                <User className="w-5 h-5 text-slate-300" />
              </div>
              <div className="overflow-hidden">
                <p className="text-sm font-semibold text-white truncate">Administrator</p>
                <p className="text-xs text-emerald-400 font-medium">● Online</p>
              </div>
            </div>
            <button
              onClick={() => handleLogout(false)}
              className="w-full flex items-center justify-center gap-2 px-4 py-2.5 bg-red-500/10 text-red-400 hover:bg-red-500 hover:text-white border border-red-500/20 rounded-xl transition-all duration-300 font-medium text-sm"
            >
              <LogOut className="w-4 h-4 shrink-0" />
              {sidebarOpen && <span>Secure Logout</span>}
            </button>
          </div>
        </aside>

      {/* Main Content Area */}
      <main className="flex-1 flex flex-col min-h-screen overflow-x-hidden">
        {/* Top Header */}
        <header className="h-20 bg-white/95 backdrop-blur-md border-b border-slate-200 flex items-center justify-between px-8 sticky top-0 z-40 shrink-0 shadow-sm">
          <div className="flex items-center gap-4">
            <div>
              <h2 className="text-xl font-bold text-slate-800 tracking-tight">
                {activeTab === "analytics" && "Analytics Overview"}
                {activeTab === "action_needed" && "Failed Queries (Self-Healing AI)"}
                {activeTab === "chats" && "Complete Chat History"}
                {activeTab === "knowledge" && "Knowledge Management"}
                {activeTab === "graph" && "Knowledge Graph Analytics"}
                {activeTab === "faqs" && "FAQ Database"}
                {activeTab === "ragas" && "RAGAS AI Quality Gates & Benchmarks"}
                {activeTab === "rl_audit" && "RL Rewards & Penalty Audit"}
                {activeTab === "sandbox" && "Test AI Sandbox"}
                {activeTab === "langfuse" && "Langfuse Analytics"}
              </h2>
              <p className="text-sm text-slate-500 font-medium mt-0.5">
                Manage and monitor the MITS AI ecosystem.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-4 relative">
            <button
              onClick={async () => {
                const next = !notifOpen;
                setNotifOpen(next);
                if (next && token) {
                  try {
                    const res = await fetch(`${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8100/api"}/admin/rl-audit?limit=10`, {
                      headers: { Authorization: `Bearer ${token}` },
                    });
                    if (res.ok) {
                      const d = await res.json();
                      setAlerts((d.events || []).filter((e: { reward: number }) => e.reward < 0).slice(0, 5));
                    }
                  } catch {
                    // ignore
                  }
                }
              }}
              className="w-10 h-10 bg-slate-100 hover:bg-slate-200 text-slate-600 rounded-full flex items-center justify-center transition-colors relative"
            >
              <Bell className="w-5 h-5" />
              <span className={`absolute top-2 right-2.5 w-2 h-2 rounded-full border-2 border-white ${alerts.length > 0 ? "bg-rose-500" : "bg-blue-500"}`}></span>
            </button>
            {notifOpen && (
              <div className="absolute right-0 top-12 w-80 bg-white border border-slate-200 rounded-xl shadow-2xl z-[100] overflow-hidden">
                <div className="px-4 py-2.5 border-b border-slate-100 flex items-center justify-between">
                  <span className="text-xs font-bold text-slate-800 uppercase">Recent RL Alerts</span>
                </div>
                <div className="max-h-64 overflow-y-auto divide-y divide-slate-100">
                  {alerts.length ? (
                    alerts.map((a) => (
                      <button
                        key={a.id}
                        onClick={() => { setActiveTab("rl_audit"); setNotifOpen(false); }}
                        className="w-full text-left px-4 py-2.5 hover:bg-slate-50 transition-colors"
                      >
                        <div className="text-xs font-semibold text-rose-600">
                          Penalty ({a.rating}/5) • {a.intent} {a.cache_evicted ? "• Cache Evicted" : ""}
                        </div>
                        <div className="text-xs text-slate-500 truncate">
                          {a.user_identifier}{a.feedback_text ? ` — "${a.feedback_text}"` : ""}
                        </div>
                      </button>
                    ))
                  ) : (
                    <div className="px-4 py-6 text-center text-xs text-slate-400">No recent negative RL alerts.</div>
                  )}
                </div>
              </div>
            )}
          </div>
        </header>

        {/* Scrollable Content */}
        <div className="flex-1 overflow-y-auto p-8 relative">
          <div className="absolute top-0 left-0 w-full h-64 bg-gradient-to-b from-blue-50 to-transparent pointer-events-none" />
          <div className="max-w-7xl mx-auto relative z-10">
            <div className="animate-in fade-in slide-in-from-bottom-4 duration-500">
              {activeTab === "analytics" && <AnalyticsPanel token={token} />}
              {activeTab === "action_needed" && <FailedQueriesPanel token={token} />}
              {activeTab === "chats" && <ChatHistoryPanel token={token} />}
              {activeTab === "knowledge" && <KnowledgeManager token={token} />}
              {activeTab === "graph" && <KnowledgeGraphPanel token={token} />}
              {activeTab === "faqs" && <FAQManager token={token} />}
              {activeTab === "ragas" && <RagasAnalyticsPanel token={token} />}
              {activeTab === "rl_audit" && <RLAuditPanel token={token} />}
              {activeTab === "sandbox" && <SandboxPanel />}
              {activeTab === "langfuse" && (
                <div className="bg-white rounded-2xl shadow-sm border border-slate-200 overflow-hidden flex flex-col h-[calc(100vh-12rem)]">
                  <div className="p-4 bg-slate-50 border-b border-slate-200 flex justify-between items-center shrink-0">
                    <div>
                      <h3 className="font-semibold text-slate-800">Langfuse Dashboard</h3>
                      <p className="text-sm text-slate-500 mt-1">
                        Credentials - Email: <span className="font-medium text-slate-700 bg-slate-200 px-1.5 py-0.5 rounded">atul@mitsgwalior.in</span> |
                        Name: <span className="font-medium text-slate-700 bg-slate-200 px-1.5 py-0.5 rounded">admin</span> |
                        Password: <span className="font-medium text-slate-700 bg-slate-200 px-1.5 py-0.5 rounded">admin123</span>
                      </p>
                    </div>
                    <a
                      href="http://117.250.172.88:3001/"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="px-4 py-2 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-700 transition-colors shadow-sm"
                    >
                      Open in New Tab
                    </a>
                  </div>
                  <div className="flex-1 w-full bg-slate-100 relative">
                    <iframe
                      src="http://117.250.172.88:3001/"
                      className="absolute inset-0 w-full h-full border-none"
                      title="Langfuse Dashboard"
                    />
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
