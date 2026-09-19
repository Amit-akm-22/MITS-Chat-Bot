import React from 'react'

const SUGGESTIONS = [
  { icon: '🎓', text: 'What are the admission criteria for B.Tech at MITS?' },
  { icon: '💼', text: 'Tell me about placement statistics and top recruiters' },
  { icon: '🏠', text: 'What hostel facilities are available at MITS?' },
  { icon: '📚', text: 'Which departments and courses does MITS offer?' },
]

export default function WelcomeScreen({ onSuggestionClick }) {
  return (
    <div className="flex-1 flex flex-col items-center justify-center px-6 py-10 animate-fade-in">
      {/* Logo / Hero */}
      <div className="relative mb-8">
        <div className="w-20 h-20 rounded-2xl bg-gradient-to-br from-mits-500 via-mits-600 to-accent-500 flex items-center justify-center
                        shadow-2xl shadow-mits-500/30 rotate-3 hover:rotate-0 transition-transform duration-500">
          <span className="text-3xl font-extrabold text-white -rotate-3 hover:rotate-0 transition-transform">M</span>
        </div>
        <div className="absolute -top-1 -right-1 w-5 h-5 rounded-full bg-emerald-500 border-2 border-mits-900 animate-pulse" />
      </div>

      <h1 className="text-2xl sm:text-3xl font-bold text-white mb-2 text-center">
        MITS AI <span className="text-gradient">Assistant</span>
      </h1>

      <p className="text-gray-400 text-sm text-center max-w-md mb-10 leading-relaxed">
        Your intelligent guide to Madhav Institute of Technology & Science, Gwalior.
        Ask me anything about admissions, placements, courses, campus life, and more.
      </p>

      {/* Suggestion Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 w-full max-w-lg">
        {SUGGESTIONS.map((s, i) => (
          <button
            key={i}
            onClick={() => onSuggestionClick(s.text)}
            className="glass rounded-xl px-4 py-3 text-left text-sm text-gray-300
                       hover:bg-white/10 hover:border-mits-400/30 hover:text-white
                       transition-all duration-200 group flex items-start gap-3"
          >
            <span className="text-lg group-hover:scale-110 transition-transform">{s.icon}</span>
            <span className="leading-snug">{s.text}</span>
          </button>
        ))}
      </div>

      {/* Powered by badge */}
      <div className="mt-10 flex items-center gap-2 text-[11px] text-gray-600">
        <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
        Powered by RAG + Local LLM via Ollama
      </div>
    </div>
  )
}
