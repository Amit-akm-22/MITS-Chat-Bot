"use client";

import React, { useState, useEffect } from "react";
import { createPortal } from "react-dom";
import {
  X, MessageSquare, Trash2, Plus, Clock, Sparkles,
  GraduationCap, ChevronRight, Pencil, Check, Loader2, AlertCircle
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { StudentUser } from "./StudentAuthModal";

export interface SavedMessage {
  id: string;
  role: "user" | "bot";
  content: string;
  isStreaming?: boolean;
  question?: string;
  suggested_followups?: string[];
}

export interface SavedConversation {
  id: string;
  title: string;
  createdAt: number;
  updatedAt: number;
  messageCount?: number;
  messages: SavedMessage[];
  studentEmail?: string;
  synced?: boolean;
}

interface ChatHistoryDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  activeSessionId: string;
  studentUser: StudentUser | null;
  savedConversations: SavedConversation[];
  onSelectConversation: (conv: SavedConversation) => void;
  onNewChat: () => void;
  onDeleteConversation: (id: string, e: React.MouseEvent) => void;
  onRenameConversation?: (id: string, newTitle: string) => Promise<void> | void;
  onClearAll: () => void;
  onOpenAuth: () => void;
  isBackendSynced?: boolean;
  isLoading?: boolean;
  error?: string | null;
}

