"use client";

import { useEffect, useRef, useCallback, useTransition } from "react";
import { useState } from "react";
import { cn } from "../../lib/utils";
import {
    ImageIcon,
    Figma,
    MonitorIcon,
    Paperclip,
    SendIcon,
    XIcon,
    LoaderIcon,
    Sparkles,
    Command,
    GraduationCap,
    Briefcase,
    Home,
    BookOpen,
    RotateCcw,
    StopCircle,
    MessageSquarePlus,
    ExternalLink,
    Zap,
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import * as React from "react";
import ReactMarkdown from "react-markdown";

/* ── Auto-resize textarea hook ──────────────────────────── */

interface UseAutoResizeTextareaProps {
    minHeight: number;
    maxHeight?: number;
}

function useAutoResizeTextarea({
    minHeight,
    maxHeight,
}: UseAutoResizeTextareaProps) {
    const textareaRef = useRef<HTMLTextAreaElement>(null);

    const adjustHeight = useCallback(
        (reset?: boolean) => {
            const textarea = textareaRef.current;
            if (!textarea) return;

            if (reset) {
                textarea.style.height = `${minHeight}px`;
                return;
            }

            textarea.style.height = `${minHeight}px`;
            const newHeight = Math.max(
                minHeight,
                Math.min(
                    textarea.scrollHeight,
                    maxHeight ?? Number.POSITIVE_INFINITY
                )
            );

            textarea.style.height = `${newHeight}px`;
        },
        [minHeight, maxHeight]
    );

    useEffect(() => {
        const textarea = textareaRef.current;
        if (textarea) {
            textarea.style.height = `${minHeight}px`;
        }
    }, [minHeight]);

    useEffect(() => {
        const handleResize = () => adjustHeight();
        window.addEventListener("resize", handleResize);
        return () => window.removeEventListener("resize", handleResize);
    }, [adjustHeight]);

    return { textareaRef, adjustHeight };
}

/* ── Types ──────────────────────────────────────────────── */

interface ChatMessage {
    id: string;
    role: "user" | "assistant";
    content: string;
    citations?: { title: string; url?: string }[];
    responseTime?: number;
    isError?: boolean;
    timestamp: Date;
}

interface QuickSuggestion {
    icon: React.ReactNode;
    label: string;
    question: string;
}

/* ── Textarea component ─────────────────────────────────── */

interface TextareaProps
    extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
    containerClassName?: string;
    showRing?: boolean;
}

const Textarea = React.forwardRef<HTMLTextAreaElement, TextareaProps>(
    ({ className, containerClassName, showRing = true, ...props }, ref) => {
        return (
            <div className={cn("relative", containerClassName)}>
                <textarea
                    className={cn(
                        "flex min-h-[80px] w-full rounded-md bg-transparent px-3 py-2 text-sm",
                        "transition-all duration-200 ease-in-out",
                        "placeholder:text-white/25",
                        "disabled:cursor-not-allowed disabled:opacity-50",
                        "focus:outline-none",
                        className
                    )}
                    ref={ref}
                    {...props}
                />
            </div>
        );
    }
);
Textarea.displayName = "Textarea";

/* ── Main Chat Component ────────────────────────────────── */

const API_BASE = "/api";

