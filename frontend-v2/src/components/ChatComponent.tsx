"use client";

import { useState, useRef, useEffect, useLayoutEffect, useCallback } from "react";
import { createPortal } from "react-dom";
import {
  Send, User, Bot, Loader2, Command, MonitorIcon, Sparkles,
  Code, Mic, MicOff, Volume2, VolumeX, GraduationCap,
  ChevronRight, Zap, BookOpen, BriefcaseBusiness, MessageSquare,
  Clock, Plus, ExternalLink, LogOut, Building2, ChevronDown, CheckCircle2,
  ShieldCheck, AlertCircle, Link2, Unlink, FileText, X, Menu
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { FeedbackPanel } from "./FeedbackPanel";
import { getApiUrl } from "@/lib/api-config";
import {
  ConversationSummaryDto,
  ChatMessageDto,
  clearLocalAuthAndConversationState,
  createConversation,
  deleteConversation as apiDeleteConversation,
  fetchConversationDetail,
  fetchConversations,
  getAuthHeaders,
  getStoredActiveConversationId,
  persistGuestTokenFromResponse,
  renameConversation as apiRenameConversation,
  setStoredActiveConversationId,
} from "@/lib/chat-api";
import { cn } from "@/lib/utils";
import { motion, AnimatePresence } from "framer-motion";
import * as React from "react";
import { MitsPortalsModal } from "./MitsPortalsModal";
import { StudentAuthModal, StudentUser } from "./StudentAuthModal";
import { ChatHistoryDrawer, SavedConversation } from "./ChatHistoryDrawer";

// ─── Auto-resize Textarea Hook ──────────────────────────────────────────────

interface UseAutoResizeTextareaProps {
  minHeight: number;
  maxHeight?: number;
}

function useAutoResizeTextarea({ minHeight, maxHeight }: UseAutoResizeTextareaProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const adjustHeight = useCallback(
    (reset?: boolean) => {
      const textarea = textareaRef.current;
      if (!textarea) return;
      if (reset) { textarea.style.height = `${minHeight}px`; return; }
      textarea.style.height = `${minHeight}px`;
      const newHeight = Math.max(minHeight, Math.min(textarea.scrollHeight, maxHeight ?? Number.POSITIVE_INFINITY));
      textarea.style.height = `${newHeight}px`;
    },
    [minHeight, maxHeight]
  );

  useEffect(() => {
    if (textareaRef.current) textareaRef.current.style.height = `${minHeight}px`;
  }, [minHeight]);

  useEffect(() => {
    const handleResize = () => adjustHeight();
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, [adjustHeight]);

  return { textareaRef, adjustHeight };
}

// ─── Typing Indicator ───────────────────────────────────────────────────────

// ─── Thinking / Loading Indicator ──────────────────────────────────────────

function ThinkingIndicator() {
  const [stage, setStage] = useState(0);

  useEffect(() => {
    const t1 = setTimeout(() => setStage(1), 1200);
    const t2 = setTimeout(() => setStage(2), 2600);
    return () => {
      clearTimeout(t1);
      clearTimeout(t2);
    };
  }, []);

  const stages = [
    "Thinking...",
    "Retrieving verified information...",
    "Formulating response...",
  ];

  return (
    <div className="flex flex-col gap-2.5 py-1 min-w-[200px] max-w-sm">
      {/* Top Status Header with Glowing Sparkles */}
      <div className="flex items-center gap-2">
        <div className="relative flex items-center justify-center w-4 h-4">
          <motion.div
            className="absolute inset-0 rounded-full bg-violet-500/30 blur-sm"
            animate={{ scale: [1, 1.4, 1], opacity: [0.4, 0.8, 0.4] }}
            transition={{ duration: 1.8, repeat: Infinity, ease: "easeInOut" }}
          />
          <motion.div
            animate={{ rotate: 360 }}
            transition={{ duration: 4, repeat: Infinity, ease: "linear" }}
          >
            <Sparkles className="w-3.5 h-3.5 text-violet-400" />
          </motion.div>
        </div>

        <motion.span
          key={stage}
          initial={{ opacity: 0, y: 3 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.3 }}
          className="text-xs font-medium bg-gradient-to-r from-violet-300 via-indigo-200 to-violet-400 bg-clip-text text-transparent"
        >
          {stages[stage]}
        </motion.span>
      </div>

      {/* Shimmering Skeleton Waves */}
      <div className="flex flex-col gap-1.5 w-full pt-0.5">
        <div className="h-2 w-full rounded-full bg-white/[0.06] overflow-hidden relative">
          <motion.div
            className="absolute inset-0 bg-gradient-to-r from-transparent via-white/20 to-transparent"
            animate={{ x: ["-100%", "100%"] }}
            transition={{ duration: 1.4, repeat: Infinity, ease: "easeInOut" }}
          />
        </div>
        <div className="h-2 w-4/5 rounded-full bg-white/[0.04] overflow-hidden relative">
          <motion.div
            className="absolute inset-0 bg-gradient-to-r from-transparent via-white/15 to-transparent"
            animate={{ x: ["-100%", "100%"] }}
            transition={{ duration: 1.4, repeat: Infinity, ease: "easeInOut", delay: 0.2 }}
          />
        </div>
        <div className="h-2 w-3/5 rounded-full bg-white/[0.03] overflow-hidden relative">
          <motion.div
            className="absolute inset-0 bg-gradient-to-r from-transparent via-white/10 to-transparent"
            animate={{ x: ["-100%", "100%"] }}
            transition={{ duration: 1.4, repeat: Infinity, ease: "easeInOut", delay: 0.4 }}
          />
        </div>
      </div>
    </div>
  );
}

// ─── Types ──────────────────────────────────────────────────────────────────

interface Message {
  id: string;
  chatId?: string;
  role: "user" | "bot";
  content: string;
  isStreaming?: boolean;
  question?: string;
  suggested_followups?: string[];
}

const generateUUID = () => {
  if (typeof crypto !== "undefined" && crypto.randomUUID) return crypto.randomUUID();
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
};

interface CommandSuggestion {
  icon: React.ReactNode;
  label: string;
  description: string;
  prefix: string;
}

// ─── Quick Topic Pills ───────────────────────────────────────────────────────

const QUICK_TOPICS = [
  { icon: <GraduationCap className="w-3.5 h-3.5" />, label: "Admissions", value: "What are the admission requirements for B.Tech at MITS?" },
  { icon: <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />, label: "No-Dues Status", value: "What is my No-Dues application status?" },
  { icon: <FileText className="w-3.5 h-3.5 text-amber-400" />, label: "NOC & Bonafide", value: "Has my NOC or Bonafide application been approved?" },
  { icon: <BriefcaseBusiness className="w-3.5 h-3.5" />, label: "Placements", value: "What are the placement statistics at MITS Gwalior?" },
];

// ─── Main Component ──────────────────────────────────────────────────────────

export function ChatComponent() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [sessionId, setSessionId] = useState<string>("");
  const activeSessionIdRef = useRef<string>("");
  const [isBackendSynced, setIsBackendSynced] = useState<boolean>(false);
  const [isHistoryLoading, setIsHistoryLoading] = useState<boolean>(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const messagesWrapRef = useRef<HTMLDivElement>(null);
  const anchorUserMsgRef = useRef<HTMLDivElement | null>(null);
  const lastMsgRowRef = useRef<HTMLDivElement | null>(null);
  const [activeTurnAnchorId, setActiveTurnAnchorId] = useState<string | null>(null);
  const [turnSpacerHeight, setTurnSpacerHeight] = useState<number>(0);
  const pendingAnchorScrollRef = useRef<string | null>(null);
  const pendingScrollBottomRef = useRef<boolean>(false);
  const abortControllerRef = useRef<AbortController | null>(null);

  // Student auth & panels state
  const [studentUser, setStudentUser] = useState<StudentUser | null>(null);
  const [isAuthModalOpen, setIsAuthModalOpen] = useState(false);
  const [isPortalsOpen, setIsPortalsOpen] = useState(false);
  const [isHistoryOpen, setIsHistoryOpen] = useState(false);
  const [isStudentMenuOpen, setIsStudentMenuOpen] = useState(false);
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
  const [savedConversations, setSavedConversations] = useState<SavedConversation[]>([]);
  const [mounted, setMounted] = useState(false);
  const studentMenuRef = useRef<HTMLDivElement>(null);

  // NbN integration state
  const [nbnStatus, setNbnStatus] = useState<{
    isLinked: boolean;
    studentName?: string;
    studentId?: string;
    scopes?: string;
  } | null>(null);
  const [nbnLoading, setNbnLoading] = useState(false);
  const [nbnNotification, setNbnNotification] = useState<{
    type: "success" | "error" | "info";
    message: string;
  } | null>(null);
  const handleSendRef = useRef<((overrideValue?: string | React.MouseEvent, overrideSessionId?: string) => Promise<void>) | null>(null);

  const [value, setValue] = useState("");
  const [isTyping, setIsTyping] = useState(false);
  const [activeSuggestion, setActiveSuggestion] = useState<number>(-1);
  const [showCommandPalette, setShowCommandPalette] = useState(false);
  const [inputFocused, setInputFocused] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [speechSynthesisActive, setSpeechSynthesisActive] = useState(false);
  const recognitionRef = useRef<any>(null);
  const synthRef = useRef<SpeechSynthesis | null>(null);
  const commandPaletteRef = useRef<HTMLDivElement>(null);

  const { textareaRef, adjustHeight } = useAutoResizeTextarea({ minHeight: 36, maxHeight: 112 });

  const mapDetailMessages = useCallback((detailMsgs: ChatMessageDto[]): Message[] => {
    const out: Message[] = [];
    let lastUserQuestion: string | undefined;
    for (const m of detailMsgs || []) {
      if (m.role === "user") {
        lastUserQuestion = m.content;
        out.push({
          id: m.id,
          role: "user",
          content: m.content,
        });
      } else if (m.role === "assistant") {
        out.push({
          id: m.id,
          chatId: m.metadata?.chat_history_id,
          role: "bot",
          content: m.content,
          question: lastUserQuestion,
        });
      }
    }
    return out;
  }, []);

  const mapSummaryList = useCallback(
    (convs: ConversationSummaryDto[], userEmail?: string): SavedConversation[] =>
      (convs || []).map((c) => ({
        id: c.id,
        title: c.title || "New Conversation",
        createdAt: new Date(c.created_at).getTime() || Date.now(),
        updatedAt: new Date(c.last_message_at || c.updated_at || c.created_at).getTime() || Date.now(),
        messageCount: c.message_count || 0,
        messages: [],
        studentEmail: userEmail,
        synced: true,
      })),
    []
  );

  const refreshConversationsFromServer = useCallback(
    async (userEmailOverride?: string) => {
      try {
        const listRes = await fetchConversations();
        const emailVal = userEmailOverride ?? studentUser?.email;
        setSavedConversations(mapSummaryList(listRes.conversations || [], emailVal));
        setIsBackendSynced(true);
        setHistoryError(null);
      } catch {
        setIsBackendSynced(false);
      }
    },
    [mapSummaryList, studentUser]
  );

  // Sync activeSessionIdRef cleanly with React state
  useEffect(() => {
    activeSessionIdRef.current = sessionId;
  }, [sessionId]);

  // Restore user + active backend conversation across refresh / reopen
  useEffect(() => {
    setMounted(true);
    let cancelled = false;

    async function bootstrapConversationState() {
      let restoredEmail: string | undefined;
      try {
        const savedUser = localStorage.getItem("mits_student_user");
        if (savedUser) {
          const parsed = JSON.parse(savedUser);
          setStudentUser(parsed);
          restoredEmail = parsed?.email;
        }
      } catch (e) {
        console.error("Failed to restore student session:", e);
      }

      setIsHistoryLoading(true);
      setHistoryError(null);
      try {
        const listRes = await fetchConversations();
        if (cancelled) return;
        setSavedConversations(mapSummaryList(listRes.conversations || [], restoredEmail));
        setIsBackendSynced(true);

        const targetId = getStoredActiveConversationId();
        const hasCredential =
          typeof window !== "undefined" &&
          Boolean(
            localStorage.getItem("mits_student_token") ||
              localStorage.getItem("mits_guest_token")
          );
        const listedMatch = (listRes.conversations || []).some((c) => c.id === targetId);
        if (targetId && (listedMatch || hasCredential)) {
          try {
            const detail = await fetchConversationDetail(targetId);
            if (cancelled) return;
            setSessionId(detail.conversation.id);
            activeSessionIdRef.current = detail.conversation.id;
            setStoredActiveConversationId(detail.conversation.id);
            pendingScrollBottomRef.current = true;
            setActiveTurnAnchorId(null);
            setTurnSpacerHeight(0);
            setMessages(mapDetailMessages(detail.messages));
          } catch (err: unknown) {
            if (cancelled) return;
            const errStatus = (err as { status?: number })?.status;
            if (errStatus === 404 || errStatus === 403 || errStatus === 401) {
              setStoredActiveConversationId(null);
              const fresh = generateUUID();
              setSessionId(fresh);
              activeSessionIdRef.current = fresh;
              setMessages([]);
            }
          }
        } else {
          if (targetId) setStoredActiveConversationId(null);
          const fresh = generateUUID();
          setSessionId(fresh);
          activeSessionIdRef.current = fresh;
        }
      } catch {
        if (cancelled) return;
        setIsBackendSynced(false);
        setHistoryError("Backend history unreachable — showing local session.");
        const fallbackId = getStoredActiveConversationId() || generateUUID();
        setSessionId(fallbackId);
        activeSessionIdRef.current = fallbackId;
      } finally {
        if (!cancelled) setIsHistoryLoading(false);
      }
    }

    bootstrapConversationState();
    return () => {
      cancelled = true;
    };
  }, [mapDetailMessages, mapSummaryList]);

  // Keep Render backend warm every 10 minutes while a chat tab is actively open
  useEffect(() => {
    const KEEP_ALIVE_MS = 10 * 60 * 1000;
    const pingBackend = () => {
      if (typeof document !== "undefined" && document.visibilityState === "visible") {
        fetch(getApiUrl("/health/ping"), { method: "GET", cache: "no-store" }).catch(() => {});
      }
    };
    const intervalId = window.setInterval(pingBackend, KEEP_ALIVE_MS);
    return () => window.clearInterval(intervalId);
  }, []);

  // Close student menu on click outside
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (studentMenuRef.current && !studentMenuRef.current.contains(e.target as Node)) {
        setIsStudentMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  // ── NbN Portal Integration Handlers ─────────────────────────────────────────

  const fetchNbnStatus = useCallback(async () => {
    try {
      const token = typeof window !== "undefined" ? localStorage.getItem("mits_student_token") : null;
      const userStr = typeof window !== "undefined" ? localStorage.getItem("mits_student_user") : null;
      const user = userStr ? JSON.parse(userStr) : null;
      const email = user?.email;

      if (!token && !email) {
        setNbnStatus({ isLinked: false });
        return;
      }

      const headers: Record<string, string> = {};
      if (token) headers["Authorization"] = `Bearer ${token}`;
      const query = email ? `?student_email=${encodeURIComponent(email)}` : "";

      const res = await fetch(getApiUrl(`/auth/nbn/status${query}`), { headers });
      if (res.ok) {
        const data = await res.json();
        setNbnStatus({
          isLinked: !!data.is_linked,
          studentName: data.nbn_student_name,
          studentId: data.nbn_student_id,
          scopes: data.scopes,
        });
      } else {
        setNbnStatus({ isLinked: false });
      }
    } catch (e) {
      console.error("Failed to fetch NbN status:", e);
      setNbnStatus({ isLinked: false });
    }
  }, []);

  const handleConnectNbn = useCallback(async (pendingQuery?: string) => {
    const token = typeof window !== "undefined" ? localStorage.getItem("mits_student_token") : null;
    const userStr = typeof window !== "undefined" ? localStorage.getItem("mits_student_user") : null;
    let email: string | undefined;
    try {
      email = userStr ? JSON.parse(userStr)?.email : undefined;
    } catch {
      email = undefined;
    }

    if (!token) {
      setIsAuthModalOpen(true);
      return;
    }

    const params = new URLSearchParams();
    params.append("redirect", "false");
    if (sessionId) params.append("session_id", sessionId);
    if (email) params.append("student_email", email);
    if (pendingQuery) params.append("pending_query", pendingQuery);

    setNbnLoading(true);
    try {
      const res = await fetch(getApiUrl(`/auth/nbn/authorize?${params.toString()}`), {
        headers: { Authorization: `Bearer ${token}` },
      });

      if (res.status === 401) {
        setIsAuthModalOpen(true);
        return;
      }

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Failed to initiate MITS NbN account linking.");
      }

      const data = await res.json();
      if (!data?.authorization_url) {
        throw new Error("Authorization URL missing from server response.");
      }

      window.location.href = data.authorization_url;
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to connect MITS NbN Portal.";
      setNbnNotification({
        type: "error",
        message: msg,
      });
      setTimeout(() => setNbnNotification(null), 6000);
    } finally {
      setNbnLoading(false);
    }
  }, [sessionId]);

  const handleDisconnectNbn = useCallback(async () => {
    if (!confirm("Are you sure you want to disconnect your MITS NbN account from this chatbot?")) {
      return;
    }

    setNbnLoading(true);
    try {
      const token = typeof window !== "undefined" ? localStorage.getItem("mits_student_token") : null;
      const userStr = typeof window !== "undefined" ? localStorage.getItem("mits_student_user") : null;
      const user = userStr ? JSON.parse(userStr) : null;
      const email = user?.email;

      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["Authorization"] = `Bearer ${token}`;

      const res = await fetch(getApiUrl("/auth/nbn/disconnect"), {
        method: "POST",
        headers,
        body: JSON.stringify({ student_email: email }),
      });

      if (res.ok) {
        setNbnStatus({ isLinked: false });
        setNbnNotification({
          type: "info",
          message: "MITS NbN Portal disconnected successfully.",
        });
        setTimeout(() => setNbnNotification(null), 5000);
      } else {
        const err = await res.json().catch(() => ({}));
        alert(err.detail || "Failed to disconnect NbN account");
      }
    } catch (e) {
      console.error("Disconnect error:", e);
      alert("An error occurred while disconnecting NbN.");
    } finally {
      setNbnLoading(false);
    }
  }, []);

  // Update NbN status when student user logs in or changes
  useEffect(() => {
    if (studentUser) {
      fetchNbnStatus();
    } else {
      setNbnStatus(null);
    }
  }, [studentUser, fetchNbnStatus]);

  // Handle OAuth redirect return params (?nbn_linked=true, ?session_id=..., ?conversation_id=..., ?resume_query=..., ?nbn_error=...)
  useEffect(() => {
    if (typeof window !== "undefined") {
      const searchParams = new URLSearchParams(window.location.search);
      const nbnLinked = searchParams.get("nbn_linked");
      const nbnError = searchParams.get("nbn_error");
      const resumeQuery = searchParams.get("resume_query");
      const returnedConvId =
        searchParams.get("conversation_id") || searchParams.get("session_id");

      if (nbnLinked === "true") {
        setNbnNotification({
          type: "success",
          message: "🎉 MITS NbN Portal successfully connected! You can now ask about your No-Dues, NOC, and Bonafide status in real time.",
        });
        fetchNbnStatus();

        if (returnedConvId) {
          setSessionId(returnedConvId);
          activeSessionIdRef.current = returnedConvId;
          setStoredActiveConversationId(returnedConvId);
          fetchConversationDetail(returnedConvId)
            .then((detail) => {
              pendingScrollBottomRef.current = true;
              setActiveTurnAnchorId(null);
              setTurnSpacerHeight(0);
              setMessages(mapDetailMessages(detail.messages));
              setIsBackendSynced(true);
            })
            .catch(() => {});
        } else {
          const cleanUrl = window.location.pathname;
          window.history.replaceState({}, document.title, cleanUrl);
        }

        if (resumeQuery) {
          setTimeout(() => {
            handleSendRef.current?.(resumeQuery, returnedConvId || activeSessionIdRef.current);
          }, 700);
        }
      } else if (nbnError) {
        setNbnNotification({
          type: "error",
          message: `Failed to link MITS NbN account: ${decodeURIComponent(nbnError)}`,
        });
        const activeId = getStoredActiveConversationId();
        setStoredActiveConversationId(activeId);
        setTimeout(() => setNbnNotification(null), 8000);
      }
    }
  }, [fetchNbnStatus, mapDetailMessages]);

  // Speech setup
  useEffect(() => {
    if (typeof window !== "undefined") {
      const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
      if (SR) {
        recognitionRef.current = new SR();
        recognitionRef.current.continuous = true;
        recognitionRef.current.interimResults = false;
        recognitionRef.current.onresult = (event: any) => {
          let transcript = "";
          for (let i = event.resultIndex; i < event.results.length; i++) {
            if (event.results[i].isFinal) transcript += event.results[i][0].transcript;
          }
          if (transcript) setValue((prev) => prev + (prev && !prev.endsWith(" ") ? " " : "") + transcript);
        };
        recognitionRef.current.onerror = () => setIsListening(false);
        recognitionRef.current.onend = () => setIsListening(false);
      }
      synthRef.current = window.speechSynthesis;
    }
    return () => {
      recognitionRef.current?.stop();
      synthRef.current?.cancel();
    };
  }, []);

  const toggleVoiceInput = () => {
    if (!recognitionRef.current) return;
    if (isListening) recognitionRef.current.stop();
    else { recognitionRef.current.start(); setIsListening(true); }
  };

  const speakText = (text: string) => {
    if (!synthRef.current || !speechSynthesisActive) return;
    synthRef.current.cancel();
    const clean = text.replace(/[*_#`]/g, "").trim();
    if (!clean) return;
    const utt = new SpeechSynthesisUtterance(clean);
    const voices = synthRef.current.getVoices();
    const v = voices.find((v) => v.lang === "en-IN" || v.lang.includes("IN") || v.name.includes("India"));
    if (v) utt.voice = v;
    utt.onstart = () => setIsSpeaking(true);
    utt.onend = () => setIsSpeaking(false);
    synthRef.current.speak(utt);
  };

  const toggleSpeech = () => {
    if (speechSynthesisActive && synthRef.current) { synthRef.current.cancel(); setIsSpeaking(false); }
    setSpeechSynthesisActive((p) => !p);
  };

  const commandSuggestions: CommandSuggestion[] = [
    { icon: <MonitorIcon className="w-4 h-4" />, label: "Admissions", description: "Ask about admissions", prefix: "/admissions" },
    { icon: <Sparkles className="w-4 h-4" />, label: "Placements", description: "Ask about placements", prefix: "/placements" },
  ];

  // Compute layout offsetTop relative to the scrollable .zen-messages-wrap container
  // (immune to CSS transform animations on Framer Motion rows)
  const getRelativeOffsetTop = useCallback((el: HTMLElement, container: HTMLElement): number => {
    let top = 0;
    let curr: HTMLElement | null = el;
    while (curr && curr !== container) {
      top += curr.offsetTop;
      curr = curr.offsetParent as HTMLElement | null;
    }
    if (curr === container) return top;
    const elRect = el.getBoundingClientRect();
    const contRect = container.getBoundingClientRect();
    return container.scrollTop + (elRect.top - contRect.top);
  }, []);

  const syncTurnSpacerAndScroll = useCallback(() => {
    const container = messagesWrapRef.current;
    if (!container) return;

    if (messages.length === 0) {
      setTurnSpacerHeight(0);
      pendingAnchorScrollRef.current = null;
      pendingScrollBottomRef.current = false;
      return;
    }

    if (pendingScrollBottomRef.current && !activeTurnAnchorId) {
      pendingScrollBottomRef.current = false;
      setTurnSpacerHeight(0);
      requestAnimationFrame(() => {
        if (messagesWrapRef.current) {
          messagesWrapRef.current.scrollTop = messagesWrapRef.current.scrollHeight;
        }
      });
      return;
    }

    const anchorEl = anchorUserMsgRef.current;
    const lastEl = lastMsgRowRef.current;
    if (!activeTurnAnchorId || !anchorEl || !lastEl) {
      setTurnSpacerHeight((prev) => (prev === 0 ? prev : 0));
      return;
    }

    const containerH = container.clientHeight;
    const anchorTop = getRelativeOffsetTop(anchorEl, container);
    const lastBottom = getRelativeOffsetTop(lastEl, container) + lastEl.offsetHeight;
    const activeTurnH = Math.max(0, lastBottom - anchorTop);
    const topGap = 16;
    const nextSpacer = Math.max(0, Math.ceil(containerH - activeTurnH - topGap));

    setTurnSpacerHeight((prev) => (Math.abs(prev - nextSpacer) > 2 ? nextSpacer : prev));

    // Only align the newly sent question to the top once the spacer height is committed in DOM
    if (
      pendingAnchorScrollRef.current === activeTurnAnchorId &&
      Math.abs(turnSpacerHeight - nextSpacer) <= 2
    ) {
      pendingAnchorScrollRef.current = null;
      container.scrollTo({
        top: Math.max(0, anchorTop - topGap),
        behavior: "smooth",
      });
    }
  }, [activeTurnAnchorId, getRelativeOffsetTop, messages.length, turnSpacerHeight]);

  useLayoutEffect(() => {
    syncTurnSpacerAndScroll();
  }, [messages, isTyping, activeTurnAnchorId, turnSpacerHeight, syncTurnSpacerAndScroll]);

  // Keep spacer accurate if viewport/container resizes (e.g. textarea auto-resize or mobile keyboard)
  useEffect(() => {
    const container = messagesWrapRef.current;
    const lastEl = lastMsgRowRef.current;
    if (!container || typeof ResizeObserver === "undefined") return;

    const ro = new ResizeObserver(() => {
      syncTurnSpacerAndScroll();
    });
    ro.observe(container);
    if (lastEl) ro.observe(lastEl);
    return () => ro.disconnect();
  }, [syncTurnSpacerAndScroll, messages.length, activeTurnAnchorId]);

  // Abort ongoing response when component unmounts
  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (value.startsWith("/") && !value.includes(" ")) {
      setShowCommandPalette(true);
      const idx = commandSuggestions.findIndex((c) => c.prefix.startsWith(value));
      setActiveSuggestion(idx >= 0 ? idx : -1);
    } else {
      setShowCommandPalette(false);
    }
  }, [value]);

  useEffect(() => {
    const fn = (e: MouseEvent) => {
      const btn = document.querySelector("[data-command-button]");
      if (commandPaletteRef.current && !commandPaletteRef.current.contains(e.target as Node) && !btn?.contains(e.target as Node)) {
        setShowCommandPalette(false);
      }
    };
    document.addEventListener("mousedown", fn);
    return () => document.removeEventListener("mousedown", fn);
  }, []);

  const selectCommand = (index: number) => {
    setValue(commandSuggestions[index].prefix + " ");
    setShowCommandPalette(false);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (showCommandPalette) {
      if (e.key === "ArrowDown") { e.preventDefault(); setActiveSuggestion((p) => (p < commandSuggestions.length - 1 ? p + 1 : 0)); }
      else if (e.key === "ArrowUp") { e.preventDefault(); setActiveSuggestion((p) => (p > 0 ? p - 1 : commandSuggestions.length - 1)); }
      else if (e.key === "Tab" || e.key === "Enter") { e.preventDefault(); if (activeSuggestion >= 0) selectCommand(activeSuggestion); }
      else if (e.key === "Escape") { e.preventDefault(); setShowCommandPalette(false); }
    } else if (e.key === "Escape" && isTyping) {
      e.preventDefault();
      handleStop();
    } else if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (value.trim()) handleSend();
    }
  };

  // ── Conversation Handlers ──
  const handleStartNewChat = async () => {
    pendingAnchorScrollRef.current = null;
    pendingScrollBottomRef.current = false;
    setActiveTurnAnchorId(null);
    setTurnSpacerHeight(0);
    setMessages([]);
    setValue("");
    setIsHistoryOpen(false);
    setHistoryError(null);
    try {
      const created = await createConversation("New Conversation");
      const newId = created.conversation.id;
      setSessionId(newId);
      activeSessionIdRef.current = newId;
      setStoredActiveConversationId(newId);
      await refreshConversationsFromServer();
    } catch {
      const fallbackId = generateUUID();
      setSessionId(fallbackId);
      activeSessionIdRef.current = fallbackId;
      setStoredActiveConversationId(null);
      setIsBackendSynced(false);
    }
  };

  const handleSelectConversation = async (conv: SavedConversation) => {
    setIsHistoryOpen(false);
    setIsHistoryLoading(true);
    setHistoryError(null);
    setSessionId(conv.id);
    activeSessionIdRef.current = conv.id;
    setStoredActiveConversationId(conv.id);
    try {
      const detail = await fetchConversationDetail(conv.id);
      pendingScrollBottomRef.current = true;
      setActiveTurnAnchorId(null);
      setTurnSpacerHeight(0);
      setMessages(mapDetailMessages(detail.messages));
      setIsBackendSynced(true);
    } catch {
      setHistoryError("Unable to load messages for selected conversation.");
      if (conv.messages && conv.messages.length > 0) {
        pendingScrollBottomRef.current = true;
        setActiveTurnAnchorId(null);
        setTurnSpacerHeight(0);
        setMessages(conv.messages as Message[]);
      } else {
        setMessages([]);
      }
      setIsBackendSynced(false);
    } finally {
      setIsHistoryLoading(false);
    }
  };

  const handleRenameConversation = async (id: string, newTitle: string) => {
    try {
      const updated = await apiRenameConversation(id, newTitle);
      setSavedConversations((prev) =>
        prev.map((c) => (c.id === id ? { ...c, title: updated.title } : c))
      );
      setIsBackendSynced(true);
    } catch {
      setHistoryError("Failed to rename conversation on server.");
    }
  };

  const handleDeleteConversation = async (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      await apiDeleteConversation(id);
      const next = savedConversations.filter((c) => c.id !== id);
      setSavedConversations(next);
      setIsBackendSynced(true);
      if (sessionId === id) {
        await handleStartNewChat();
      }
    } catch {
      setHistoryError("Failed to delete conversation on server.");
    }
  };

  const handleClearAllHistory = async () => {
    if (confirm("Are you sure you want to delete all saved conversations?")) {
      setIsHistoryLoading(true);
      try {
        for (const c of savedConversations) {
          await apiDeleteConversation(c.id).catch(() => {});
        }
        setSavedConversations([]);
        await handleStartNewChat();
      } finally {
        setIsHistoryLoading(false);
      }
    }
  };

  const handleStudentLogout = () => {
    clearLocalAuthAndConversationState();
    setStudentUser(null);
    setNbnStatus(null);
    setSavedConversations([]);
    pendingAnchorScrollRef.current = null;
    pendingScrollBottomRef.current = false;
    setActiveTurnAnchorId(null);
    setTurnSpacerHeight(0);
    setMessages([]);
    const freshId = generateUUID();
    setSessionId(freshId);
    activeSessionIdRef.current = freshId;
    setIsBackendSynced(false);
    setIsStudentMenuOpen(false);
  };

  const handleStop = () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setIsTyping(false);
    setMessages((prev) =>
      prev.map((m) => {
        if (m.isStreaming) {
          return {
            ...m,
            content: m.content.trim() ? m.content : "*(Response stopped)*",
            isStreaming: false,
          };
        }
        return m;
      })
    );
  };

  const handleSend = async (
    overrideValue?: string | React.MouseEvent,
    overrideSessionId?: string
  ) => {
    const text = typeof overrideValue === "string" ? overrideValue : value;
    if (!text.trim() || isTyping) return;

    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    const controller = new AbortController();
    abortControllerRef.current = controller;

    let resolvedSessionId = overrideSessionId || activeSessionIdRef.current || sessionId;
    if (!resolvedSessionId) {
      resolvedSessionId = generateUUID();
      setSessionId(resolvedSessionId);
      activeSessionIdRef.current = resolvedSessionId;
    }

    const userMsg: Message = { id: generateUUID(), role: "user", content: text };
    pendingAnchorScrollRef.current = userMsg.id;
    setActiveTurnAnchorId(userMsg.id);
    setMessages((p) => [...p, userMsg]);

    setValue("");
    adjustHeight(true);
    setIsTyping(true);

    const botId = generateUUID();
    setMessages((p) => [...p, { id: botId, role: "bot", content: "", isStreaming: true, question: text }]);

    try {
      const headers = getAuthHeaders({ "Content-Type": "application/json" });

      const res = await fetch(getApiUrl("/chat/stream"), {
        method: "POST",
        headers,
        credentials: "include",
        signal: controller.signal,
        body: JSON.stringify({
          question: text,
          session_id: resolvedSessionId,
          conversation_id: resolvedSessionId,
          student_email: studentUser?.email || undefined,
        }),
      });

      persistGuestTokenFromResponse(res);
      const headerConvId = res.headers.get("X-Conversation-Id");
      if (headerConvId && headerConvId !== resolvedSessionId) {
        resolvedSessionId = headerConvId;
        setSessionId(headerConvId);
        activeSessionIdRef.current = headerConvId;
      }

      if (!res.ok) {
        const errPayload = await res.json().catch(() => ({}));
        throw new Error(errPayload.detail || `Request failed (${res.status})`);
      }

      setStoredActiveConversationId(headerConvId || resolvedSessionId);

      if (!res.body) throw new Error("No body");
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let full = "";

      let renderScheduled = false;
      let lastRenderTime = 0;

      const scheduleUpdate = (force = false) => {
        const now = performance.now();
        // Throttle UI re-renders to ~35ms so the browser event loop runs smoothly at 60fps
        if (force || now - lastRenderTime >= 35) {
          lastRenderTime = now;
          renderScheduled = false;
          const currentText = clean(full);
          setMessages((p) => p.map((m) => (m.id === botId ? { ...m, content: currentText } : m)));
        } else if (!renderScheduled) {
          renderScheduled = true;
          requestAnimationFrame(() => {
            renderScheduled = false;
            scheduleUpdate(true);
          });
        }
      };

      let serverChatId: string | undefined;
      while (true) {
        if (controller.signal.aborted) {
          reader.cancel().catch(() => { });
          break;
        }
        const { done, value: chunk } = await reader.read();
        if (done) break;
        const decoded = decoder.decode(chunk, { stream: true });
        for (const line of decoded.split("\n")) {
          if (!line.startsWith("data: ")) continue;
          const data = line.slice(6);
          if (data.trim() === "[DONE]") {
            if (speechSynthesisActive) speakText(clean(full));
            continue;
          }
          if (data.trim().startsWith("{") && data.includes('"type"')) {
            try {
              const meta = JSON.parse(data);
              if (meta?.type === "meta") {
                if (meta?.chat_id) serverChatId = meta.chat_id;
                if (meta?.guest_token) persistGuestTokenFromResponse(null, meta.guest_token);
                const returnedCid = meta?.conversation_id || meta?.session_id;
                if (returnedCid) {
                  setSessionId(returnedCid);
                  activeSessionIdRef.current = returnedCid;
                  setStoredActiveConversationId(returnedCid);
                }
                continue;
              }
              if (meta?.type === "error") {
                full = meta.message || "Sorry, an error occurred while generating your response.";
                continue;
              }
            } catch {
              // ignore non-meta JSON
            }
          }
          const token = data.replace(/\\n/g, "\n");
          full += token;
        }
        scheduleUpdate();
      }

      if (!controller.signal.aborted) {
        // Flush final update
        scheduleUpdate(true);

        let finalContent = full;
        let followups: string[] = [];
        try {
          const parsed = JSON.parse(full);
          if (parsed.answer) finalContent = parsed.answer;
          if (Array.isArray(parsed.suggested_followups)) followups = parsed.suggested_followups;
        } catch {
          finalContent = clean(full);
        }

        setMessages((p) =>
          p.map((m) =>
            m.id === botId
                ? { ...m, chatId: serverChatId, content: finalContent || full, isStreaming: false, suggested_followups: followups.length ? followups : undefined }
                : m
          )
        );
        refreshConversationsFromServer();
      }
    } catch (err: unknown) {
      const errObj = err as { name?: string; message?: string };
      if (errObj?.name === "AbortError" || controller.signal.aborted) {
        // Stopped intentionally by user
        return;
      }
      console.error(err);
      const errDetail =
        errObj?.message && errObj.message !== "Failed to fetch"
          ? errObj.message
          : "Unable to reach the AI backend server. Please verify backend URL and CORS configuration.";
      setMessages((p) =>
        p.map((m) =>
          m.id === botId ? { ...m, content: `Sorry, I encountered an error: ${errDetail}`, isStreaming: false } : m
        )
      );
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
      }
      setIsTyping(false);
    }
  };

  useEffect(() => {
    handleSendRef.current = handleSend;
  });

  function clean(raw: string): string {
    if (!raw) return "";
    let s = raw;

    // 1. Remove think tags and markdown code fences
    s = s.replace(/<think>[\s\S]*?<\/think>/gi, "");
    s = s.replace(/^```(?:json)?\s*/gm, "").replace(/```\s*$/gm, "").trim();

    // 2. Extract answer if JSON or partial JSON
    if (s.includes('"answer"') || s.trim().startsWith("{")) {
      try {
        const parsed = JSON.parse(s);
        if (parsed.answer) s = String(parsed.answer);
      } catch {
        const m = s.match(/"answer"\s*:\s*"([\s\S]*?)(?<!\\)"[\s,}]/);
        if (m) {
          s = m[1];
        } else {
          const pm = s.match(/"answer"\s*:\s*"([\s\S]*)/);
          if (pm) s = pm[1];
          else if (s.trim().startsWith("{") && !s.includes('"answer"')) return "";
        }
      }
    }

    // 3. Unescape all escaped newlines (\n, \\n, \r\n, etc.) and escaped quotes
    s = s.replace(/\\r\\n/g, "\n")
      .replace(/\\n/g, "\n")
      .replace(/\\\\n/g, "\n")
      .replace(/\\\s*n/g, "\n")
      .replace(/\\"/g, '"')
      .replace(/\\'/g, "'");

    // 4. Convert any raw <br> or <br/> tags into clean spaces/newlines so literal tags don't show in tables
    s = s.replace(/<br\s*\/?>/gi, " ");

    // 5. Clean up excessive line breaks without breaking markdown table structures
    s = s.replace(/\n{3,}/g, "\n\n");

    return s.trim();
  }

  const hasMessages = messages.length > 0;

  return (
    <div className="zen-root">
      {/* ── Aurora Background ── */}
      <div className="zen-aurora" aria-hidden>
        <div className="aurora-blob aurora-blob-1" />
        <div className="aurora-blob aurora-blob-2" />
        <div className="aurora-blob aurora-blob-3" />
        <div className="aurora-noise" />
      </div>

      {/* ── Header ── */}
      <header className="zen-header">
        <div className="zen-header-inner">
          {/* Logo Group */}
          <div
            className="zen-logo-group"
            onClick={handleStartNewChat}
            title="Start new chat with MITS AI Copilot"
          >
            <div className="zen-logo-icon">
              <Sparkles className="w-4 h-4 text-violet-300" />
            </div>
            <div>
              <span className="zen-logo-title">MITS</span>
              <span className="zen-logo-sub">Chat Bot</span>
            </div>
          </div>

          {/* Header Action Controls (Desktop) */}
          <div className="zen-header-actions hidden sm:flex">
            {/* Status indicator */}
            <div className="zen-header-badge">
              <span className="zen-badge-dot" />
              <span>Online</span>
            </div>

            {/* New Chat Button */}
            <button
              type="button"
              onClick={handleStartNewChat}
              className="zen-header-btn"
              title="Start a new conversation"
            >
              <Plus className="w-3.5 h-3.5 text-violet-400" />
              <span>New Chat</span>
            </button>

            {/* MITS Portals Button */}
            <button
              type="button"
              onClick={() => setIsPortalsOpen(true)}
              className="zen-header-btn"
              title="Official MITS Platforms (IMS, Moodle, Exam, Placements)"
            >
              <Building2 className="w-3.5 h-3.5 text-violet-400" />
              <span>MITS Portals</span>
              <ExternalLink className="w-3 h-3 opacity-60 ml-0.5" />
            </button>

            {/* History Button */}
            <button
              type="button"
              onClick={() => setIsHistoryOpen(true)}
              className={cn("zen-header-btn", isHistoryOpen && "zen-header-btn--active")}
              title="Saved conversation history"
            >
              <Clock className="w-3.5 h-3.5 text-violet-400" />
              <span>History</span>
              {savedConversations.length > 0 && (
                <span className="ml-0.5 px-1.5 py-0.2 rounded-full bg-violet-500/30 text-violet-200 text-[10px] font-bold">
                  {savedConversations.length}
                </span>
              )}
            </button>

            {/* Student Auth Profile or Sign-In Trigger */}
            {studentUser ? (
              <div className="relative" ref={studentMenuRef}>
                <button
                  type="button"
                  onClick={() => setIsStudentMenuOpen((p) => !p)}
                  className="zen-student-pill"
                  title={`Signed in as ${studentUser.name}`}
                >
                  {studentUser.picture ? (
                    <img
                      src={studentUser.picture}
                      alt={studentUser.name}
                      className="w-5 h-5 rounded-full object-cover border border-violet-400/50"
                    />
                  ) : (
                    <div className="w-5 h-5 rounded-full bg-violet-500/30 text-[10px] font-bold flex items-center justify-center text-violet-200">
                      {studentUser.name?.charAt(0).toUpperCase() || "S"}
                    </div>
                  )}
                  <span className="max-w-[110px] truncate text-xs font-semibold">
                    {studentUser.name?.split(" ")[0]}
                  </span>
                  <ChevronDown className="w-3 h-3 text-white/50" />
                </button>

                {/* Dropdown Menu */}
                <AnimatePresence>
                  {isStudentMenuOpen && (
                    <motion.div
                      className="absolute right-0 mt-2 w-64 rounded-xl bg-[#0e0f1a] border border-white/10 shadow-2xl p-2 z-50 text-xs text-white"
                      initial={{ opacity: 0, y: 8, scale: 0.95 }}
                      animate={{ opacity: 1, y: 0, scale: 1 }}
                      exit={{ opacity: 0, y: 8, scale: 0.95 }}
                      transition={{ duration: 0.15 }}
                    >
                      <div className="p-2 border-b border-white/10 mb-1">
                        <div className="font-semibold text-white flex items-center gap-1.5 truncate">
                          <span className="truncate">{studentUser.name}</span>
                          {studentUser.is_mits_student ? (
                            <span className="text-[9px] px-1.5 py-0.2 rounded bg-violet-500/30 text-violet-200 border border-violet-400/30 shrink-0">
                              MITS Student
                            </span>
                          ) : (
                            <span className="text-[9px] px-1.5 py-0.2 rounded bg-white/10 text-white/70 border border-white/10 shrink-0">
                              Student
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-white/40 truncate">{studentUser.email}</div>
                      </div>

                      <button
                        type="button"
                        onClick={() => {
                          setIsHistoryOpen(true);
                          setIsStudentMenuOpen(false);
                        }}
                        className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg hover:bg-white/[0.06] text-white/80 hover:text-white transition-colors"
                      >
                        <Clock className="w-3.5 h-3.5 text-violet-400" />
                        <span>My Saved Chats ({savedConversations.length})</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => {
                          setIsPortalsOpen(true);
                          setIsStudentMenuOpen(false);
                        }}
                        className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg hover:bg-white/[0.06] text-white/80 hover:text-white transition-colors"
                      >
                        <Building2 className="w-3.5 h-3.5 text-violet-400" />
                        <span>MITS Official Platforms</span>
                        <ExternalLink className="w-3 h-3 ml-auto opacity-50" />
                      </button>

                      {/* ── MITS NbN Portal Status & Management ── */}
                      <div className="mt-1 mb-2 p-2.5 rounded-lg bg-white/[0.03] border border-white/10">
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-1.5 font-semibold text-white">
                            <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
                            <span>MITS NbN Portal</span>
                          </div>
                          {nbnStatus?.isLinked ? (
                            <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 font-semibold flex items-center gap-1">
                              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                              Linked
                            </span>
                          ) : (
                            <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/30 font-medium">
                              Not Linked
                            </span>
                          )}
                        </div>
                        <p className="text-[10px] text-white/50 mt-1">
                          {nbnStatus?.isLinked
                            ? "Connected via OAuth 2.0 PKCE. Live clearance data active."
                            : "Connect via OAuth 2.0 PKCE to query live No-Dues, NOC & Bonafide."}
                        </p>
                        <div className="mt-2">
                          {nbnStatus?.isLinked ? (
                            <button
                              type="button"
                              disabled={nbnLoading}
                              onClick={handleDisconnectNbn}
                              className="w-full flex items-center justify-center gap-1.5 px-2 py-1.5 rounded-md bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 border border-rose-500/30 text-[11px] font-medium transition-colors cursor-pointer"
                            >
                              {nbnLoading ? <Loader2 className="w-3 h-3 animate-spin" /> : <Unlink className="w-3 h-3" />}
                              <span>Disconnect NbN Portal</span>
                            </button>
                          ) : (
                            <button
                              type="button"
                              disabled={nbnLoading}
                              onClick={() => {
                                setIsStudentMenuOpen(false);
                                handleConnectNbn();
                              }}
                              className="w-full flex items-center justify-center gap-1.5 px-2 py-1.5 rounded-md bg-gradient-to-r from-violet-600 to-indigo-600 hover:from-violet-500 hover:to-indigo-500 text-white font-medium text-[11px] shadow-sm transition-colors cursor-pointer disabled:opacity-60"
                            >
                              {nbnLoading ? <Loader2 className="w-3 h-3 animate-spin" /> : <Link2 className="w-3 h-3" />}
                              <span>Connect NbN Portal</span>
                            </button>
                          )}
                        </div>
                      </div>

                      <div className="my-1 border-t border-white/10" />

                      <button
                        type="button"
                        onClick={handleStudentLogout}
                        className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg hover:bg-rose-500/10 text-rose-300 hover:text-rose-200 transition-colors"
                      >
                        <LogOut className="w-3.5 h-3.5 text-rose-400" />
                        <span>Sign Out</span>
                      </button>
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setIsAuthModalOpen(true)}
                className="zen-header-signin-btn"
                title="Student login to save chat history & access platforms"
              >
                <GraduationCap className="w-3.5 h-3.5" />
                <span>Student Sign In</span>
              </button>
            )}
          </div>

          {/* Mobile Header Controls (< 640px) */}
          <div className="flex sm:hidden items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={handleStartNewChat}
              className="zen-header-btn !px-2 !py-1.5"
              title="New Chat"
              aria-label="New Chat"
            >
              <Plus className="w-4 h-4 text-violet-400" />
            </button>
            <button
              type="button"
              onClick={() => setIsHistoryOpen(true)}
              className={cn("zen-header-btn !px-2 !py-1.5", isHistoryOpen && "zen-header-btn--active")}
              title="Chat History"
              aria-label="Chat History"
            >
              <Clock className="w-4 h-4 text-violet-400" />
              {savedConversations.length > 0 && (
                <span className="px-1 rounded-full bg-violet-500/30 text-violet-200 text-[9px] font-bold">
                  {savedConversations.length}
                </span>
              )}
            </button>
            <button
              type="button"
              onClick={() => setIsMobileMenuOpen(true)}
              className="zen-header-btn !px-2.5 !py-1.5"
              title="Menu"
              aria-label="Open menu"
            >
              {studentUser ? (
                studentUser.picture ? (
                  <img
                    src={studentUser.picture}
                    alt={studentUser.name}
                    className="w-4 h-4 rounded-full object-cover border border-violet-400/60"
                  />
                ) : (
                  <span className="w-4 h-4 rounded-full bg-violet-500/30 text-[9px] font-bold flex items-center justify-center text-violet-200">
                    {studentUser.name?.charAt(0).toUpperCase() || "S"}
                  </span>
                )
              ) : null}
              <Menu className="w-4 h-4 text-white/80" />
            </button>
          </div>
        </div>
      </header>

      {/* ── Main ── */}
      <main className="zen-main">

        {/* ── Notification Toast for NbN Linking ── */}
        <AnimatePresence>
          {nbnNotification && (
            <motion.div
              initial={{ opacity: 0, y: -10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -10 }}
              className={cn(
                "mx-4 mt-2 mb-2 px-4 py-2.5 rounded-xl border flex items-center justify-between text-xs font-medium shadow-xl z-20",
                nbnNotification.type === "success" && "bg-emerald-950/80 border-emerald-500/50 text-emerald-200",
                nbnNotification.type === "error" && "bg-rose-950/80 border-rose-500/50 text-rose-200",
                nbnNotification.type === "info" && "bg-violet-950/80 border-violet-500/50 text-violet-200"
              )}
            >
              <div className="flex items-center gap-2.5">
                {nbnNotification.type === "success" && <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />}
                {nbnNotification.type === "error" && <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />}
                {nbnNotification.type === "info" && <ShieldCheck className="w-4 h-4 text-violet-400 shrink-0" />}
                <span>{nbnNotification.message}</span>
              </div>
              <button
                type="button"
                onClick={() => setNbnNotification(null)}
                className="p-1 rounded-md hover:bg-white/10 transition-colors ml-2 cursor-pointer"
              >
                <X className="w-3.5 h-3.5 opacity-60 hover:opacity-100" />
              </button>
            </motion.div>
          )}
        </AnimatePresence>

        {/* ── Messages ── */}
        <div ref={messagesWrapRef} className="zen-messages-wrap">
          {!hasMessages ? (
              <motion.div
                key="landing"
                className="zen-landing"
                initial={{ opacity: 0, y: 16 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.35, ease: "easeOut" }}
              >
                {/* Hero */}
                <div className="zen-hero">
                  <motion.div
                    className="zen-hero-icon"
                    initial={{ scale: 0.7, opacity: 0 }}
                    animate={{ scale: 1, opacity: 1 }}
                    transition={{ delay: 0.1, duration: 0.5, type: "spring", stiffness: 200 }}
                  >
                    <Sparkles className="w-7 h-7 text-violet-300" />
                  </motion.div>
                  <motion.h1
                    className="zen-hero-title"
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: 0.2 }}
                  >
                    How can I help you today?
                  </motion.h1>
                  <motion.p
                    className="zen-hero-sub"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    transition={{ delay: 0.32 }}
                  >
                    Ask me anything about MITS Gwalior — admissions, courses, placements, and more.
                  </motion.p>
                </div>



                {/* Quick topic pills */}
                <motion.div
                  className="zen-topics"
                  initial={{ opacity: 0, y: 12 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: 0.44 }}
                >
                  {QUICK_TOPICS.map((t, i) => (
                    <motion.button
                      key={t.label}
                      className="zen-topic-pill"
                      onClick={() => handleSend(t.value)}
                      initial={{ opacity: 0, y: 8 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ delay: 0.46 + i * 0.06 }}
                      whileHover={{ scale: 1.03 }}
                      whileTap={{ scale: 0.97 }}
                    >
                      <span className="zen-topic-pill-icon">{t.icon}</span>
                      {t.label}
                      <ChevronRight className="w-3 h-3 ml-auto opacity-40" />
                    </motion.button>
                  ))}
                </motion.div>


              </motion.div>
            ) : (
              <div key="chat" className="zen-chat-list">
                {messages.map((msg, idx) => (
                  <motion.div
                    key={msg.id}
                    ref={(el) => {
                      if (msg.id === activeTurnAnchorId) {
                        anchorUserMsgRef.current = el;
                      }
                      if (idx === messages.length - 1) {
                        lastMsgRowRef.current = el;
                      }
                    }}
                    className={cn("zen-msg-row", msg.role === "user" ? "zen-msg-row--user" : "zen-msg-row--bot")}
                    initial={{ opacity: 0, y: 12 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.25 }}
                  >
                    {/* Avatar */}
                    <div className={cn("zen-avatar", msg.role === "user" ? "zen-avatar--user" : "zen-avatar--bot")}>
                      {msg.role === "user" ? (
                        studentUser?.picture ? (
                          <img
                            src={studentUser.picture}
                            alt="Student"
                            className="w-full h-full rounded-full object-cover"
                          />
                        ) : (
                          <User className="w-4 h-4" />
                        )
                      ) : (
                        <Sparkles className="w-4 h-4 text-violet-300" />
                      )}
                    </div>

                    {/* Bubble + extras */}
                    <div className={cn("zen-bubble-col", msg.role === "user" ? "items-end" : "items-start")}>
                      <div className={cn("zen-bubble", msg.role === "user" ? "zen-bubble--user" : "zen-bubble--bot")}>
                        {msg.isStreaming && !msg.content
                          ? <ThinkingIndicator />
                          : msg.role === "bot"
                            ? (
                              <ReactMarkdown
                                remarkPlugins={[remarkGfm]}
                                components={{
                                  p: ({ children }) => <p className="zen-md-p">{children}</p>,
                                  h1: ({ children }) => <h1 className="zen-md-h1">{children}</h1>,
                                  h2: ({ children }) => <h2 className="zen-md-h2">{children}</h2>,
                                  h3: ({ children }) => <h3 className="zen-md-h3">{children}</h3>,
                                  ul: ({ children }) => <ul className="zen-md-ul">{children}</ul>,
                                  ol: ({ children }) => <ol className="zen-md-ol">{children}</ol>,
                                  li: ({ children }) => <li className="zen-md-li">{children}</li>,
                                  strong: ({ children }) => <strong className="zen-md-strong">{children}</strong>,
                                  table: ({ children }) => (
                                    <div className="zen-table-wrap my-3"><table>{children}</table></div>
                                  ),
                                  a: ({ href, children }) => {
                                    const hrefStr = href || "";
                                    const textStr = String(children || "").toLowerCase();
                                    const isNbNConnect =
                                      hrefStr.includes("/auth/nbn/authorize") ||
                                      hrefStr.includes("nbn.mitsgwalior.in") ||
                                      textStr.includes("connect mits nbn");
                                    if (isNbNConnect) {
                                      return (
                                        <a
                                          href={href}
                                          onClick={(e) => {
                                            if (hrefStr.includes("/auth/nbn/authorize")) {
                                              e.preventDefault();
                                              handleConnectNbn();
                                            }
                                          }}
                                          className="inline-flex items-center gap-2 px-3.5 py-2 my-2 rounded-xl bg-gradient-to-r from-violet-600 to-indigo-600 hover:from-violet-500 hover:to-indigo-500 text-white font-semibold text-xs shadow-lg shadow-violet-500/25 border border-violet-400/30 transition-all transform hover:-translate-y-0.5 active:translate-y-0 no-underline cursor-pointer"
                                        >
                                          <ShieldCheck className="w-4 h-4 text-emerald-300" />
                                          <span>{children}</span>
                                          <ExternalLink className="w-3.5 h-3.5 opacity-80" />
                                        </a>
                                      );
                                    }
                                    return (
                                      <a
                                        href={href}
                                        target="_blank"
                                        rel="noopener noreferrer"
                                        className="text-violet-400 hover:text-violet-300 underline underline-offset-2 inline-flex items-center gap-0.5 font-medium"
                                      >
                                        {children}
                                        <ExternalLink className="w-3 h-3 opacity-60 inline ml-0.5" />
                                      </a>
                                    );
                                  },
                                }}
                              >
                                {clean(msg.content)}
                              </ReactMarkdown>
                            )
                            : msg.content
                        }
                        {/* Streaming cursor */}
                        {msg.isStreaming && msg.content && (
                          <motion.span
                            className="inline-block w-0.5 h-4 bg-violet-400 ml-0.5 align-middle rounded-full"
                            animate={{ opacity: [1, 0] }}
                            transition={{ duration: 0.6, repeat: Infinity }}
                          />
                        )}
                      </div>

                      {/* Feedback */}
                      {msg.role === "bot" && !msg.isStreaming && msg.question && (
                        <div className="zen-feedback-wrap">
                          <FeedbackPanel chatId={msg.chatId || sessionId} />
                        </div>
                      )}

                      {/* Follow-up suggestions */}
                      {msg.role === "bot" && !msg.isStreaming && msg.suggested_followups && msg.suggested_followups.length > 0 && (
                        <div className="zen-followups">
                          <span className="zen-followups-label">
                            <MessageSquare className="w-3 h-3" />
                            Suggested follow-ups
                          </span>
                          <div className="zen-followups-list">
                            {msg.suggested_followups.map((f, i) => (
                              <button key={i} className="zen-followup-btn" onClick={() => handleSend(f)}>
                                <ChevronRight className="w-3 h-3 shrink-0 opacity-60" />
                                {f}
                              </button>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  </motion.div>
                ))}
                {turnSpacerHeight > 0 && (
                  <div aria-hidden style={{ height: `${turnSpacerHeight}px`, flexShrink: 0 }} />
                )}
              </div>
            )}
        </div>

        {/* ── Input Bar ── */}
        <div className={cn("zen-input-outer", isTyping ? "zen-input-outer--typing" : "zen-input-outer--idle")}>
          <motion.div
            className={cn("zen-input-card", inputFocused && "zen-input-card--focused")}
            initial={{ y: 16, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            transition={{ delay: 0.15, duration: 0.4 }}
          >
            {/* Command palette */}
            <AnimatePresence>
              {showCommandPalette && (
                <motion.div
                  ref={commandPaletteRef}
                  className="zen-cmd-palette"
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: 6 }}
                  transition={{ duration: 0.15 }}
                >
                  {commandSuggestions.map((c, i) => (
                    <motion.div
                      key={c.prefix}
                      className={cn("zen-cmd-item", activeSuggestion === i && "zen-cmd-item--active")}
                      onClick={() => selectCommand(i)}
                      initial={{ opacity: 0 }}
                      animate={{ opacity: 1 }}
                      transition={{ delay: i * 0.04 }}
                    >
                      <span className="zen-cmd-icon">{c.icon}</span>
                      <span className="font-medium text-white/80">{c.label}</span>
                      <span className="ml-auto text-[11px] text-white/30 font-mono">{c.prefix}</span>
                    </motion.div>
                  ))}
                </motion.div>
              )}
            </AnimatePresence>

            {/* Textarea */}
            <div className="zen-textarea-wrap">
              <textarea
                ref={textareaRef}
                value={value}
                onChange={(e) => { setValue(e.target.value); adjustHeight(); }}
                onKeyDown={handleKeyDown}
                onFocus={() => setInputFocused(true)}
                onBlur={() => setInputFocused(false)}
                placeholder="Ask anything about MITS Gwalior…"
                className="zen-textarea"
                style={{ overflow: "hidden" }}
                rows={1}
              />
            </div>

            {/* Toolbar */}
            <div className="zen-toolbar">
              <div className="zen-toolbar-left">
                {/* Command */}
                <button
                  type="button"
                  data-command-button
                  onClick={(e) => { e.stopPropagation(); setShowCommandPalette((p) => !p); }}
                  className={cn("zen-tool-btn", showCommandPalette && "zen-tool-btn--active")}
                  title="Commands"
                >
                  <Command className="w-4 h-4" />
                </button>

                {/* Mic */}
                <button
                  type="button"
                  onClick={toggleVoiceInput}
                  className={cn("zen-tool-btn", isListening && "zen-tool-btn--listening")}
                  title={isListening ? "Stop Voice" : "Voice Input"}
                >
                  {isListening ? <Mic className="w-4 h-4" /> : <MicOff className="w-4 h-4" />}
                </button>

                {/* Speaker */}
                <button
                  type="button"
                  onClick={toggleSpeech}
                  className={cn("zen-tool-btn", speechSynthesisActive && "zen-tool-btn--speaking")}
                  title={speechSynthesisActive ? "Mute Voice" : "Enable Voice"}
                >
                  {speechSynthesisActive
                    ? <Volume2 className={cn("w-4 h-4", isSpeaking && "animate-pulse")} />
                    : <VolumeX className="w-4 h-4" />
                  }
                </button>
              </div>

              {/* Send */}
              <motion.button
                type="button"
                onClick={handleSend}
                disabled={isTyping || !value.trim()}
                className={cn("zen-send-btn", value.trim() && !isTyping ? "zen-send-btn--active" : "zen-send-btn--disabled")}
                whileHover={value.trim() && !isTyping ? { scale: 1.04 } : {}}
                whileTap={value.trim() && !isTyping ? { scale: 0.96 } : {}}
              >
                {isTyping
                  ? <Loader2 className="w-3.5 h-3.5 animate-[spin_1.5s_linear_infinite]" />
                  : <Send className="w-3.5 h-3.5" />
                }
                <span className="text-xs sm:text-sm font-semibold">{isTyping ? "Thinking…" : "Send"}</span>
              </motion.button>
            </div>
          </motion.div>

          {/* Footer credit */}
          <div className="zen-footer">
            <p className="zen-footer-disclaimer">
              Zen AI can make mistakes. Always verify important deadlines on the official website.
            </p>
            <a href="/developer" className="zen-footer-credit">
              <Code className="w-3 h-3" />
              Made by Amit Manmode
            </a>
          </div>
        </div>
      </main>

      {/* ── Modals & Drawers ── */}
      <MitsPortalsModal
        isOpen={isPortalsOpen}
        onClose={() => setIsPortalsOpen(false)}
      />

      <StudentAuthModal
        isOpen={isAuthModalOpen}
        onClose={() => setIsAuthModalOpen(false)}
        onLoginSuccess={async (user) => {
          setStudentUser(user);
          await refreshConversationsFromServer(user.email);
          const currentCid = activeSessionIdRef.current;
          if (currentCid) {
            fetchConversationDetail(currentCid)
              .then((detail) => setMessages(mapDetailMessages(detail.messages)))
              .catch(() => {});
          }
        }}
      />

      <ChatHistoryDrawer
        isOpen={isHistoryOpen}
        onClose={() => setIsHistoryOpen(false)}
        activeSessionId={sessionId}
        studentUser={studentUser}
        savedConversations={savedConversations}
        onSelectConversation={handleSelectConversation}
        onNewChat={handleStartNewChat}
        onDeleteConversation={handleDeleteConversation}
        onRenameConversation={handleRenameConversation}
        onClearAll={handleClearAllHistory}
        onOpenAuth={() => setIsAuthModalOpen(true)}
        isBackendSynced={isBackendSynced}
        isLoading={isHistoryLoading}
        error={historyError}
      />

      {/* Mobile Slide-Over Menu Drawer (< 640px) */}
      {mounted &&
        createPortal(
          <AnimatePresence>
            {isMobileMenuOpen && (
              <motion.div
                key="mobile-nav-backdrop"
                className="fixed inset-0 z-[9998] bg-black/75 backdrop-blur-sm flex justify-end sm:hidden"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.18 }}
                onClick={() => setIsMobileMenuOpen(false)}
              >
                <motion.div
                  className="w-[84vw] max-w-[320px] h-full bg-[#0c0d16] border-l border-white/10 shadow-2xl flex flex-col text-white"
                  initial={{ x: "100%" }}
                  animate={{ x: 0 }}
                  exit={{ x: "100%" }}
                  transition={{ type: "spring", damping: 28, stiffness: 280 }}
                  onClick={(e) => e.stopPropagation()}
                >
                  <div className="flex items-center justify-between px-4 py-3.5 border-b border-white/10 bg-white/[0.02]">
                    <div className="flex items-center gap-2.5">
                      <div className="zen-logo-icon">
                        <Sparkles className="w-4 h-4 text-violet-300" />
                      </div>
                      <div>
                        <div className="text-sm font-bold text-white leading-tight">MITS Chat Bot</div>
                        <div className="flex items-center gap-1.5 text-[11px] text-emerald-400">
                          <span className="zen-badge-dot" />
                          <span>Online</span>
                        </div>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => setIsMobileMenuOpen(false)}
                      className="w-8 h-8 rounded-lg flex items-center justify-center text-white/60 hover:text-white hover:bg-white/10"
                      aria-label="Close menu"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  </div>

                  <div className="flex-1 overflow-y-auto p-4 space-y-3">
                    {studentUser ? (
                      <div className="p-3 rounded-xl bg-white/[0.04] border border-white/10 space-y-2.5">
                        <div className="flex items-center gap-2.5 min-w-0">
                          {studentUser.picture ? (
                            <img
                              src={studentUser.picture}
                              alt={studentUser.name}
                              className="w-9 h-9 rounded-full object-cover border border-violet-400/50 shrink-0"
                            />
                          ) : (
                            <div className="w-9 h-9 rounded-full bg-violet-500/30 text-xs font-bold flex items-center justify-center text-violet-200 shrink-0">
                              {studentUser.name?.charAt(0).toUpperCase() || "S"}
                            </div>
                          )}
                          <div className="min-w-0">
                            <div className="text-xs font-semibold text-white truncate">{studentUser.name}</div>
                            <div className="text-[11px] text-white/45 truncate">{studentUser.email}</div>
                          </div>
                        </div>

                        <div className="p-2.5 rounded-lg bg-black/30 border border-white/10 space-y-2">
                          <div className="flex items-center justify-between text-xs">
                            <span className="font-semibold flex items-center gap-1.5">
                              <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
                              MITS NbN Portal
                            </span>
                            <span
                              className={cn(
                                "text-[10px] px-1.5 py-0.5 rounded-full font-medium",
                                nbnStatus?.isLinked
                                  ? "bg-emerald-500/20 text-emerald-300"
                                  : "bg-amber-500/20 text-amber-300"
                              )}
                            >
                              {nbnStatus?.isLinked ? "Linked" : "Not Linked"}
                            </span>
                          </div>
                          {nbnStatus?.isLinked ? (
                            <button
                              type="button"
                              disabled={nbnLoading}
                              onClick={() => {
                                setIsMobileMenuOpen(false);
                                handleDisconnectNbn();
                              }}
                              className="w-full flex items-center justify-center gap-1.5 py-1.5 rounded-md bg-rose-500/15 text-rose-300 border border-rose-500/30 text-xs font-medium"
                            >
                              <Unlink className="w-3.5 h-3.5" />
                              <span>Disconnect NbN Portal</span>
                            </button>
                          ) : (
                            <button
                              type="button"
                              disabled={nbnLoading}
                              onClick={() => {
                                setIsMobileMenuOpen(false);
                                handleConnectNbn();
                              }}
                              className="w-full flex items-center justify-center gap-1.5 py-1.5 rounded-md bg-gradient-to-r from-violet-600 to-indigo-600 text-white text-xs font-medium"
                            >
                              <Link2 className="w-3.5 h-3.5" />
                              <span>Connect NbN Portal</span>
                            </button>
                          )}
                        </div>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => {
                          setIsMobileMenuOpen(false);
                          setIsAuthModalOpen(true);
                        }}
                        className="w-full flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl bg-gradient-to-r from-violet-600 to-indigo-600 text-white text-xs font-semibold shadow-lg shadow-violet-950/40"
                      >
                        <GraduationCap className="w-4 h-4" />
                        <span>Student Sign In</span>
                      </button>
                    )}

                    <div className="space-y-1.5 pt-1">
                      <button
                        type="button"
                        onClick={() => {
                          setIsMobileMenuOpen(false);
                          handleStartNewChat();
                        }}
                        className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-xl bg-white/[0.03] hover:bg-white/[0.07] border border-white/10 text-xs font-medium text-white/90"
                      >
                        <Plus className="w-4 h-4 text-violet-400" />
                        <span>New Chat</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => {
                          setIsMobileMenuOpen(false);
                          setIsHistoryOpen(true);
                        }}
                        className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-xl bg-white/[0.03] hover:bg-white/[0.07] border border-white/10 text-xs font-medium text-white/90"
                      >
                        <Clock className="w-4 h-4 text-violet-400" />
                        <span>Saved History</span>
                        {savedConversations.length > 0 && (
                          <span className="ml-auto px-1.5 py-0.5 rounded-full bg-violet-500/30 text-violet-200 text-[10px] font-bold">
                            {savedConversations.length}
                          </span>
                        )}
                      </button>

                      <button
                        type="button"
                        onClick={() => {
                          setIsMobileMenuOpen(false);
                          setIsPortalsOpen(true);
                        }}
                        className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-xl bg-white/[0.03] hover:bg-white/[0.07] border border-white/10 text-xs font-medium text-white/90"
                      >
                        <Building2 className="w-4 h-4 text-violet-400" />
                        <span>MITS Portals</span>
                        <ExternalLink className="w-3.5 h-3.5 ml-auto opacity-50" />
                      </button>

                      <a
                        href="/developer"
                        onClick={() => setIsMobileMenuOpen(false)}
                        className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-xl bg-white/[0.03] hover:bg-white/[0.07] border border-white/10 text-xs font-medium text-white/90"
                      >
                        <Code className="w-4 h-4 text-violet-400" />
                        <span>About Developer</span>
                      </a>
                    </div>
                  </div>

                  {studentUser && (
                    <div className="p-4 border-t border-white/10">
                      <button
                        type="button"
                        onClick={() => {
                          setIsMobileMenuOpen(false);
                          handleStudentLogout();
                        }}
                        className="w-full flex items-center justify-center gap-2 py-2 rounded-xl bg-rose-500/10 text-rose-300 border border-rose-500/20 text-xs font-medium"
                      >
                        <LogOut className="w-3.5 h-3.5" />
                        <span>Sign Out</span>
                      </button>
                    </div>
                  )}
                </motion.div>
              </motion.div>
            )}
          </AnimatePresence>,
          document.body
        )}
    </div>
  );
}
