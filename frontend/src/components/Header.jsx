import React from 'react'

export default function Header({ onClearChat, messageCount }) {
  return (
    <header className="flex items-center justify-between px-5 py-3 glass-strong border-b border-white/5">
      {/* Logo */}
      <div className="flex items-center gap-3">
        <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-mits-500 to-accent-500 flex items-center justify-center shadow-lg">
          <span className="text-white text-sm font-extrabold">M</span>
        </div>
        <div>
          <h1 className="text-sm font-semibold text-white leading-tight">MITS AI Assistant</h1>
          <p className="text-[10px] text-gray-500">Madhav Institute of Technology & Science</p>
        </div>
      </div>

      {/* Actions */}
      <div className="flex items-center gap-2">
        {/* Status indicator */}
        <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-full glass text-[10px] text-emerald-400">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
          Online
        </div>

        {/* Clear chat */}
        {messageCount > 0 && (
          <button
            onClick={onClearChat}
            className="p-2 rounded-lg hover:bg-white/5 text-gray-400 hover:text-white transition-all"
            title="New Chat"
          >
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 4.5v15m7.5-7.5h-15" />
            </svg>
          </button>
        )}
      </div>
    </header>
  )
}