export function AnimatedAIChat() {
    const [value, setValue] = useState("");
    const [messages, setMessages] = useState<ChatMessage[]>([]);
    const [isLoading, setIsLoading] = useState(false);
    const [sessionId, setSessionId] = useState<string | null>(null);
    const [mousePosition, setMousePosition] = useState({ x: 0, y: 0 });
    const { textareaRef, adjustHeight } = useAutoResizeTextarea({
        minHeight: 48,
        maxHeight: 160,
    });
    const [inputFocused, setInputFocused] = useState(false);
    const chatEndRef = useRef<HTMLDivElement>(null);
    const abortRef = useRef<AbortController | null>(null);

    const suggestions: QuickSuggestion[] = [
        {
            icon: <GraduationCap className="w-4 h-4" />,
            label: "Admissions",
            question: "What are the admission criteria for B.Tech at MITS?",
        },
        {
            icon: <Briefcase className="w-4 h-4" />,
            label: "Placements",
            question:
                "Tell me about placement statistics and top recruiters",
        },
        {
            icon: <Home className="w-4 h-4" />,
            label: "Hostel",
            question: "What hostel facilities are available at MITS?",
        },
        {
            icon: <BookOpen className="w-4 h-4" />,
            label: "Courses",
            question: "Which departments and courses does MITS offer?",
        },
    ];

    // Auto-scroll on new messages
    useEffect(() => {
        chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }, [messages, isLoading]);

    // Mouse tracker for ambient glow
    useEffect(() => {
        const handleMouseMove = (e: MouseEvent) => {
            setMousePosition({ x: e.clientX, y: e.clientY });
        };
        window.addEventListener("mousemove", handleMouseMove);
        return () => window.removeEventListener("mousemove", handleMouseMove);
    }, []);

    const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            if (value.trim() && !isLoading) {
                handleSendMessage(value.trim());
            }
        }
    };

    const handleSendMessage = async (question: string) => {
        if (!question || isLoading) return;

        const userMsg: ChatMessage = {
            id: Date.now().toString(),
            role: "user",
            content: question,
            timestamp: new Date(),
        };

        setMessages((prev) => [...prev, userMsg]);
        setValue("");
        adjustHeight(true);
        setIsLoading(true);

        try {
            abortRef.current = new AbortController();

            const response = await fetch(`${API_BASE}/chat/`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    question: question,
                    session_id: sessionId,
                }),
                signal: abortRef.current.signal,
            });

            if (!response.ok) throw new Error(`HTTP ${response.status}`);

            const data = await response.json();

            if (!sessionId) setSessionId(data.session_id);

            const botMsg: ChatMessage = {
                id: (Date.now() + 1).toString(),
                role: "assistant",
                content: data.answer,
                citations: data.citations || [],
                responseTime: data.response_time_ms,
                timestamp: new Date(),
            };

            setMessages((prev) => [...prev, botMsg]);
        } catch (error: any) {
            if (error.name === "AbortError") return;

            const errorMsg: ChatMessage = {
                id: (Date.now() + 1).toString(),
                role: "assistant",
                content:
                    "I'm sorry, I'm having trouble connecting right now. Please make sure the backend server is running and try again.",
                isError: true,
                timestamp: new Date(),
            };
            setMessages((prev) => [...prev, errorMsg]);
        } finally {
            setIsLoading(false);
        }
    };

    const stopGeneration = () => {
        if (abortRef.current) {
            abortRef.current.abort();
            setIsLoading(false);
        }
    };

    const clearChat = () => {
        setMessages([]);
        setSessionId(null);
    };

    const showWelcome = messages.length === 0 && !isLoading;

    return (
        <div className="h-screen flex flex-col w-full bg-[#0A0A0B] text-white relative overflow-hidden">
            {/* ── Ambient Background ────────────────────── */}
            <div className="absolute inset-0 w-full h-full overflow-hidden pointer-events-none">
                <div className="absolute top-0 left-1/4 w-96 h-96 bg-blue-600/[0.07] rounded-full mix-blend-normal filter blur-[128px] animate-pulse" />
                <div className="absolute bottom-0 right-1/4 w-96 h-96 bg-indigo-500/[0.07] rounded-full mix-blend-normal filter blur-[128px] animate-pulse delay-700" />
                <div className="absolute top-1/4 right-1/3 w-64 h-64 bg-amber-500/[0.05] rounded-full mix-blend-normal filter blur-[96px] animate-pulse delay-1000" />
            </div>

            {/* ── Navbar ─────────────────────────────────── */}
            <motion.nav
                className="relative z-20 w-full"
                initial={{ opacity: 0, y: -20 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.5, ease: "easeOut" }}
            >
                <div className="mx-auto px-4 py-2.5">
                    <div className="relative group">
                        {/* Animated gradient border glow */}
                        <div className="absolute -inset-[1px] bg-gradient-to-r from-blue-500/20 via-amber-500/20 to-blue-500/20 rounded-2xl opacity-0 group-hover:opacity-100 transition-opacity duration-700 blur-sm" />
                        
                        <div className="relative flex items-center justify-between px-5 py-3 backdrop-blur-2xl bg-white/[0.04] rounded-2xl border border-white/[0.07] shadow-lg shadow-black/10">
                            {/* Left: Logo + Branding */}
                            <div className="flex items-center gap-3.5">
                                <motion.div 
                                    className="relative flex-shrink-0"
                                    whileHover={{ scale: 1.08 }}
                                    transition={{ type: "spring", stiffness: 400, damping: 15 }}
                                >
                                    <div className="w-9 h-9 rounded-full bg-white flex items-center justify-center shadow-md shadow-blue-500/15 ring-[1.5px] ring-white/20 overflow-hidden p-0.5">
                                        <img
                                            src="/assets/images/mits-logo (1).png"
                                            alt="MITS Logo"
                                            className="w-full h-full object-contain rounded-full"
                                        />
                                    </div>
                                    <div className="absolute -bottom-px -right-px w-2.5 h-2.5 rounded-full bg-emerald-500 border-[1.5px] border-[#0e1117] shadow-sm shadow-emerald-500/50" />
                                </motion.div>

                                <div className="flex flex-col">
                                    <div className="flex items-center gap-1.5">
                                        <h1 className="text-[15px] font-bold text-white leading-none tracking-tight">
                                            Zen
                                        </h1>
                                        <span className="px-1.5 py-0.5 rounded text-[8px] font-bold uppercase tracking-wider bg-gradient-to-r from-blue-500/20 to-cyan-500/20 border border-blue-500/25 text-blue-400 leading-none">
                                            AI
                                        </span>
                                        <motion.div
                                            animate={{ rotate: [0, 15, -15, 0] }}
                                            transition={{ duration: 2, repeat: Infinity, repeatDelay: 4 }}
                                        >
                                            <Sparkles className="w-3 h-3 text-amber-400/70" />
                                        </motion.div>
                                    </div>
                                    <p className="text-[9px] text-white/25 font-medium mt-0.5 hidden sm:block">
                                        MITS Gwalior · Deemed University · NAAC A++
                                    </p>
                                </div>
                            </div>

                            {/* Center: Status pill */}
                            <div className="hidden sm:flex items-center">
                                <motion.div 
                                    className="flex items-center gap-2 px-3 py-1.5 rounded-full bg-emerald-500/[0.08] border border-emerald-500/20"
                                    initial={{ scale: 0.9 }}
                                    animate={{ scale: 1 }}
                                    transition={{ delay: 0.3 }}
                                >
                                    <span className="relative flex h-2 w-2">
                                        <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
                                        <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500" />
                                    </span>
                                    <span className="text-[11px] font-medium text-emerald-400">AI Online</span>
                                </motion.div>
                            </div>

                            {/* Right: Actions */}
                            <div className="flex items-center gap-1.5">
                                {/* Institute link */}
                                <motion.a
                                    href="https://mitsgwalior.in"
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    whileHover={{ scale: 1.05 }}
                                    whileTap={{ scale: 0.95 }}
                                    className="hidden sm:flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white/[0.04] hover:bg-white/[0.08] border border-white/[0.06] hover:border-white/[0.12] text-white/40 hover:text-white/80 text-[11px] font-medium transition-all duration-300"
                                >
                                    <ExternalLink className="w-3 h-3" />
                                    <span>Institute</span>
                                </motion.a>

                                {/* New Chat button */}
                                {messages.length > 0 && (
                                    <motion.button
                                        onClick={clearChat}
                                        whileHover={{ scale: 1.05 }}
                                        whileTap={{ scale: 0.92 }}
                                        className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-gradient-to-r from-blue-500/10 to-cyan-500/10 hover:from-blue-500/20 hover:to-cyan-500/20 border border-blue-500/20 hover:border-blue-400/30 text-blue-400 hover:text-blue-300 text-[11px] font-medium transition-all duration-300"
                                        title="New Chat"
                                        initial={{ opacity: 0, scale: 0.8 }}
                                        animate={{ opacity: 1, scale: 1 }}
                                    >
                                        <MessageSquarePlus className="w-3.5 h-3.5" />
                                        <span className="hidden sm:inline">New Chat</span>
                                    </motion.button>
                                )}

                                {/* Mobile status dot */}
                                <div className="sm:hidden flex items-center justify-center w-8 h-8 rounded-xl bg-white/[0.04]">
                                    <span className="relative flex h-2 w-2">
                                        <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
                                        <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500" />
                                    </span>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            </motion.nav>

            {/* ── Chat Area ─────────────────────────────── */}
            <div className="flex-1 overflow-y-auto relative z-10">
                <AnimatePresence mode="wait">
                    {showWelcome ? (
                        /* ── Welcome Screen ─────────────── */
                        <motion.div
                            key="welcome"
                            className="flex flex-col items-center justify-center h-full px-6 py-10"
                            initial={{ opacity: 0, y: 20 }}
                            animate={{ opacity: 1, y: 0 }}
                            exit={{ opacity: 0, y: -20 }}
                            transition={{ duration: 0.5 }}
                        >
                            <motion.div
                                className="relative mb-6"
                                initial={{ scale: 0.8, opacity: 0 }}
                                animate={{ scale: 1, opacity: 1 }}
                                transition={{
                                    delay: 0.1,
                                    type: "spring",
                                    stiffness: 200,
                                }}
                            >
                                <div className="w-20 h-20 rounded-full bg-white flex items-center justify-center
                                    shadow-2xl shadow-blue-500/25 ring-2 ring-white/10 hover:ring-blue-400/30 transition-all duration-500 p-1.5 overflow-hidden">
                                    <img
                                        src="/assets/images/mits-logo (1).png"
                                        alt="MITS Logo"
                                        className="w-full h-full object-contain"
                                    />
                                </div>
                                <div className="absolute -top-0.5 -right-0.5 w-4 h-4 rounded-full bg-emerald-500 border-2 border-[#0A0A0B] animate-pulse" />
                            </motion.div>

                            <motion.h2
                                className="text-3xl sm:text-4xl font-bold text-white mb-2 text-center"
                                initial={{ opacity: 0, y: 10 }}
                                animate={{ opacity: 1, y: 0 }}
                                transition={{ delay: 0.2 }}
                            >
                                Zen
                                <span className="ml-2 px-2 py-0.5 rounded-md text-xs font-bold uppercase tracking-wider bg-gradient-to-r from-blue-500/20 to-cyan-500/20 border border-blue-500/25 text-blue-400 align-middle">
                                    AI
                                </span>
                            </motion.h2>

                            <motion.div
                                className="text-center mb-2"
                                initial={{ opacity: 0 }}
                                animate={{ opacity: 1 }}
                                transition={{ delay: 0.25 }}
                            >
                                <p className="text-white/40 text-[10px] font-medium tracking-wide">
                                    माधव प्रौद्योगिकी एवं विज्ञान संस्थान, ग्वालियर (म.प्र.), भारत
                                </p>
                                <p className="text-white/50 text-[11px] font-semibold tracking-wide uppercase mt-0.5">
                                    Madhav Institute of Technology & Science, Gwalior (M.P.), India
                                </p>
                                <div className="flex items-center justify-center gap-2 mt-1.5">
                                    <span className="px-2 py-0.5 rounded-full text-[9px] font-semibold uppercase tracking-wider bg-amber-500/10 border border-amber-500/20 text-amber-400">
                                        Deemed University
                                    </span>
                                    <span className="px-2 py-0.5 rounded-full text-[9px] font-semibold uppercase tracking-wider bg-emerald-500/10 border border-emerald-500/20 text-emerald-400">
                                        NAAC A++
                                    </span>
                                </div>
                            </motion.div>

                            <motion.p
                                className="text-white/25 text-sm text-center max-w-md mb-10 leading-relaxed"
                                initial={{ opacity: 0 }}
                                animate={{ opacity: 1 }}
                                transition={{ delay: 0.3 }}
                            >
                                Your intelligent AI guide — ask me anything about
                                admissions, placements, courses, hostel, fees, and campus life.
                            </motion.p>

                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 w-full max-w-lg">
                                {suggestions.map((s, i) => (
                                    <motion.button
                                        key={i}
                                        onClick={() =>
                                            handleSendMessage(s.question)
                                        }
                                        className="backdrop-blur-md bg-white/[0.03] border border-white/[0.06] rounded-xl px-4 py-3 text-left text-sm text-white/60
                                            hover:bg-white/[0.07] hover:border-white/[0.12] hover:text-white
                                            transition-all duration-300 group flex items-start gap-3"
                                        initial={{ opacity: 0, y: 10 }}
                                        animate={{ opacity: 1, y: 0 }}
                                        transition={{
                                            delay: 0.3 + i * 0.08,
                                        }}
                                        whileHover={{ scale: 1.02 }}
                                        whileTap={{ scale: 0.98 }}
                                    >
                                        <span className="mt-0.5 text-white/40 group-hover:text-blue-400 transition-colors">
                                            {s.icon}
                                        </span>
                                        <span className="leading-snug">
                                            {s.question}
                                        </span>
                                    </motion.button>
                                ))}
                            </div>

                            <motion.div
                                className="mt-10 flex items-center gap-2 text-[11px] text-white/20"
                                initial={{ opacity: 0 }}
                                animate={{ opacity: 1 }}
                                transition={{ delay: 0.6 }}
                            >
                                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                                Powered by RAG + Local LLM via Ollama
                            </motion.div>
                        </motion.div>
                    ) : (
                        /* ── Messages ───────────────────── */
                        <motion.div
                            key="messages"
                            className="max-w-3xl mx-auto w-full px-4 py-6 space-y-5"
                            initial={{ opacity: 0 }}
                            animate={{ opacity: 1 }}
                            transition={{ duration: 0.3 }}
                        >
                            {messages.map((msg) => (
                                <MessageBubble key={msg.id} message={msg} />
                            ))}
                            {isLoading && <TypingIndicator />}
                            <div ref={chatEndRef} />
                        </motion.div>
                    )}
                </AnimatePresence>
            </div>

            {/* ── Input Area ────────────────────────────── */}
            <div className="relative z-20 px-4 pb-4 pt-2">
                <motion.div
                    className="max-w-3xl mx-auto"
                    initial={{ opacity: 0, y: 20 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: 0.2 }}
                >
                    <div className="relative backdrop-blur-2xl bg-white/[0.03] rounded-2xl border border-white/[0.06] shadow-2xl shadow-black/20">
                        <div className="px-4 pt-3 pb-1">
                            <Textarea
                                ref={textareaRef}
                                value={value}
                                onChange={(e) => {
                                    setValue(e.target.value);
                                    adjustHeight();
                                }}
                                onKeyDown={handleKeyDown}
                                onFocus={() => setInputFocused(true)}
                                onBlur={() => setInputFocused(false)}
                                placeholder="Ask Zen anything about MITS Gwalior..."
                                containerClassName="w-full"
                                className={cn(
                                    "w-full px-1 py-2",
                                    "resize-none",
                                    "bg-transparent",
                                    "border-none",
                                    "text-white/90 text-sm",
                                    "focus:outline-none",
                                    "placeholder:text-white/20",
                                    "min-h-[48px]"
                                )}
                                style={{
                                    overflow: "hidden",
                                }}
                                showRing={false}
                                disabled={isLoading}
                            />
                        </div>

                        <div className="px-4 pb-3 pt-1 flex items-center justify-between gap-4">
                            <div className="flex items-center gap-1">
                                {/* Quick suggestion chips when chatting */}
                                {messages.length > 0 && (
                                    <div className="flex items-center gap-1">
                                        {suggestions.slice(0, 2).map((s, i) => (
                                            <motion.button
                                                key={i}
                                                onClick={() =>
                                                    handleSendMessage(
                                                        s.question
                                                    )
                                                }
                                                className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-white/[0.04] hover:bg-white/[0.08] text-white/40 hover:text-white/70 text-[11px] transition-all"
                                                whileTap={{ scale: 0.95 }}
                                            >
                                                {s.icon}
                                                <span>{s.label}</span>
                                            </motion.button>
                                        ))}
                                    </div>
                                )}
                            </div>

                            <div className="flex items-center gap-2">
                                {isLoading ? (
                                    <motion.button
                                        type="button"
                                        onClick={stopGeneration}
                                        whileTap={{ scale: 0.95 }}
                                        className="px-4 py-2 rounded-lg text-sm font-medium bg-red-500/10 text-red-400 hover:bg-red-500/20 transition-all flex items-center gap-2"
                                    >
                                        <StopCircle className="w-4 h-4" />
                                        <span>Stop</span>
                                    </motion.button>
                                ) : (
                                    <motion.button
                                        type="button"
                                        onClick={() =>
                                            handleSendMessage(value.trim())
                                        }
                                        whileHover={{ scale: 1.02 }}
                                        whileTap={{ scale: 0.96 }}
                                        disabled={!value.trim()}
                                        className={cn(
                                            "px-4 py-2 rounded-lg text-sm font-medium transition-all",
                                            "flex items-center gap-2",
                                            value.trim()
                                                ? "bg-gradient-to-r from-blue-600 to-blue-700 text-white shadow-lg shadow-blue-500/20 hover:shadow-blue-500/30"
                                                : "bg-white/[0.05] text-white/25 cursor-not-allowed"
                                        )}
                                    >
                                        <SendIcon className="w-4 h-4" />
                                        <span>Send</span>
                                    </motion.button>
                                )}
                            </div>
                        </div>
                    </div>

                    <p className="text-center text-[10px] text-white/20 mt-2 max-w-xl mx-auto leading-relaxed">
                        MITS Copilot can make mistakes. Always verify important deadlines on the official website.
                        <br />
                        <a href="/developer" className="hover:text-blue-400 text-white/30 transition-colors font-semibold underline decoration-white/10 hover:decoration-blue-400/40">
                            developed by ayan ahmed khan
                        </a>
                    </p>
                </motion.div>
            </div>

            {/* ── Cursor glow effect ────────────────────── */}
            {inputFocused && (
                <motion.div
                    className="fixed w-[50rem] h-[50rem] rounded-full pointer-events-none z-0 opacity-[0.015] bg-gradient-to-r from-blue-500 via-indigo-500 to-amber-500 blur-[96px]"
                    animate={{
                        x: mousePosition.x - 400,
                        y: mousePosition.y - 400,
                    }}
                    transition={{
                        type: "spring",
                        damping: 25,
                        stiffness: 150,
                        mass: 0.5,
                    }}
                />
            )}
        </div>
    );
}

