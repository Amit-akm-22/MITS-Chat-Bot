"use client";

import { useState, useRef, useEffect, useCallback } from "react";
import { Send, User, Bot, Loader2, Command, MonitorIcon, Sparkles, ShieldCheck, Code, Mic, MicOff, Volume2, VolumeX } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { FeedbackPanel } from "./FeedbackPanel";
import { getApiUrl } from "@/lib/api-config";
import { cn } from "@/lib/utils";
import { motion, AnimatePresence } from "framer-motion";
import * as React from "react";

// --- From AnimatedAIChat ---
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

interface TextareaProps
  extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
  containerClassName?: string;
  showRing?: boolean;
}

const Textarea = React.forwardRef<HTMLTextAreaElement, TextareaProps>(
  ({ className, containerClassName, showRing = true, ...props }, ref) => {
    const [isFocused, setIsFocused] = React.useState(false);

    return (
      <div className={cn(
        "relative",
        containerClassName
      )}>
        <textarea
          className={cn(
            "flex min-h-[80px] w-full rounded-md border border-input bg-background px-3 py-2 text-sm",
            "transition-all duration-200 ease-in-out",
            "placeholder:text-muted-foreground",
            "disabled:cursor-not-allowed disabled:opacity-50",
            showRing ? "focus-visible:outline-none focus-visible:ring-0 focus-visible:ring-offset-0" : "",
            className
          )}
          ref={ref}
          onFocus={() => setIsFocused(true)}
          onBlur={() => setIsFocused(false)}
          {...props}
        />

        {showRing && isFocused && (
          <motion.span
            className="absolute inset-0 rounded-md pointer-events-none ring-2 ring-offset-0 ring-violet-500/30"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2 }}
          />
        )}
      </div>
    )
  }
)
Textarea.displayName = "Textarea"

function TypingDots() {
  return (
    <div className="flex items-center ml-1">
      {[1, 2, 3].map((dot) => (
        <motion.div
          key={dot}
          className="w-1.5 h-1.5 bg-white/90 rounded-full mx-0.5"
          initial={{ opacity: 0.3 }}
          animate={{
            opacity: [0.3, 0.9, 0.3],
            scale: [0.85, 1.1, 0.85]
          }}
          transition={{
            duration: 1.2,
            repeat: Infinity,
            delay: dot * 0.15,
            ease: "easeInOut",
          }}
          style={{
            boxShadow: "0 0 4px rgba(255, 255, 255, 0.3)"
          }}
        />
      ))}
    </div>
  );
}

// --- MITS Logic ---

interface Message {
  id: string;
  role: "user" | "bot";
  content: string;
  isStreaming?: boolean;
  question?: string;
  suggested_followups?: string[];
}

const generateUUID = () => {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return crypto.randomUUID();
  }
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

