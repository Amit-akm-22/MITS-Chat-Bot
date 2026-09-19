/**
 * Custom hook for chat API communication.
 * Handles sending messages, receiving responses, and managing chat state.
 */

import { useState, useCallback, useRef } from 'react'

const API_BASE = '/api'

export function useChat() {
  const [messages, setMessages] = useState([])
  const [isLoading, setIsLoading] = useState(false)
  const [sessionId, setSessionId] = useState(null)
  const abortRef = useRef(null)

  const sendMessage = useCallback(async (question) => {
    if (!question.trim() || isLoading) return

    // Add user message
    const userMsg = {
      id: Date.now().toString(),
      role: 'user',
      content: question.trim(),
      timestamp: new Date(),
    }

    setMessages(prev => [...prev, userMsg])
    setIsLoading(true)

    try {
      abortRef.current = new AbortController()

      const response = await fetch(`${API_BASE}/chat/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          question: question.trim(),
          session_id: sessionId,
        }),
        signal: abortRef.current.signal,
      })

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`)
      }

      const data = await response.json()

      if (!sessionId) {
        setSessionId(data.session_id)
      }

      const botMsg = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: data.answer,
        citations: data.citations || [],
        responseTime: data.response_time_ms,
        timestamp: new Date(),
      }

      setMessages(prev => [...prev, botMsg])
    } catch (error) {
      if (error.name === 'AbortError') return

      const errorMsg = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: 'I\'m sorry, I\'m having trouble connecting right now. Please make sure the backend server is running and try again.',
        isError: true,
        timestamp: new Date(),
      }
      setMessages(prev => [...prev, errorMsg])
    } finally {
      setIsLoading(false)
    }
  }, [isLoading, sessionId])

  const clearChat = useCallback(() => {
    setMessages([])
    setSessionId(null)
  }, [])

  const stopGeneration = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort()
      setIsLoading(false)
    }
  }, [])

  return {
    messages,
    isLoading,
    sendMessage,
    clearChat,
    stopGeneration,
    sessionId,
  }
}