/* ── Message Bubble ─────────────────────────────────────── */

function MessageBubble({ message }: { message: ChatMessage }) {
    const isUser = message.role === "user";

    return (
        <motion.div
            className={`flex items-start gap-3 ${isUser ? "flex-row-reverse" : ""}`}
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.3, ease: "easeOut" }}
        >
            {/* Avatar */}
            {isUser ? (
                <motion.div
                    className="w-8 h-8 rounded-full bg-gradient-to-br from-emerald-500 to-teal-600 flex items-center justify-center flex-shrink-0 shadow-lg"
                    initial={{ scale: 0 }}
                    animate={{ scale: 1 }}
                    transition={{ type: "spring", stiffness: 300, damping: 20 }}
                >
                    <span className="text-white text-xs font-bold">U</span>
                </motion.div>
            ) : (
                <motion.div
                    className="w-8 h-8 rounded-full bg-white/[0.06] border border-white/[0.08] flex items-center justify-center flex-shrink-0 shadow-lg overflow-hidden p-0.5"
                    initial={{ scale: 0 }}
                    animate={{ scale: 1 }}
                    transition={{ type: "spring", stiffness: 300, damping: 20 }}
                >
                    <img src="/assets/images/mits-logo (1).png" alt="Zen AI" className="w-full h-full object-contain" />
                </motion.div>
            )}

            {/* Bubble */}
            <div className={`max-w-[75%] ${isUser ? "ml-auto" : "mr-auto"}`}>
                <div
                    className={cn(
                        "rounded-2xl px-4 py-3",
                        isUser
                            ? "bg-gradient-to-r from-blue-600 to-blue-700 text-white rounded-tr-md"
                            : message.isError
                              ? "backdrop-blur-md bg-red-500/[0.08] border border-red-500/20 text-red-300 rounded-tl-md"
                              : "backdrop-blur-md bg-white/[0.04] border border-white/[0.06] text-white/85 rounded-tl-md"
                    )}
                >
                    {isUser ? (
                        <p className="text-sm leading-relaxed">
                            {message.content}
                        </p>
                    ) : (
                        <div className="markdown-content text-sm leading-relaxed">
                            <ReactMarkdown>{message.content}</ReactMarkdown>
                        </div>
                    )}
                </div>

                {/* Citations */}
                {message.citations && message.citations.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-2">
                        <span className="text-[10px] uppercase tracking-wider text-white/25 font-semibold w-full mb-1">
                            Sources
                        </span>
                        {message.citations.map((c, i) => (
                            <a
                                key={i}
                                href={c.url || "#"}
                                target={c.url ? "_blank" : undefined}
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-white/[0.03] border border-white/[0.06] text-xs text-blue-300
                                    hover:bg-white/[0.06] transition-all duration-200 group"
                            >
                                <span className="w-5 h-5 rounded-full bg-blue-500/20 text-blue-400 flex items-center justify-center text-[10px] font-bold">
                                    {i + 1}
                                </span>
                                <span className="truncate max-w-[200px] group-hover:text-blue-200 transition-colors">
                                    {c.title}
                                </span>
                            </a>
                        ))}
                    </div>
                )}

                {/* Response time */}
                {message.responseTime && (
                    <div className="mt-1.5 text-[10px] text-white/20">
                        {(message.responseTime / 1000).toFixed(1)}s
                    </div>
                )}
            </div>
        </motion.div>
    );
}

