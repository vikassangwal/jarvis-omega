import { useState, useRef, useEffect, useCallback } from 'react'
import { useVegaStore, type ChatMessage } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'
import { useWebSocket } from '@hooks/useWebSocket'
import { useVoice } from '@hooks/useVoice'
import { Send, X, Loader2, Bot, Check, Volume2, VolumeX, AlertTriangle, ShieldAlert } from 'lucide-react'

function extractErrorMessage(err: unknown, fallback = 'Request failed. Please try again.'): string {
  if (err instanceof Error && err.message) return err.message
  if (typeof err === 'string' && err.trim()) return err
  return fallback
}

function extractReplyText(payload: unknown): string {
  if (typeof payload === 'string') return payload
  if (!payload || typeof payload !== 'object') return ''
  const record = payload as Record<string, unknown>
  if (typeof record.error === 'string' && record.error.trim()) {
    throw new Error(record.error)
  }
  if (typeof record.response === 'string') return record.response
  if (typeof record.content === 'string') return record.content
  if (typeof record.message === 'string') return record.message
  return ''
}

export function ChatPanel() {
  const {
    messages,
    addMessage,
    updateMessage,
    clearMessages,
    isStreaming,
    setStreaming,
    pendingApproval,
  } = useVegaStore((state) => ({
    messages: state.messages,
    addMessage: state.addMessage,
    updateMessage: state.updateMessage,
    clearMessages: state.clearMessages,
    isStreaming: state.isStreaming,
    setStreaming: state.setStreaming,
    pendingApproval: state.pendingApproval,
  }))
  const { isConnected, send, sendApprovalResponse } = useWebSocket()
  const { speak, cancelSpeech, isSpeaking } = useVoice()
  const [input, setInput] = useState('')
  const [isComposing, setIsComposing] = useState(false)
  const [errorAlert, setErrorAlert] = useState<string | null>(null)
  const [approvalBusy, setApprovalBusy] = useState(false)
  const [voiceReplyEnabled, setVoiceReplyEnabled] = useState<boolean>(() => {
    try {
      return localStorage.getItem('jarvis-voice-reply') !== 'false'
    } catch {
      return true
    }
  })
  const voiceReplyRef = useRef(voiceReplyEnabled)
  voiceReplyRef.current = voiceReplyEnabled

  const messagesEndRef = useRef<HTMLDivElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const sendPrompt = useCallback(async (rawText: string) => {
    const text = rawText.trim()
    if (!text || isStreaming) return

    setErrorAlert(null)
    addMessage({
      id: crypto.randomUUID(),
      role: 'user',
      content: text,
      timestamp: Date.now(),
    })
    setStreaming(true)

    const assistantId = crypto.randomUUID()

    try {
      let replyText = ''
      const language = useSettingsStore.getState().settings.language || 'auto'
      if (isConnected) {
        const res = await send('chat', {
          message: text,
          message_id: assistantId,
          stream: true,
          context: { language },
        })
        const extracted = extractReplyText(res)
        const storeMsg = useVegaStore.getState().messages.find((m) => m.id === assistantId)
        replyText = extracted || storeMsg?.content || ''
        if (storeMsg) {
          updateMessage(assistantId, replyText || 'No response received.', false)
        } else {
          addMessage({
            id: assistantId,
            role: 'assistant',
            content: replyText || 'No response received.',
            timestamp: Date.now(),
            streaming: false,
          })
        }
      } else {
        const isTauri = Boolean((window as any).__TAURI_INTERNALS__ || (window as any).__TAURI__)
        const chatUrl = isTauri ? 'http://127.0.0.1:8080/api/v1/chat' : '/api/v1/chat'
        const resp = await fetch(chatUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ message: text, stream: false, context: { language } }),
        })
        const data = await resp.json().catch(() => null)
        if (!resp.ok) {
          const msg =
            (data && typeof data === 'object' && (data.error || data.detail)) ||
            `Chat request failed (HTTP ${resp.status})`
          throw new Error(String(msg))
        }
        replyText = extractReplyText(data)
        if (!replyText) {
          throw new Error('No response received from JARVIS.')
        }
        addMessage({
          id: assistantId,
          role: 'assistant',
          content: replyText,
          timestamp: Date.now(),
          streaming: false,
        })
      }

      if (voiceReplyRef.current && replyText) {
        void speak(replyText)
      }
    } catch (err) {
      const msg = extractErrorMessage(err)
      const existing = useVegaStore.getState().messages.find((m) => m.id === assistantId)
      if (existing) {
        updateMessage(assistantId, existing.content, false)
      }
      setErrorAlert(msg)
    } finally {
      setStreaming(false)
    }
  }, [isStreaming, isConnected, send, addMessage, updateMessage, setStreaming, speak])

  useEffect(() => {
    const handleCustomPrompt = (event: Event) => {
      const detail = (event as CustomEvent<any>).detail
      const text =
        typeof detail === 'string'
          ? detail
          : detail?.prompt ?? detail?.text ?? detail?.transcript ?? detail?.message ?? ''
      if (typeof text !== 'string' || !text.trim()) return
      if (detail && typeof detail === 'object' && detail.autoSend === false) {
        setInput(text.trim())
        return
      }
      void sendPrompt(text)
    }

    window.addEventListener('jarvis:quick-prompt', handleCustomPrompt)
    window.addEventListener('jarvis:voice-transcript', handleCustomPrompt)
    return () => {
      window.removeEventListener('jarvis:quick-prompt', handleCustomPrompt)
      window.removeEventListener('jarvis:voice-transcript', handleCustomPrompt)
    }
  }, [sendPrompt])

  const handleSubmit = useCallback(async (e: React.FormEvent) => {
    e.preventDefault()
    if (!input.trim() || isComposing || isStreaming) return

    const text = input.trim()
    setInput('')
    await sendPrompt(text)
  }, [input, isComposing, isStreaming, sendPrompt])

  const handleApproval = async (approved: boolean) => {
    if (!pendingApproval || approvalBusy) return
    setApprovalBusy(true)
    try {
      await sendApprovalResponse(pendingApproval.approval_id, approved)
    } catch (err) {
      setErrorAlert(extractErrorMessage(err, 'Failed to submit approval response.'))
    } finally {
      setApprovalBusy(false)
    }
  }

  const toggleVoiceReply = () => {
    setVoiceReplyEnabled((prev) => {
      const next = !prev
      try {
        localStorage.setItem('jarvis-voice-reply', String(next))
      } catch {
        // Ignore storage errors
      }
      if (!next && isSpeaking) {
        cancelSpeech()
      }
      return next
    })
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      void handleSubmit(e as unknown as React.FormEvent)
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
    setErrorAlert(null)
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
            type="button"
            onClick={toggleVoiceReply}
            className={`p-2 rounded-lg transition-colors ${
              voiceReplyEnabled
                ? 'bg-vega-accent/20 text-vega-accent'
                : 'hover:bg-white/5 text-vega-accent/60 hover:text-vega-accent'
            }`}
            title={voiceReplyEnabled ? 'Voice reply enabled' : 'Voice reply disabled'}
            aria-label={voiceReplyEnabled ? 'Disable voice reply' : 'Enable voice reply'}
            aria-pressed={voiceReplyEnabled}
          >
            {voiceReplyEnabled ? <Volume2 className="w-4 h-4" /> : <VolumeX className="w-4 h-4" />}
          </button>
          <button
            type="button"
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
                onCopy={copyToClipboard}
              />
            ))}
            {isStreaming && !messages.some((m) => m.streaming) && (
              <StreamingIndicator />
            )}
          </div>
        )}
      </div>

      {/* Inline Approval Request Banner */}
      {pendingApproval && (
        <div
          role="alert"
          className="mx-4 mb-2 p-3 rounded-xl bg-vega-amber/15 border border-vega-amber/40 flex items-center justify-between gap-3 animate-slide-up"
        >
          <div className="flex items-start gap-2.5 min-w-0">
            <ShieldAlert className="w-5 h-5 text-vega-amber flex-shrink-0 mt-0.5" />
            <div className="min-w-0">
              <p className="text-xs font-semibold uppercase tracking-wider text-vega-amber">
                Approval Required
              </p>
              <p className="text-sm text-white break-words">
                {pendingApproval.message || pendingApproval.task}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 flex-shrink-0">
            <button
              type="button"
              disabled={approvalBusy}
              onClick={() => void handleApproval(true)}
              className="px-3 py-1.5 rounded-lg text-xs font-medium bg-vega-green/20 text-vega-green border border-vega-green/40 hover:bg-vega-green/30 transition-colors disabled:opacity-50"
            >
              Approve
            </button>
            <button
              type="button"
              disabled={approvalBusy}
              onClick={() => void handleApproval(false)}
              className="px-3 py-1.5 rounded-lg text-xs font-medium bg-vega-red/20 text-vega-red border border-vega-red/40 hover:bg-vega-red/30 transition-colors disabled:opacity-50"
            >
              Deny
            </button>
          </div>
        </div>
      )}

      {/* Clean Error Alert Banner */}
      {errorAlert && (
        <div
          role="alert"
          className="mx-4 mb-2 px-3 py-2 rounded-xl bg-vega-red/15 border border-vega-red/40 text-vega-red flex items-center justify-between gap-2 text-xs"
        >
          <div className="flex items-center gap-2 min-w-0">
            <AlertTriangle className="w-4 h-4 flex-shrink-0" />
            <span className="truncate">{errorAlert}</span>
          </div>
          <button
            type="button"
            onClick={() => setErrorAlert(null)}
            className="p-1 rounded hover:bg-vega-red/20"
            aria-label="Dismiss error"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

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
  message: ChatMessage
  onCopy: (text: string) => void
}

function MessageBubble({ message, onCopy }: MessageBubbleProps) {
  const [copied, setCopied] = useState(false)
  const isUser = message.role === 'user'
  const isAssistant = message.role === 'assistant'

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