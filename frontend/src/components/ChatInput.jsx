import React, { useState, useRef, useEffect } from 'react'

export default function ChatInput({ onSend, isLoading, onStop }) {
  const [input, setInput] = useState('')
  const inputRef = useRef(null)

  useEffect(() => {
    inputRef.current?.focus()
  }, [isLoading])

  const handleSubmit = (e) => {
    e.preventDefault()
    if (input.trim() && !isLoading) {
      onSend(input)
      setInput('')
    }
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSubmit(e)
    }
  }

  return (
    <div className="px-4 pb-4 pt-2">
      <form onSubmit={handleSubmit} className="relative">
        <div className="glass-strong rounded-2xl flex items-center gap-2 px-4 py-2 transition-all duration-300
                        focus-within:ring-2 focus-within:ring-mits-400/40 focus-within:border-mits-400/30">
          {/* Input */}
          <textarea
            ref={inputRef}
            id="chat-input"
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask anything about MITS Gwalior..."
            rows={1}
            className="flex-1 bg-transparent text-white placeholder-gray-500 text-sm outline-none resize-none
                       min-h-[40px] max-h-[120px] py-2 leading-relaxed"
            disabled={isLoading}
            style={{ height: 'auto', overflow: 'hidden' }}
            onInput={(e) => {
              e.target.style.height = 'auto'
              e.target.style.height = Math.min(e.target.scrollHeight, 120) + 'px'
            }}
          />

          {/* Action button */}
          {isLoading ? (
            <button
              type="button"
              onClick={onStop}
              className="w-10 h-10 rounded-xl bg-red-500/20 text-red-400 flex items-center justify-center
                         hover:bg-red-500/30 transition-all duration-200"
              title="Stop generating"
            >
              <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 24 24">
                <rect x="6" y="6" width="12" height="12" rx="2" />
              </svg>
            </button>
          ) : (
            <button
              type="submit"
              disabled={!input.trim()}
              className="w-10 h-10 rounded-xl bg-gradient-to-r from-mits-500 to-mits-600 text-white
                         flex items-center justify-center hover:shadow-lg hover:shadow-mits-500/25
                         disabled:opacity-30 disabled:cursor-not-allowed transition-all duration-200
                         hover:scale-105 active:scale-95"
              title="Send message"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={2.5}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M6 12L3.269 3.126A59.768 59.768 0 0121.485 12 59.77 59.77 0 013.27 20.876L5.999 12zm0 0h7.5" />
              </svg>
            </button>
          )}
        </div>

        <p className="text-center text-[10px] text-gray-600 mt-2">
          MITS AI may not always be accurate. Verify important information from official sources.
        </p>
      </form>
    </div>
  )
}