/* ── Typing Indicator ───────────────────────────────────── */

function TypingIndicator() {
    return (
        <motion.div
            className="flex items-start gap-3"
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
        >
            <div className="w-8 h-8 rounded-full bg-white/[0.06] border border-white/[0.08] flex items-center justify-center flex-shrink-0 shadow-lg overflow-hidden p-0.5">
                <img src="/assets/images/mits-logo (1).png" alt="Zen AI" className="w-full h-full object-contain" />
            </div>
            <div className="backdrop-blur-md bg-white/[0.04] border border-white/[0.06] rounded-2xl rounded-tl-md px-5 py-3">
                <div className="flex items-center gap-2">
                    <span className="text-sm text-white/50">Thinking</span>
                    <div className="flex items-center ml-1">
                        {[1, 2, 3].map((dot) => (
                            <motion.div
                                key={dot}
                                className="w-1.5 h-1.5 bg-blue-400 rounded-full mx-0.5"
                                initial={{ opacity: 0.3 }}
                                animate={{
                                    opacity: [0.3, 0.9, 0.3],
                                    scale: [0.85, 1.1, 0.85],
                                }}
                                transition={{
                                    duration: 1.2,
                                    repeat: Infinity,
                                    delay: dot * 0.15,
                                    ease: "easeInOut",
                                }}
                                style={{
                                    boxShadow:
                                        "0 0 6px rgba(96, 165, 250, 0.4)",
                                }}
                            />
                        ))}
                    </div>
                </div>
            </div>
        </motion.div>
    );
}
