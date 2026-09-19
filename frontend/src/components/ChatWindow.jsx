import React, { useState, useRef, useEffect } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

/* ─────────────────────────────────────────────────────────
 *  Typing indicator (three bouncing dots)
 * ───────────────────────────────────────────────────────── */
function TypingIndicator() {
  return (
    <div className="flex items-start gap-3 animate-fade-in">
      <div className="w-8 h-8 rounded-full bg-gradient-to-br from-mits-500 to-accent-500 flex items-center justify-center flex-shrink-0 shadow-lg">
        <span className="text-white text-xs font-bold">AI</span>
      </div>
      <div className="glass rounded-2xl rounded-tl-md px-5 py-3">
        <div className="flex gap-1.5">
          <span className="w-2 h-2 rounded-full bg-blue-400 animate-pulse-dot" style={{ animationDelay: '0s' }} />
          <span className="w-2 h-2 rounded-full bg-blue-400 animate-pulse-dot" style={{ animationDelay: '0.2s' }} />
          <span className="w-2 h-2 rounded-full bg-blue-400 animate-pulse-dot" style={{ animationDelay: '0.4s' }} />
        </div>
      </div>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────
 *  Citation card
 * ───────────────────────────────────────────────────────── */
function CitationCard({ citation, index }) {
  return (
    <a
      href={citation.url || '#'}
      target={citation.url ? '_blank' : undefined}
      rel="noopener noreferrer"
      className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg glass text-xs text-blue-300
                 hover:bg-white/10 transition-all duration-200 group"
    >
      <span className="w-5 h-5 rounded-full bg-blue-500/20 text-blue-400 flex items-center justify-center text-[10px] font-bold">
        {index + 1}
      </span>
      <span className="truncate max-w-[200px] group-hover:text-blue-200 transition-colors">
        {citation.title}
      </span>
      {citation.url && (
        <svg className="w-3 h-3 text-blue-400/60" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14" />
        </svg>
      )}
    </a>
  )
}

/* ─────────────────────────────────────────────────────────
 *  Single message bubble
 * ───────────────────────────────────────────────────────── */
function MessageBubble({ message }) {
  const isUser = message.role === 'user'

  return (
    <div className={`flex items-start gap-3 animate-slide-up ${isUser ? 'flex-row-reverse' : ''}`}>
      {/* Avatar */}
      <div className={`w-8 h-8 rounded-full flex items-center justify-center flex-shrink-0 shadow-lg
        ${isUser
          ? 'bg-gradient-to-br from-emerald-500 to-teal-600'
          : 'bg-gradient-to-br from-mits-500 to-accent-500'
        }`}
      >
        <span className="text-white text-xs font-bold">
          {isUser ? 'U' : 'AI'}
        </span>
      </div>

      {/* Bubble */}
      <div className={`max-w-[75%] ${isUser ? 'ml-auto' : 'mr-auto'}`}>
        <div className={`rounded-2xl px-4 py-3 ${
          isUser
            ? 'bg-gradient-to-r from-mits-500 to-mits-600 text-white rounded-tr-md'
            : message.isError
              ? 'glass border-red-500/30 text-red-300 rounded-tl-md'
              : 'glass text-gray-200 rounded-tl-md'
        }`}>
          {isUser ? (
            <p className="text-sm leading-relaxed">{message.content}</p>
          ) : (
            <div className="markdown-content text-sm leading-relaxed">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
            </div>
          )}
        </div>

        {/* Citations */}
        {message.citations && message.citations.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-2">
            <span className="text-[10px] uppercase tracking-wider text-gray-500 font-semibold w-full mb-1">
              Sources
            </span>
            {message.citations.map((c, i) => (
              <CitationCard key={i} citation={c} index={i} />
            ))}
          </div>
        )}

        {/* Metadata */}
        {message.responseTime && (
          <div className="mt-1.5 text-[10px] text-gray-500">
            {(message.responseTime / 1000).toFixed(1)}s
          </div>
        )}
      </div>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────
 *  Chat Window (exported)
 * ───────────────────────────────────────────────────────── */
export default function ChatWindow({ messages, isLoading }) {
  const endRef = useRef(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, isLoading])

  if (messages.length === 0 && !isLoading) {
    return null // Show welcome screen instead
  }

  return (
    <div className="flex-1 overflow-y-auto px-4 py-6 space-y-5">
      {messages.map(msg => (
        <MessageBubble key={msg.id} message={msg} />
      ))}
      {isLoading && <TypingIndicator />}
      <div ref={endRef} />
    </div>
  )
}
