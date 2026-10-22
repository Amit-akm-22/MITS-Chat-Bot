"use client";

import { useState, useRef, useEffect, useCallback } from "react";
import {
  Send, User, Bot, Loader2, Command, MonitorIcon, Sparkles,
  Code, Mic, MicOff, Volume2, VolumeX, GraduationCap,
  ChevronRight, Zap, BookOpen, BriefcaseBusiness, MessageSquare
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { FeedbackPanel } from "./FeedbackPanel";
import { getApiUrl } from "@/lib/api-config";
import { cn } from "@/lib/utils";
import { motion, AnimatePresence } from "framer-motion";
import * as React from "react";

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

function TypingDots() {
  return (
    <div className="flex items-center gap-1 py-1">
      {[0, 1, 2].map((i) => (
        <motion.span
          key={i}
          className="w-2 h-2 rounded-full bg-violet-400"
          animate={{ opacity: [0.3, 1, 0.3], y: [0, -4, 0] }}
          transition={{ duration: 1.1, repeat: Infinity, delay: i * 0.18, ease: "easeInOut" }}
        />
      ))}
    </div>
  );
}

// ─── Types ──────────────────────────────────────────────────────────────────

interface Message {
  id: string;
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
  { icon: <BriefcaseBusiness className="w-3.5 h-3.5" />, label: "Placements", value: "What are the placement statistics at MITS Gwalior?" },
  { icon: <BookOpen className="w-3.5 h-3.5" />, label: "Courses", value: "What courses does MITS offer?" },
  { icon: <Zap className="w-3.5 h-3.5" />, label: "Fee Structure", value: "What is the fee structure for B.Tech at MITS?" },
];

// ─── Main Component ──────────────────────────────────────────────────────────

export function ChatComponent() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [sessionId] = useState(() => generateUUID());
  const messagesEndRef = useRef<HTMLDivElement>(null);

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

  const { textareaRef, adjustHeight } = useAutoResizeTextarea({ minHeight: 52, maxHeight: 180 });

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

  useEffect(() => { messagesEndRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages]);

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
    } else if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (value.trim()) handleSend();
    }
  };

  const handleSend = async (overrideValue?: string | React.MouseEvent) => {
    const text = typeof overrideValue === "string" ? overrideValue : value;
    if (!text.trim() || isTyping) return;

    const userMsg: Message = { id: generateUUID(), role: "user", content: text };
    setMessages((p) => [...p, userMsg]);

    setValue("");
    adjustHeight(true);
    setIsTyping(true);

    const botId = generateUUID();
    setMessages((p) => [...p, { id: botId, role: "bot", content: "", isStreaming: true, question: text }]);

    try {
      const res = await fetch(getApiUrl("/chat/stream"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: text, session_id: sessionId }),
      });

      if (!res.body) throw new Error("No body");
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let full = "";

      while (true) {
        const { done, value: chunk } = await reader.read();
        if (done) break;
        for (const line of decoder.decode(chunk, { stream: true }).split("\n")) {
          if (!line.startsWith("data: ")) continue;
          const data = line.slice(6);
          if (data.trim() === "[DONE]") {
            const c = clean(full);
            if (c !== full) { full = c; setMessages((p) => p.map((m) => (m.id === botId ? { ...m, content: full } : m))); }
            if (speechSynthesisActive) speakText(clean(full));
            continue;
          }
          const token = data.replace(/\\n/g, "\n");
          full += token;
          setMessages((p) => p.map((m) => (m.id === botId ? { ...m, content: clean(full) } : m)));
        }
      }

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
            ? { ...m, content: finalContent || full, isStreaming: false, suggested_followups: followups.length ? followups : undefined }
            : m
        )
      );
    } catch (err) {
      console.error(err);
      setMessages((p) =>
        p.map((m) =>
          m.id === botId ? { ...m, content: "Sorry, I encountered an error. Please try again.", isStreaming: false } : m
        )
      );
    } finally {
      setIsTyping(false);
    }
  };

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

    // 4. Ensure structured formatting:
    // Ensure bullet points start with a fresh line & proper list formatting
    s = s.replace(/([^\n])\s*\n\s*-\s+/g, "$1\n- ");
    s = s.replace(/([^\n\-])\n-\s+/g, "$1\n\n- ");

    // Ensure double newline before headings and bold topic headers
    s = s.replace(/([^\n])\s*\n\s*(#{1,4}\s+)/g, "$1\n\n$2");
    s = s.replace(/([.?!:])\s*\n\s*(\*\*[^*]+:\*\*)/g, "$1\n\n$2");

    // 5. Clean up excessive line breaks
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
          <div className="zen-logo-group">
            <div className="zen-logo-icon">
              <Sparkles className="w-4 h-4 text-violet-300" />
            </div>
            <div>
              <span className="zen-logo-title">MITS</span>
              <span className="zen-logo-sub">Chat Bot</span>
            </div>
          </div>
          <div className="zen-header-badge">
            <span className="zen-badge-dot" />
            <span>Online</span>
          </div>
        </div>
      </header>

      {/* ── Main ── */}
      <main className="zen-main">

        {/* ── Messages ── */}
        <div className="zen-messages-wrap">
          <AnimatePresence mode="wait">
            {!hasMessages ? (
              <motion.div
                key="landing"
                className="zen-landing"
                initial={{ opacity: 0, y: 24 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -12 }}
                transition={{ duration: 0.55, ease: "easeOut" }}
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
                  transition={{ delay: 0.42 }}
                >
                  {QUICK_TOPICS.map((t, i) => (
                    <motion.button
                      key={t.label}
                      className="zen-topic-pill"
                      onClick={() => handleSend(t.value)}
                      initial={{ opacity: 0, y: 8 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ delay: 0.45 + i * 0.07 }}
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
              <motion.div
                key="chat"
                className="zen-chat-list"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                transition={{ duration: 0.3 }}
              >
                {messages.map((msg, idx) => (
                  <motion.div
                    key={msg.id}
                    className={cn("zen-msg-row", msg.role === "user" ? "zen-msg-row--user" : "zen-msg-row--bot")}
                    initial={{ opacity: 0, y: 12 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.35, delay: idx === messages.length - 1 ? 0 : 0 }}
                  >
                    {/* Avatar */}
                    <div className={cn("zen-avatar", msg.role === "user" ? "zen-avatar--user" : "zen-avatar--bot")}>
                      {msg.role === "user"
                        ? <User className="w-4 h-4" />
                        : <Sparkles className="w-4 h-4 text-violet-300" />
                      }
                    </div>

                    {/* Bubble + extras */}
                    <div className={cn("zen-bubble-col", msg.role === "user" ? "items-end" : "items-start")}>
                      <div className={cn("zen-bubble", msg.role === "user" ? "zen-bubble--user" : "zen-bubble--bot")}>
                        {msg.isStreaming && !msg.content
                          ? <TypingDots />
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
                          <FeedbackPanel chatId={sessionId} />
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
                <div ref={messagesEndRef} />
              </motion.div>
            )}
          </AnimatePresence>
        </div>

        {/* ── Input Bar ── */}
        <div className="zen-input-outer">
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
                placeholder="Ask about MITS admissions, placements, or courses…"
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
                  ? <Loader2 className="w-4 h-4 animate-[spin_1.5s_linear_infinite]" />
                  : <Send className="w-4 h-4" />
                }
                <span className="text-sm font-semibold">{isTyping ? "Thinking…" : "Send"}</span>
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
    </div>
  );
}
