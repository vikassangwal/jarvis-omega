import { useState, useRef, useEffect, useCallback } from 'react'
import { useVegaStore } from '@stores/vegaStore'
import { useWebSocket } from '@hooks/useWebSocket'
import { Send, X, Loader2, Bot, Check } from 'lucide-react'

interface Message {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  timestamp: number
  streaming?: boolean
  metadata?: Record<string, any>
}

export function ChatPanel() {
  const { messages, addMessage, clearMessages, isStreaming, setStreaming } = useVegaStore(
    (state) => ({
      messages: state.messages,
      addMessage: state.addMessage,
      clearMessages: state.clearMessages,
      isStreaming: state.isStreaming,
      setStreaming: state.setStreaming,
    })
  )
  const { isConnected, send } = useWebSocket()
  const [input, setInput] = useState('')
  const [isComposing, setIsComposing] = useState(false)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const handleSubmit = useCallback(async (e: React.FormEvent) => {
    e.preventDefault()
    if (!input.trim() || isComposing || isStreaming) return

    const text = input.trim()
    setInput('')

    const userMessage = {
      id: crypto.randomUUID(),
      role: 'user' as const,
      content: text,
      timestamp: Date.now(),
    }
    addMessage(userMessage)
    setStreaming(true)

    try {
      let replyText = ''
      if (isConnected) {
        const res = await send('chat', { message: text, stream: false })
        replyText = res?.response ?? (typeof res === 'string' ? res : JSON.stringify(res, null, 2))
      } else {
        const isTauri = Boolean((window as any).__TAURI_INTERNALS__ || (window as any).__TAURI__)
        const chatUrl = isTauri ? 'http://127.0.0.1:8080/api/v1/chat' : '/api/v1/chat'
        const resp = await fetch(chatUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ message: text, stream: false }),
        })
        if (!resp.ok) {
          throw new Error(`HTTP ${resp.status}`)
        }
        const data = await resp.json()
        replyText = data?.response ?? data?.error ?? JSON.stringify(data, null, 2)
      }

      addMessage({
        id: crypto.randomUUID(),
        role: 'assistant',
        content: replyText || 'No response received.',
        timestamp: Date.now(),
      })
    } catch (err) {
      addMessage({
        id: crypto.randomUUID(),
        role: 'system',
        content: `Error: ${err instanceof Error ? err.message : String(err)}`,
        timestamp: Date.now(),
      })
    } finally {
      setStreaming(false)
    }
  }, [input, isComposing, isStreaming, isConnected, send, addMessage, setStreaming])

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSubmit(e as unknown as React.FormEvent)
    }
  }

  const handleCompositionStart = () => setIsComposing(true)
  const handleCompositionEnd = () => {
    setIsComposing(false)
  }

  const copyToClipboard = (text: string) => {
    if (navigator.clipboard) {
      navigator.clipboard.writeText(text).catch(() => {})
    }
  }

  const clearChat = () => {
    clearMessages()
  }

  return (
    <div className="flex flex-col h-full glass-panel overflow-hidden">
      {/* Header */}
      <div className="panel-header">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-vega-accent/20">
            <Bot className="w-5 h-5 text-vega-accent" />
          </div>
          <div>
            <h3 className="panel-title">Chat</h3>
            <p className="text-xs text-vega-accent/60">{messages.length} messages</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={clearChat}
            className="p-2 rounded-lg hover:bg-white/5 transition-colors text-vega-accent/60 hover:text-vega-accent"
            title="Clear chat"
            aria-label="Clear chat"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Messages Area */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4" ref={messagesEndRef}>
        {messages.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-full text-vega-accent/40">
            <Bot className="w-12 h-12 mb-4 opacity-50" />
            <p className="text-center text-vega-accent/50">
              Start a conversation with JARVIS OMEGA
            </p>
            <p className="text-xs text-vega-accent/30 mt-2">
              Try: "What's the weather?", "Write a Python script", "Analyze this image"
            </p>
          </div>
        ) : (
          <div className="space-y-4">
            {messages.map((message) => (
              <MessageBubble
                key={message.id}
                message={message}
                onCopy={(text) => navigator.clipboard.writeText(text)}
              />
            ))}
            {isStreaming && (
              <StreamingIndicator />
            )}
          </div>
        )}
      </div>

      {/* Input Area */}
      <div className="p-4 border-t border-vega-border/50">
        <form onSubmit={handleSubmit} className="relative">
          <div className="flex items-end gap-2">
            <textarea
              ref={textareaRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              onCompositionStart={handleCompositionStart}
              onCompositionEnd={handleCompositionEnd}
              placeholder="Message JARVIS... (Enter to send, Shift+Enter for new line)"
              className="flex-1 min-h-[44px] max-h-48 px-4 py-3 bg-vega-bg/80 backdrop-blur-sm border border-vega-border/50 rounded-xl text-white placeholder-vega-accent/30 focus:outline-none focus:ring-2 focus:ring-vega-accent/50 resize-none text-sm leading-relaxed"
              disabled={isStreaming}
            />
            <button
              type="submit"
              disabled={!input.trim() || isStreaming}
              className="p-3 rounded-xl bg-gradient-to-r from-vega-accent to-vega-gold text-vega-bg font-medium hover:from-vega-gold hover:to-vega-accent transition-all duration-200 disabled:opacity-50 disabled:cursor-not-allowed flex-shrink-0"
              aria-label="Send message"
            >
              <Send className="w-5 h-5" />
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

// =============================================================================
// MESSAGE BUBBLE COMPONENT
// =============================================================================

interface MessageBubbleProps {
  message: {
    id: string
    role: 'user' | 'assistant' | 'system'
    content: string
    timestamp: number
    streaming?: boolean
    metadata?: Record<string, any>
  }
  onCopy: (text: string) => void
}

function MessageBubble({ message, onCopy }: MessageBubbleProps) {
  const [copied, setCopied] = useState(false)
  const isUser = message.role === 'user'
  const isAssistant = message.role === 'assistant'
  const isSystem = message.role === 'system'

  const formatTime = (ts: number) => {
    return new Date(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  }

  return (
    <div
      className={`flex gap-3 animate-slide-up ${isUser ? 'flex-row-reverse' : 'flex-row'}`}
      style={{ animationDelay: '0ms' }}
    >
      {/* Avatar */}
      <div className="flex-shrink-0 w-8 h-8 rounded-full flex items-center justify-center text-xs font-mono">
        {isUser ? (
          <span className="text-vega-gold">U</span>
        ) : isAssistant ? (
          <span className="text-vega-accent">J</span>
        ) : (
          <span className="text-vega-amber">S</span>
        )}
      </div>

      {/* Message Bubble */}
      <div className={`group flex-1 max-w-[80%] ${isUser ? 'text-right' : 'text-left'}`}>
        <div
          className={`relative rounded-2xl px-4 py-3 ${
            isUser
              ? 'bg-gradient-to-br from-vega-accent to-vega-gold text-vega-bg'
              : isAssistant
              ? 'bg-vega-panel/80 backdrop-blur-xl border border-vega-border/50 text-white'
              : 'bg-vega-amber/20 border border-vega-amber/30 text-vega-amber'
          }`}
        >
          <div className="prose prose-sm dark:prose-invert max-w-none whitespace-pre-wrap">
            {message.streaming ? (
              <span className="relative inline-block">
                {message.content}
                <span className="absolute inset-0 animate-pulse bg-gradient-to-r from-transparent via-vega-accent/50 to-transparent" />
              </span>
            ) : (
              message.content
            )}
          </div>

          {/* Actions */}
          <div className="flex items-center gap-2 mt-2 opacity-0 group-hover:opacity-100 transition-opacity">
            <time className="text-xs text-vega-accent/40">{formatTime(message.timestamp)}</time>
            <button
              onClick={() => {
                onCopy(message.content)
                setCopied(true)
                setTimeout(() => setCopied(false), 1500)
              }}
              className="p-1 rounded hover:bg-white/10 transition-colors text-vega-accent/50 hover:text-vega-accent"
              title="Copy"
              aria-label="Copy message"
            >
              <Check className={`w-4 h-4 ${copied ? 'text-vega-green' : ''}`} />
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

// =============================================================================
// STREAMING INDICATOR
// =============================================================================

function StreamingIndicator() {
  return (
    <div className="flex items-center gap-2 px-4 py-2 text-vega-accent/60 animate-pulse">
      <Loader2 className="w-4 h-4" />
      <span className="text-sm font-mono">JARVIS is thinking...</span>
    </div>
  )
}