function formatRelativeTime(timestamp: number): string {
  const diffSec = Math.floor((Date.now() - timestamp) / 1000);
  if (diffSec < 60) return "Just now";
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHours = Math.floor(diffMin / 60);
  if (diffHours < 24) return `${diffHours}h ago`;
  const diffDays = Math.floor(diffHours / 24);
  if (diffDays === 1) return "Yesterday";
  if (diffDays < 7) return `${diffDays}d ago`;
  const date = new Date(timestamp);
  return date.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export function ChatHistoryDrawer({
  isOpen,
  onClose,
  activeSessionId,
  studentUser,
  savedConversations,
  onSelectConversation,
  onNewChat,
  onDeleteConversation,
  onRenameConversation,
  onClearAll,
  onOpenAuth,
  isBackendSynced = false,
  isLoading = false,
  error = null,
}: ChatHistoryDrawerProps) {
  const [mounted, setMounted] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftTitle, setDraftTitle] = useState<string>("");

  useEffect(() => {
    setMounted(true);
  }, []);

  // Handle escape key
  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!mounted) return null;

  const content = (
    <AnimatePresence>
      {isOpen && (
        <motion.div
          key="history-backdrop"
          className="fixed inset-0 z-[9999] bg-black/70 backdrop-blur-sm flex justify-end"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2 }}
          onClick={onClose}
        >
          <motion.div
            className="w-[90vw] sm:w-full max-w-md h-full bg-[#0c0d16] border-l border-white/10 shadow-2xl flex flex-col"
            initial={{ x: "100%" }}
            animate={{ x: 0 }}
            exit={{ x: "100%" }}
            transition={{ type: "spring", damping: 26, stiffness: 260 }}
            onClick={(e) => e.stopPropagation()}
          >
        {/* Drawer Header */}
        <div className="flex items-center justify-between px-4 py-3.5 sm:px-5 sm:py-4 border-b border-white/10 bg-white/[0.02]">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-violet-600/20 border border-violet-500/30 flex items-center justify-center">
              <Clock className="w-4 h-4 text-violet-300" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-white tracking-tight">Chat History</h2>
              <p className="text-[11px] text-white/50">
                {savedConversations.length} saved session{savedConversations.length === 1 ? "" : "s"}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                onNewChat();
                onClose();
              }}
              className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-violet-600/20 hover:bg-violet-600/30 border border-violet-500/30 text-violet-300 text-xs font-medium transition-colors"
              title="Start a fresh chat"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>New Chat</span>
            </button>
            <button
              type="button"
              onClick={onClose}
              className="w-8 h-8 rounded-lg flex items-center justify-center text-white/50 hover:text-white hover:bg-white/10 transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* User Sync Status Banner */}
        <div className="p-4 border-b border-white/5 bg-white/[0.01]">
          {studentUser ? (
            <div className="flex items-center justify-between p-3 rounded-xl bg-violet-600/[0.08] border border-violet-500/20 text-xs">
              <div className="flex items-center gap-2.5 min-w-0">
                {studentUser.picture ? (
                  <img
                    src={studentUser.picture}
                    alt={studentUser.name}
                    className="w-8 h-8 rounded-full border border-violet-400/40 object-cover"
                  />
                ) : (
                  <div className="w-8 h-8 rounded-full bg-violet-500/30 border border-violet-400/30 flex items-center justify-center text-xs font-bold text-white">
                    {studentUser.name?.charAt(0).toUpperCase() || "S"}
                  </div>
                )}
                <div className="truncate">
                  <div className="font-semibold text-white truncate flex items-center gap-1.5">
                    {studentUser.name}
                    {studentUser.is_mits_student && (
                      <span className="text-[9px] px-1.5 py-0.2 rounded bg-violet-500/30 text-violet-200 border border-violet-400/30">
                        MITS
                      </span>
                    )}
                  </div>
                  <div className="text-[10px] text-white/40 truncate">{studentUser.email}</div>
                </div>
              </div>
              {isLoading ? (
                <span className="text-[10px] text-white/50 font-medium shrink-0 ml-2 flex items-center gap-1">
                  <Loader2 className="w-3 h-3 animate-spin" /> Syncing
                </span>
              ) : isBackendSynced ? (
                <span className="text-[10px] text-emerald-400 font-medium shrink-0 ml-2">● Synced</span>
              ) : (
                <span className="text-[10px] text-amber-400 font-medium shrink-0 ml-2">● Offline</span>
              )}
            </div>
          ) : (
            <div className="p-3 rounded-xl bg-white/[0.03] border border-white/10 text-xs">
              <div className="flex items-start justify-between gap-2">
                <div className="space-y-1">
                  <div className="font-medium text-white/90 flex items-center gap-1.5 text-xs">
                    <Sparkles className="w-3.5 h-3.5 text-violet-400" />
                    Guest Chatting Mode
                  </div>
                  <p className="text-[11px] text-white/55 leading-relaxed">
                    Conversations are stored on this device. Sign in with Google to sync and keep your history across sessions!
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => {
                  onClose();
                  onOpenAuth();
                }}
                className="mt-2.5 w-full py-1.5 px-3 rounded-lg bg-violet-600/30 hover:bg-violet-600/40 border border-violet-500/40 text-violet-200 text-xs font-medium flex items-center justify-center gap-1.5 transition-colors"
              >
                <GraduationCap className="w-3.5 h-3.5" />
                <span>Sign In to Sync History</span>
              </button>
            </div>
          )}
        </div>

        {/* Conversations List */}
        <div className="flex-1 overflow-y-auto p-4 space-y-2 custom-scrollbar">
          {error && (
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-[11px] text-rose-300 flex items-center gap-2 mb-2">
              <AlertCircle className="w-3.5 h-3.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}
          {isLoading && savedConversations.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center p-6 text-white/50 space-y-2">
              <Loader2 className="w-6 h-6 animate-spin text-violet-400" />
              <p className="text-xs">Loading conversations...</p>
            </div>
          ) : savedConversations.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center p-6 text-white/40 space-y-3">
              <div className="w-12 h-12 rounded-2xl bg-white/[0.03] border border-white/10 flex items-center justify-center">
                <MessageSquare className="w-6 h-6 text-white/30" />
              </div>
              <div>
                <p className="text-sm font-semibold text-white/70">No conversations yet</p>
                <p className="text-xs text-white/40 mt-1 max-w-[220px]">
                  Ask questions about MITS courses, admissions, or placements and your sessions will appear here.
                </p>
              </div>
            </div>
          ) : (
            savedConversations.map((conv) => {
              const isActive = conv.id === activeSessionId;
              const msgCount =
                typeof conv.messageCount === "number" ? conv.messageCount : conv.messages.length;
              const isEditing = editingId === conv.id;
              return (
                <div
                  key={conv.id}
                  onClick={() => {
                    if (isEditing) return;
                    onSelectConversation(conv);
                    onClose();
                  }}
                  className={`group relative p-3 rounded-xl border transition-all cursor-pointer flex items-start justify-between gap-3 ${
                    isActive
                      ? "bg-violet-600/15 border-violet-500/40 shadow-md shadow-violet-950/20"
                      : "bg-white/[0.02] hover:bg-white/[0.05] border-white/10 hover:border-white/20"
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 mb-1">
                      {isActive && (
                        <span className="w-2 h-2 rounded-full bg-violet-400 shrink-0 shadow-sm shadow-violet-400" />
                      )}
                      {isEditing ? (
                        <input
                          type="text"
                          value={draftTitle}
                          onChange={(e) => setDraftTitle(e.target.value)}
                          onClick={(e) => e.stopPropagation()}
                          onKeyDown={async (e) => {
                            e.stopPropagation();
                            if (e.key === "Enter" && draftTitle.trim()) {
                              await onRenameConversation?.(conv.id, draftTitle.trim());
                              setEditingId(null);
                            } else if (e.key === "Escape") {
                              setEditingId(null);
                            }
                          }}
                          autoFocus
                          className="w-full bg-black/50 border border-violet-500/50 rounded px-1.5 py-0.5 text-xs text-white focus:outline-none"
                        />
                      ) : (
                        <h4
                          className={`text-xs font-semibold truncate ${
                            isActive ? "text-violet-200" : "text-white/90 group-hover:text-white"
                          }`}
                        >
                          {conv.title || "Conversation"}
                        </h4>
                      )}
                    </div>

                    <div className="flex items-center gap-2 text-[10px] text-white/40">
                      <span>{formatRelativeTime(conv.updatedAt)}</span>
                      <span>•</span>
                      <span>
                        {msgCount} message{msgCount === 1 ? "" : "s"}
                      </span>
                      {conv.studentEmail && (
                        <>
                          <span>•</span>
                          <span className="truncate max-w-[100px] text-violet-400/70">
                            {conv.studentEmail.split("@")[0]}
                          </span>
                        </>
                      )}
                    </div>
                  </div>

                  <div className="flex items-center gap-1 opacity-100 sm:opacity-0 sm:group-hover:opacity-100 transition-opacity shrink-0">
                    {isEditing ? (
                      <button
                        type="button"
                        onClick={async (e) => {
                          e.stopPropagation();
                          if (draftTitle.trim()) {
                            await onRenameConversation?.(conv.id, draftTitle.trim());
                          }
                          setEditingId(null);
                        }}
                        className="p-1.5 rounded-lg text-emerald-400 hover:bg-emerald-500/10 transition-colors"
                        title="Save title"
                      >
                        <Check className="w-3.5 h-3.5" />
                      </button>
                    ) : (
                      onRenameConversation && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setEditingId(conv.id);
                            setDraftTitle(conv.title || "New Conversation");
                          }}
                          className="p-1.5 rounded-lg text-white/40 hover:text-violet-300 hover:bg-violet-500/10 transition-colors"
                          title="Rename conversation"
                        >
                          <Pencil className="w-3.5 h-3.5" />
                        </button>
                      )
                    )}
                    <button
                      type="button"
                      onClick={(e) => onDeleteConversation(conv.id, e)}
                      className="p-1.5 rounded-lg text-white/40 hover:text-rose-400 hover:bg-rose-500/10 transition-colors"
                      title="Delete conversation"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                    <ChevronRight className="w-4 h-4 text-white/30" />
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Drawer Footer */}
        {savedConversations.length > 0 && (
          <div className="px-5 py-3.5 border-t border-white/10 bg-white/[0.02] flex items-center justify-between">
            <span className="text-[11px] text-white/40">
              {isBackendSynced ? "Synced with backend PostgreSQL" : "Saved in browser fallback"}
            </span>
            <button
              type="button"
              onClick={onClearAll}
              className="text-xs text-rose-400/80 hover:text-rose-300 hover:underline flex items-center gap-1 transition-colors"
            >
              <Trash2 className="w-3 h-3" />
              <span>Clear History</span>
            </button>
          </div>
        )}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );

  return createPortal(content, document.body);
}