export function ChatComponent() {
  // MITS State
  const [messages, setMessages] = useState<Message[]>([]); // Start empty to show landing
  const [sessionId] = useState(() => generateUUID());
  const messagesEndRef = useRef<HTMLDivElement>(null);

  // AnimatedAIChat State
  const [value, setValue] = useState("");
  const [isTyping, setIsTyping] = useState(false);
  const [activeSuggestion, setActiveSuggestion] = useState<number>(-1);
  const [showCommandPalette, setShowCommandPalette] = useState(false);
  const [mousePosition, setMousePosition] = useState({ x: 0, y: 0 });
  const [inputFocused, setInputFocused] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [speechSynthesisActive, setSpeechSynthesisActive] = useState(false);
  const recognitionRef = useRef<any>(null);
  const synthRef = useRef<SpeechSynthesis | null>(null);

  useEffect(() => {
    if (typeof window !== 'undefined') {
      const SpeechRecognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
      if (SpeechRecognition) {
        recognitionRef.current = new SpeechRecognition();
        recognitionRef.current.continuous = true;
        recognitionRef.current.interimResults = false;
        
        recognitionRef.current.onresult = (event: any) => {
          let transcript = '';
          for (let i = event.resultIndex; i < event.results.length; i++) {
            if (event.results[i].isFinal) {
              transcript += event.results[i][0].transcript;
            }
          }
          if (transcript) {
            setValue((prev) => prev + (prev && !prev.endsWith(' ') ? ' ' : '') + transcript);
          }
        };

        recognitionRef.current.onerror = () => setIsListening(false);
        recognitionRef.current.onend = () => setIsListening(false);
      }
      synthRef.current = window.speechSynthesis;
    }
    return () => {
      if (recognitionRef.current) recognitionRef.current.stop();
      if (synthRef.current) synthRef.current.cancel();
    };
  }, []);

  const toggleVoiceInput = () => {
    if (!recognitionRef.current) return;
    if (isListening) {
      recognitionRef.current.stop();
    } else {
      recognitionRef.current.start();
      setIsListening(true);
    }
  };

  const speakText = (text: string) => {
    if (!synthRef.current || !speechSynthesisActive) return;
    synthRef.current.cancel();
    // remove markdown characters for reading
    const cleanText = text.replace(/[*_#`]/g, '').trim();
    if (!cleanText) return;
    
    const utterance = new SpeechSynthesisUtterance(cleanText);
    
    // Try to find a free Indian English voice (e.g., 'en-IN' or 'India' in the name)
    const voices = synthRef.current.getVoices();
    const indianVoice = voices.find(v => v.lang === 'en-IN' || v.lang.includes('IN') || v.name.includes('India'));
    if (indianVoice) {
      utterance.voice = indianVoice;
    }
    
    utterance.onstart = () => setIsSpeaking(true);
    utterance.onend = () => setIsSpeaking(false);
    synthRef.current.speak(utterance);
  };

  const toggleSpeechSynthesis = () => {
    if (speechSynthesisActive && synthRef.current) {
      synthRef.current.cancel();
      setIsSpeaking(false);
    }
    setSpeechSynthesisActive(!speechSynthesisActive);
  };
  const commandPaletteRef = useRef<HTMLDivElement>(null);
  const { textareaRef, adjustHeight } = useAutoResizeTextarea({
    minHeight: 60,
    maxHeight: 200,
  });

  const commandSuggestions: CommandSuggestion[] = [
    { icon: <MonitorIcon className="w-4 h-4" />, label: "Admissions", description: "Ask about admissions", prefix: "/admissions" },
    { icon: <Sparkles className="w-4 h-4" />, label: "Placements", description: "Ask about placements", prefix: "/placements" },
  ];

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  useEffect(() => {
    if (value.startsWith('/') && !value.includes(' ')) {
      setShowCommandPalette(true);
      const matchingSuggestionIndex = commandSuggestions.findIndex((cmd) => cmd.prefix.startsWith(value));
      if (matchingSuggestionIndex >= 0) setActiveSuggestion(matchingSuggestionIndex);
      else setActiveSuggestion(-1);
    } else {
      setShowCommandPalette(false);
    }
  }, [value]);

  useEffect(() => {
    const handleMouseMove = (e: MouseEvent) => setMousePosition({ x: e.clientX, y: e.clientY });
    window.addEventListener('mousemove', handleMouseMove);
    return () => window.removeEventListener('mousemove', handleMouseMove);
  }, []);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      const target = event.target as Node;
      const commandButton = document.querySelector('[data-command-button]');
      if (commandPaletteRef.current && !commandPaletteRef.current.contains(target) && !commandButton?.contains(target)) {
        setShowCommandPalette(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (showCommandPalette) {
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        setActiveSuggestion(prev => prev < commandSuggestions.length - 1 ? prev + 1 : 0);
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        setActiveSuggestion(prev => prev > 0 ? prev - 1 : commandSuggestions.length - 1);
      } else if (e.key === 'Tab' || e.key === 'Enter') {
        e.preventDefault();
        if (activeSuggestion >= 0) {
          const selectedCommand = commandSuggestions[activeSuggestion];
          setValue(selectedCommand.prefix + ' ');
          setShowCommandPalette(false);
        }
      } else if (e.key === 'Escape') {
        e.preventDefault();
        setShowCommandPalette(false);
      }
    } else if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (value.trim()) handleSendMessage();
    }
  };

  const selectCommandSuggestion = (index: number) => {
    const selectedCommand = commandSuggestions[index];
    setValue(selectedCommand.prefix + ' ');
    setShowCommandPalette(false);
  };

  const handleSendMessage = async (overrideValue?: string | React.MouseEvent) => {
    const textToSend = typeof overrideValue === "string" ? overrideValue : value;
    if (!textToSend.trim() || isTyping) return;

    const userMsg: Message = { id: generateUUID(), role: "user", content: textToSend };
    setMessages((prev) => [...prev, userMsg]);

    const userContent = textToSend;
    setValue("");
    adjustHeight(true);
    setIsTyping(true);

    const botMsgId = generateUUID();
    setMessages((prev) => [...prev, { id: botMsgId, role: "bot", content: "", isStreaming: true, question: userContent }]);

    try {
      const res = await fetch(getApiUrl("/chat/stream"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: userContent, session_id: sessionId }),
      });

      if (!res.body) throw new Error("No response body");
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let fullContent = "";
      let rawBuffer = ""; // accumulate raw tokens to detect & strip JSON envelope

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        const chunk = decoder.decode(value, { stream: true });
        const lines = chunk.split("\n");

        for (const line of lines) {
          if (line.startsWith("data: ")) {
            const data = line.slice(6);
            if (data.trim() === "[DONE]") {
              // Final cleanup: if the accumulated content contains JSON artifacts, parse it
              const cleaned = cleanStreamedResponse(fullContent);
              if (cleaned !== fullContent) {
                fullContent = cleaned;
                setMessages((prev) => prev.map((msg) =>
                  msg.id === botMsgId ? { ...msg, content: fullContent } : msg
                ));
              }
            
              // Speak the final content if active
              const finalParsed = cleanStreamedResponse(fullContent);
              if (speechSynthesisActive && finalParsed) {
                 speakText(finalParsed);
              }
              continue;
            }
            // Unescape \n back to real newlines
            const token = data.replace(/\\n/g, "\n");
            rawBuffer += token;
            fullContent += token;

            // Progressive JSON cleanup — if we detect JSON envelope building up, clean it
            const displayContent = cleanStreamedResponse(fullContent);
            setMessages((prev) => prev.map((msg) =>
              msg.id === botMsgId ? { ...msg, content: displayContent } : msg
            ));
          }
        }
      }

      // Final parse on completion
      let finalContent = fullContent;
      let followups: string[] = [];
      try {
        const parsed = JSON.parse(fullContent);
        if (parsed.answer) finalContent = parsed.answer;
        if (parsed.suggested_followups && Array.isArray(parsed.suggested_followups)) {
          followups = parsed.suggested_followups;
        }
      } catch (e) {
        finalContent = cleanStreamedResponse(fullContent);
      }

      setMessages((prev) => prev.map((msg) =>
        msg.id === botMsgId ? { 
          ...msg, 
          content: finalContent || fullContent, 
          isStreaming: false,
          suggested_followups: followups.length > 0 ? followups : undefined
        } : msg
      ));
    } catch (err) {
      console.error(err);
      setMessages((prev) => prev.map((msg) =>
        msg.id === botMsgId ? { ...msg, content: "Sorry, I encountered an error connecting to the server. Please try again.", isStreaming: false } : msg
      ));
    } finally {
      setIsTyping(false);
    }
  };

  /**
   * Clean streamed response: extract answer from JSON envelope if present,
   * strip <think> blocks, and remove code fences.
   */
  function cleanStreamedResponse(raw: string): string {
    if (!raw) return raw;

    // Remove <think>...</think> blocks (Qwen chain-of-thought)
    let cleaned = raw.replace(/<think>[\s\S]*?<\/think>/gi, "").trim();

    // Strip markdown code fences
    cleaned = cleaned.replace(/^```(?:json)?\s*/gm, "").replace(/```\s*$/gm, "").trim();

    // If the content looks like a JSON envelope, extract just the answer field
    if (cleaned.includes('"answer"') || cleaned.startsWith("{")) {
      const answerMatch = cleaned.match(/"answer"\s*:\s*"([\s\S]*?)(?<!\\)"[\s,}]/);
      if (answerMatch) {
        return answerMatch[1]
          .replace(/\\n/g, "\n")
          .replace(/\\"/g, '"')
          .replace(/\\'/g, "'")
          .trim();
      }
      // Partial JSON — if we have "answer": but no closing quote yet, strip the prefix
      const partialMatch = cleaned.match(/"answer"\s*:\s*"([\s\S]*)/);
      if (partialMatch) {
        return partialMatch[1]
          .replace(/\\n/g, "\n")
          .replace(/\\"/g, '"')
          .trim();
      }
      // If it starts with { but no answer field yet — hide it (still loading structure)
      if (cleaned.startsWith("{") && !cleaned.includes('"answer"')) {
        return "";
      }
    }

    return cleaned;
  }


  return (
    <div className="min-h-screen flex flex-col w-full bg-[#0A0A0B] text-white relative overflow-hidden lab-bg">
      <div className="absolute inset-0 w-full h-full overflow-hidden pointer-events-none">
        <div className="absolute top-0 left-1/4 w-96 h-96 bg-violet-500/10 rounded-full mix-blend-normal filter blur-[128px] animate-pulse" />
        <div className="absolute bottom-0 right-1/4 w-96 h-96 bg-indigo-500/10 rounded-full mix-blend-normal filter blur-[128px] animate-pulse delay-700" />
        <div className="absolute top-1/4 right-1/3 w-64 h-64 bg-fuchsia-500/10 rounded-full mix-blend-normal filter blur-[96px] animate-pulse delay-1000" />
      </div>

      <div className="w-full max-w-4xl mx-auto relative z-10 flex flex-col h-full pt-12 pb-6 px-4 sm:px-6">

        {/* Chat History */}
        <div className="flex-1 overflow-y-auto space-y-6 mb-6 scrollbar-hide">
          {messages.length === 0 ? (
            <motion.div
              className="flex flex-col items-center justify-center h-full space-y-12"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.6, ease: "easeOut" }}
            >
              <div className="text-center space-y-3">
                <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2, duration: 0.5 }} className="inline-block">
                  <h1 className="text-3xl font-medium tracking-tight bg-clip-text text-transparent bg-gradient-to-r from-white/90 to-white/40 pb-1">
                    How can I help you today? ✨
                  </h1>
                  <motion.div className="h-px bg-gradient-to-r from-transparent via-white/20 to-transparent" initial={{ width: 0, opacity: 0 }} animate={{ width: "100%", opacity: 1 }} transition={{ delay: 0.5, duration: 0.8 }} />
                </motion.div>
                <motion.p className="text-sm text-white/40" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.3 }}>
                  Type a command or ask a question about MITS
                </motion.p>
              </div>

              <div className="flex flex-wrap items-center justify-center gap-2">
                {commandSuggestions.map((suggestion, index) => (
                  <motion.button
                    key={suggestion.prefix}
                    onClick={() => selectCommandSuggestion(index)}
                    className="flex items-center gap-2 px-3 py-2 bg-white/[0.02] hover:bg-white/[0.05] rounded-lg text-sm text-white/60 hover:text-white/90 transition-all relative group"
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: index * 0.1 }}
                  >
                    {suggestion.icon}
                    <span>{suggestion.label}</span>
                  </motion.button>
                ))}
              </div>
            </motion.div>
          ) : (
            <div className="space-y-6 pb-20 pt-8">
              {messages.map((msg) => (
                <motion.div
                  initial={{ opacity: 0, y: 10 }}
                  animate={{ opacity: 1, y: 0 }}
                  key={msg.id}
                  className={`flex flex-col ${msg.role === "user" ? "items-end" : "items-start"}`}
                >
                  <div className={`flex gap-3 max-w-[85%] ${msg.role === "user" ? "flex-row-reverse" : "flex-row"}`}>
                    <div className={`flex-shrink-0 w-8 h-8 rounded-full flex items-center justify-center shadow-sm ${msg.role === "user" ? "bg-violet-600 text-white" : "bg-white/10 border border-white/5 text-violet-400"}`}>
                      {msg.role === "user" ? <User className="w-5 h-5" /> : <Bot className="w-5 h-5" />}
                    </div>
                    <div className={`flex flex-col gap-1 ${msg.role === "user" ? "items-end" : "items-start"}`}>
                      <div className={`px-5 py-3.5 rounded-2xl shadow-sm ${msg.role === "user" ? "bg-violet-600 text-white rounded-tr-sm" : "bg-white/[0.03] backdrop-blur-md border border-white/[0.05] text-white/90 rounded-tl-sm prose prose-sm prose-invert max-w-none"}`}>
                        {msg.isStreaming && !msg.content ? (
                          <div className="flex items-center gap-2 text-white/40">
                            <TypingDots />
                          </div>
                        ) : msg.role === "bot" ? (
                          <ReactMarkdown remarkPlugins={[remarkGfm]}>
                            {(() => {
                              try {
                                const parsed = JSON.parse(msg.content);
                                return parsed.answer || msg.content;
                              } catch (e) {
                                return msg.content;
                              }
                            })()}
                          </ReactMarkdown>
                        ) : (
                          msg.content
                        )}
                      </div>
                      {msg.role === "bot" && !msg.isStreaming && msg.question && (
                        <div className="w-full mt-2 bg-white/[0.02] rounded-xl border border-white/[0.05] p-3 text-white/80">
                          <FeedbackPanel chatId={sessionId} />
                        </div>
                      )}
                      {msg.role === "bot" && !msg.isStreaming && msg.suggested_followups && msg.suggested_followups.length > 0 && (
                        <div className="mt-2 flex flex-col gap-2 w-full">
                          <span className="text-xs text-white/50 uppercase tracking-widest font-semibold px-1">Suggested Follow-ups</span>
                          <div className="flex flex-wrap gap-2">
                            {msg.suggested_followups.map((followup, idx) => (
                              <button
                                key={idx}
                                onClick={() => {
                                  handleSendMessage(followup);
                                }}
                                className="text-xs text-left px-3 py-2 rounded-lg bg-white/5 hover:bg-white/10 border border-white/10 text-violet-200 hover:text-white transition-all shadow-sm flex items-center justify-between"
                              >
                                {followup}
                              </button>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                </motion.div>
              ))}
              <div ref={messagesEndRef} />
            </div>
          )}
        </div>

        {/* Input Area */}
        <motion.div
          className="relative backdrop-blur-2xl bg-white/[0.02] rounded-2xl border border-white/[0.05] shadow-2xl shrink-0"
          initial={{ scale: 0.98, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          transition={{ delay: 0.1 }}
        >
          <AnimatePresence>
            {showCommandPalette && (
              <motion.div
                ref={commandPaletteRef}
                className="absolute left-4 right-4 bottom-full mb-2 backdrop-blur-xl bg-black/90 rounded-lg z-50 shadow-lg border border-white/10 overflow-hidden"
                initial={{ opacity: 0, y: 5 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: 5 }}
                transition={{ duration: 0.15 }}
              >
                <div className="py-1 bg-black/95">
                  {commandSuggestions.map((suggestion, index) => (
                    <motion.div
                      key={suggestion.prefix}
                      className={cn(
                        "flex items-center gap-2 px-3 py-2 text-xs transition-colors cursor-pointer",
                        activeSuggestion === index ? "bg-white/10 text-white" : "text-white/70 hover:bg-white/5"
                      )}
                      onClick={() => selectCommandSuggestion(index)}
                      initial={{ opacity: 0 }}
                      animate={{ opacity: 1 }}
                      transition={{ delay: index * 0.03 }}
                    >
                      <div className="w-5 h-5 flex items-center justify-center text-white/60">{suggestion.icon}</div>
                      <div className="font-medium">{suggestion.label}</div>
                      <div className="text-white/40 text-xs ml-1">{suggestion.prefix}</div>
                    </motion.div>
                  ))}
                </div>
              </motion.div>
            )}
          </AnimatePresence>

          <div className="p-4">
            <Textarea
              ref={textareaRef}
              value={value}
              onChange={(e) => { setValue(e.target.value); adjustHeight(); }}
              onKeyDown={handleKeyDown}
              onFocus={() => setInputFocused(true)}
              onBlur={() => setInputFocused(false)}
              placeholder="Ask about MITS admissions, placements, or courses..."
              containerClassName="w-full"
              className={cn("w-full px-4 py-3 resize-none bg-transparent border-none text-white/90 text-sm focus:outline-none placeholder:text-white/20 min-h-[60px]")}
              style={{ overflow: "hidden" }}
              showRing={false}
            />
          </div>

          <div className="p-4 border-t border-white/[0.05] flex items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <motion.button
                type="button"
                data-command-button
                onClick={(e) => { e.stopPropagation(); setShowCommandPalette(prev => !prev); }}
                whileTap={{ scale: 0.94 }}
                className={cn("p-2 text-white/40 hover:text-white/90 rounded-lg transition-colors relative group", showCommandPalette && "bg-white/10 text-white/90")}
                title="Command Palette"
              >
                <Command className="w-4 h-4" />
                <motion.span className="absolute inset-0 bg-white/[0.05] rounded-lg opacity-0 group-hover:opacity-100 transition-opacity" />
              </motion.button>
              
              <motion.button
                type="button"
                onClick={toggleVoiceInput}
                whileTap={{ scale: 0.94 }}
                className={cn("p-2 rounded-lg transition-colors relative group", isListening ? "bg-red-500/20 text-red-500" : "text-white/40 hover:text-white/90")}
                title={isListening ? "Stop Voice Input" : "Start Voice Input"}
              >
                {isListening ? <Mic className="w-4 h-4" /> : <MicOff className="w-4 h-4" />}
                <motion.span className="absolute inset-0 bg-white/[0.05] rounded-lg opacity-0 group-hover:opacity-100 transition-opacity" />
              </motion.button>

              <motion.button
                type="button"
                onClick={toggleSpeechSynthesis}
                whileTap={{ scale: 0.94 }}
                className={cn("p-2 rounded-lg transition-colors relative group", speechSynthesisActive ? "bg-indigo-500/20 text-indigo-400" : "text-white/40 hover:text-white/90")}
                title={speechSynthesisActive ? "Disable Voice Output" : "Enable Voice Output"}
              >
                {speechSynthesisActive ? <Volume2 className={cn("w-4 h-4", isSpeaking && "animate-pulse")} /> : <VolumeX className="w-4 h-4" />}
                <motion.span className="absolute inset-0 bg-white/[0.05] rounded-lg opacity-0 group-hover:opacity-100 transition-opacity" />
              </motion.button>
            </div>

            <motion.button
              type="button"
              onClick={handleSendMessage}
              whileHover={{ scale: 1.01 }}
              whileTap={{ scale: 0.98 }}
              disabled={isTyping || !value.trim()}
              className={cn(
                "px-4 py-2 rounded-lg text-sm font-medium transition-all flex items-center gap-2",
                value.trim() && !isTyping ? "bg-white text-[#0A0A0B] shadow-lg shadow-white/10" : "bg-white/[0.05] text-white/40"
              )}
            >
              {isTyping ? <Loader2 className="w-4 h-4 animate-[spin_2s_linear_infinite] text-slate-800" /> : <Send className="w-4 h-4 text-slate-800" />}
              <span className="text-slate-800">Send</span>
            </motion.button>
          </div>
        </motion.div>

        <div className="flex flex-col items-center mt-4 pb-2 gap-2">
          <p className="text-center text-[11px] text-white/30">
            MITs Copilot can make mistakes. Always verify important deadlines on the official website.
          </p>
          <div className="flex items-center gap-4">
            <a href="/developer" className="text-[11px] text-white/30 hover:text-white/80 transition-colors flex items-center gap-1.5 font-medium">
              <Code className="w-3.5 h-3.5" />
              Made by Ayan Ahmed Khan
            </a>
            <span className="text-white/10 text-[10px]">•</span>

          </div>
        </div>

      </div>

      {inputFocused && (
        <motion.div
          className="fixed w-[50rem] h-[50rem] rounded-full pointer-events-none z-0 opacity-[0.02] bg-gradient-to-r from-violet-500 via-fuchsia-500 to-indigo-500 blur-[96px]"
          animate={{ x: mousePosition.x - 400, y: mousePosition.y - 400 }}
          transition={{ type: "spring", damping: 25, stiffness: 150, mass: 0.5 }}
        />
      )}
    </div>
  );
}
