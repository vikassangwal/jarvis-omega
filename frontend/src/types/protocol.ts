/*
JARVIS OMEGA - Frontend/Backend Protocol Types
===============================================
Shared TypeScript contract for FastAPI REST & WebSocket messages.
*/

export type WSMessageType =
  | 'ping'
  | 'pong'
  | 'get_state'
  | 'subscribe'
  | 'unsubscribe'
  | 'chat'
  | 'chat_chunk'
  | 'chat_complete'
  | 'chat_response'
  | 'agent_command'
  | 'agent_status'
  | 'system_metrics'
  | 'notification'
  | 'vision_frame'
  | 'vision_result'
  | 'voice_input'
  | 'approval_request'
  | 'approval_response'
  | 'response'
  | 'error'

export interface WSMessage<T = Record<string, unknown>> {
  type: WSMessageType | string
  payload: T
  requestId?: string
  request_id?: string
  timestamp?: number
}

export interface ChatRequestPayload {
  message: string
  message_id?: string
  stream?: boolean
  context?: Record<string, unknown>
}

export interface ChatResponsePayload {
  message_id: string
  content: string
  conversation_id?: string
  raw?: unknown
}

export interface ChatChunkPayload {
  message_id: string
  chunk: string
  done: boolean
}

export interface AgentStatusPayload {
  agent: string
  status: 'idle' | 'running' | 'processing' | 'error' | 'offline' | string
  data?: Record<string, unknown>
  timestamp: number
}

export interface SystemMetricsPayload {
  cpu_percent: number
  memory_percent: number
  disk_percent: number
  battery_percent?: number | null
  timestamp: number
}
