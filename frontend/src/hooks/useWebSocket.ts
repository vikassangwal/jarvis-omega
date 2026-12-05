/*
JARVIS OMEGA - WebSocket Hook
==============================
Native WebSocket client matching FastAPI /ws endpoint with shared connection,
automatic reconnection, request/response correlation, and store integration.
*/
import { useEffect, useState, useCallback } from 'react'
import { useVegaStore, type VisionDetection } from '@stores/vegaStore'
import { getAuthToken, getWsBase, notifyAuthRequired } from '@utils/api'
import type { WSMessage } from '@/types/protocol'

type ConnectionQuality = 'excellent' | 'good' | 'poor' | 'disconnected'
type Handler = (data: any) => void

interface PendingRequest {
  resolve: (value: any) => void
  reject: (error: Error) => void
  timeout: ReturnType<typeof setTimeout>
  timeoutMs: number
}

interface UseWebSocketReturn {
  isConnected: boolean
  connectionQuality: ConnectionQuality
  connect: () => void
  disconnect: () => void
  send: (type: string, payload?: any, requestId?: string) => Promise<any>
  sendApprovalResponse: (approvalId: string, approved: boolean, grantMode?: 'once' | 'session' | 'scope') => Promise<any>
  on: (event: string, handler: Handler) => () => void
  emit: (type: string, payload?: any) => void
}

// Shared module-level WebSocket state so multiple components share one socket
let sharedSocket: WebSocket | null = null
let reconnectAttempts = 0
const maxReconnectAttempts = 10
let reconnectDelay = 1000
let reconnectTimer: ReturnType<typeof setTimeout> | null = null
let pingTimer: ReturnType<typeof setInterval> | null = null
let lastPing = 0

const handlersMap = new Map<string, Set<Handler>>()
const pendingRequests = new Map<string, PendingRequest>()
const stateListeners = new Set<(connected: boolean, quality: ConnectionQuality) => void>()

let currentConnected = false
let currentQuality: ConnectionQuality = 'disconnected'

function notifyState(connected: boolean, quality: ConnectionQuality) {
  currentConnected = connected
  currentQuality = quality
  const store = useVegaStore.getState()
  store.setConnected(connected)
  store.setConnectionQuality(quality)
  stateListeners.forEach((fn) => fn(connected, quality))
}

function getWebSocketConfig(): { url: string; protocols?: string[] } {
  const token = getAuthToken()
  const base = `${getWsBase().replace(/\/+$/, '')}/ws`

  if (token) {
    return { url: base, protocols: ['jarvis-v1', `bearer.${token}`] }
  }
  return { url: base }
}

function dispatchHandlers(event: string, payload: any) {
  const set = handlersMap.get(event)
  if (!set) return
  set.forEach((handler) => {
    try {
      handler(payload)
    } catch (err) {
      console.error(`[WS] Handler error for ${event}:`, err)
    }
  })
}

function normalizeTimestampMs(ts: unknown): number {
  if (typeof ts !== 'number' || Number.isNaN(ts)) return Date.now()
  return ts < 1e12 ? ts * 1000 : ts
}

const VALID_DETECTION_TYPES = new Set<VisionDetection['type']>([
  'object',
  'face',
  'gesture',
  'hand',
  'pose',
  'text',
  'screen',
  'screen_ui',
])

function normalizeVisionDetection(
  raw: any,
  frameMeta: { width?: number; height?: number; latency_ms?: number; timestamp?: unknown }
): VisionDetection {
  const rawType = raw?.type === 'scene' ? 'screen' : raw?.type
  const type: VisionDetection['type'] = VALID_DETECTION_TYPES.has(rawType) ? rawType : 'object'

  let bbox = { x: 0, y: 0, width: 0, height: 0 }
  if (Array.isArray(raw?.bbox)) {
    bbox = {
      x: Number(raw.bbox[0] ?? 0),
      y: Number(raw.bbox[1] ?? 0),
      width: Number(raw.bbox[2] ?? 0),
      height: Number(raw.bbox[3] ?? 0),
    }
  } else if (raw?.bbox && typeof raw.bbox === 'object') {
    bbox = {
      x: Number(raw.bbox.x ?? 0),
      y: Number(raw.bbox.y ?? 0),
      width: Number(raw.bbox.width ?? 0),
      height: Number(raw.bbox.height ?? 0),
    }
  }

  const metadata: Record<string, any> = {
    ...(raw?.metadata && typeof raw.metadata === 'object' ? raw.metadata : {}),
    ...(frameMeta.width !== undefined ? { width: frameMeta.width } : {}),
    ...(frameMeta.height !== undefined ? { height: frameMeta.height } : {}),
    ...(frameMeta.latency_ms !== undefined ? { latency_ms: frameMeta.latency_ms } : {}),
  }

  return {
    id: String(raw?.id || crypto.randomUUID()),
    type,
    label: String(raw?.label || type),
    confidence: typeof raw?.confidence === 'number' ? raw.confidence : 1.0,
    bbox,
    metadata: Object.keys(metadata).length > 0 ? metadata : undefined,
    source: raw?.source === 'screen' ? 'screen' : 'webcam',
    timestamp: normalizeTimestampMs(raw?.timestamp ?? frameMeta.timestamp),
  }
}

function connectSocket() {
  if (sharedSocket && (sharedSocket.readyState === WebSocket.OPEN || sharedSocket.readyState === WebSocket.CONNECTING)) {
    return
  }

  const { url, protocols } = getWebSocketConfig()
  try {
    const ws = protocols ? new WebSocket(url, protocols) : new WebSocket(url)
    sharedSocket = ws

    ws.onopen = () => {
      if (sharedSocket !== ws) return
      reconnectAttempts = 0
      reconnectDelay = 1000
      notifyState(true, 'excellent')

      if (pingTimer) clearInterval(pingTimer)
      pingTimer = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          lastPing = Date.now()
          ws.send(JSON.stringify({ type: 'ping', requestId: `ping-${lastPing}`, payload: {} }))
        }
      }, 30000)

      ws.send(JSON.stringify({ type: 'get_state', requestId: `init-${Date.now()}`, payload: {} }))
      ws.send(JSON.stringify({ type: 'subscribe', requestId: `sub-vision-${Date.now()}`, payload: { room: 'vision' } }))
    }

    ws.onmessage = (evt) => {
      if (sharedSocket !== ws) return
      let message: WSMessage
      try {
        message = JSON.parse(evt.data)
      } catch {
        return
      }

      const type = message.type
      const payload = message.payload ?? {}
      const reqId = message.requestId || message.request_id

      if (reqId && pendingRequests.has(reqId)) {
        const req = pendingRequests.get(reqId)!
        clearTimeout(req.timeout)
        pendingRequests.delete(reqId)
        if (type === 'error') {
          req.reject(new Error((payload as any)?.message || 'WebSocket error'))
        } else {
          req.resolve(payload)
        }
      }

      if (type === 'response' && (payload as any)?.pong && lastPing > 0) {
        const latency = Date.now() - lastPing
        notifyState(true, latency < 100 ? 'excellent' : latency < 300 ? 'good' : 'poor')
      }

      if (type === 'response' && (payload as any)?.agents) {
        const store = useVegaStore.getState()
        Object.entries((payload as any).agents).forEach(([name, info]: [string, any]) => {
          if (info && typeof info === 'object' && info.status) {
            store.updateAgentStatus(name, { status: info.status })
          }
        })
      }

      if (type === 'agent_status') {
        const store = useVegaStore.getState()
        if ((payload as any)?.agent && (payload as any)?.status) {
          store.updateAgentStatus((payload as any).agent, { status: (payload as any).status })
        }
      }

      if (type === 'chat_chunk') {
        // Extend active pending timeouts while stream chunks arrive
        pendingRequests.forEach((pending, reqId) => {
          clearTimeout(pending.timeout)
          pending.timeout = setTimeout(() => {
            pendingRequests.delete(reqId)
            pending.reject(new Error('Request timeout'))
          }, pending.timeoutMs)
        })
        const p: any = payload || {}
        const msgId: string | undefined = p.message_id
        const chunkText = String(p.chunk ?? p.content ?? '')
        if (msgId) {
          const store = useVegaStore.getState()
          const existing = store.messages.find((m) => m.id === msgId)
          if (existing) {
            if (chunkText) {
              store.appendToMessage(msgId, chunkText)
            }
          } else {
            store.addMessage({
              id: msgId,
              role: 'assistant',
              content: chunkText,
              timestamp: Date.now(),
              streaming: true,
            })
          }
          store.setStreaming(true)
        }
      }

      if (type === 'chat_complete') {
        const p: any = payload || {}
        const msgId: string | undefined = p.message_id
        const finalContent = typeof p.content === 'string'
          ? p.content
          : typeof p.response === 'string'
          ? p.response
          : ''
        const store = useVegaStore.getState()
        if (msgId) {
          const existing = store.messages.find((m) => m.id === msgId)
          if (existing) {
            store.updateMessage(msgId, finalContent || existing.content, false)
          } else if (finalContent) {
            store.addMessage({
              id: msgId,
              role: 'assistant',
              content: finalContent,
              timestamp: Date.now(),
              streaming: false,
            })
          }
        }
        store.setStreaming(false)
      }

      if (type === 'vision_result' || type === 'vision_detection') {
        const p: any = payload || {}
        const store = useVegaStore.getState()
        const frameMeta = {
          width: typeof p.width === 'number' ? p.width : undefined,
          height: typeof p.height === 'number' ? p.height : undefined,
          latency_ms: typeof p.latency_ms === 'number' ? p.latency_ms : undefined,
          timestamp: p.timestamp,
        }
        const rawDetections = Array.isArray(p.detections)
          ? p.detections
          : p.label || p.type
          ? [p]
          : []
        rawDetections.forEach((raw: any) => {
          store.addDetection(normalizeVisionDetection(raw, frameMeta))
        })
      }

      if (type === 'approval_request') {
        const p: any = payload || {}
        const store = useVegaStore.getState()
        const approvalItem = {
          approval_id: String(p.approval_id || ''),
          task: String(p.task || p.action || ''),
          message: String(p.message || p.why || `Approval required for: ${p.task || p.action || 'action'}`),
          timeout: typeof p.timeout === 'number' ? p.timeout : 300,
          timestamp: Date.now(),
          action: p.action ? String(p.action) : undefined,
          category: p.category ? String(p.category) : undefined,
          risk_level: typeof p.risk_level === 'number' ? p.risk_level : undefined,
          target_scope: p.target_scope ? String(p.target_scope) : undefined,
          what: p.what ? String(p.what) : undefined,
          why: p.why ? String(p.why) : undefined,
          data_accessed: p.data_accessed ? String(p.data_accessed) : undefined,
          risks: Array.isArray(p.risks) ? p.risks.map(String) : undefined,
          recurring_eligible: typeof p.recurring_eligible === 'boolean' ? p.recurring_eligible : undefined,
          expires_at: typeof p.expires_at === 'number' ? p.expires_at : undefined,
          context: p.context && typeof p.context === 'object' ? p.context : undefined,
        }
        store.setPendingApproval(approvalItem)
        store.addNotification({
          type: 'warning',
          title: 'Permission Approval Required',
          message: approvalItem.what || approvalItem.message,
          source: 'security',
        })
        try {
          if (typeof Notification !== 'undefined' && Notification.permission === 'granted') {
            const deskNote = new Notification('JARVIS Permission Request', {
              body: approvalItem.what || approvalItem.message,
              tag: `jarvis-approval-${approvalItem.approval_id}`,
            })
            deskNote.onclick = () => window.focus()
          }
        } catch {
          // Desktop notification optional when unsupported
        }
      }

      if (type === 'ui_mutated') {
        const p: any = payload || {}
        useVegaStore.getState().setUiTheme({
          title: typeof p.title === 'string' ? p.title : undefined,
          primary_color: typeof p.primary_color === 'string' ? p.primary_color : undefined,
          accent_color: typeof p.accent_color === 'string' ? p.accent_color : undefined,
          bg_color: typeof p.bg_color === 'string' ? p.bg_color : undefined,
          hologram_shape: p.hologram_shape,
          preset_name: typeof p.preset_name === 'string' ? p.preset_name : undefined,
        })
      }

      if (type === 'security_alert') {
        const p: any = payload || {}
        const store = useVegaStore.getState()
        store.addSecurityAlert({
          id: String(p.id || crypto.randomUUID()),
          timestamp: normalizeTimestampMs(p.timestamp),
          event_type: String(p.event_type || 'security_alert'),
          severity: String(p.severity || 'high'),
          category: p.category ? String(p.category) : undefined,
          user_id: p.user_id ? String(p.user_id) : undefined,
          message: String(p.message || 'Security event detected'),
          recommendation: p.recommendation ? String(p.recommendation) : undefined,
        })
        store.addNotification({
          type: 'security',
          title: `Security Alert (${String(p.severity || 'high').toUpperCase()})`,
          message: String(p.message || 'Security anomaly detected'),
          source: 'security-monitor',
        })
      }

      if (type === 'system_metrics') {
        const p: any = payload || {}
        const cpuPercent = p.cpu_percent ?? p.cpu ?? 0
        const memoryPercent = p.memory_percent ?? p.memory ?? 0
        const diskPercent = p.disk_percent ?? p.disk ?? 0
        useVegaStore.getState().updateSystemMetrics({
          cpu: cpuPercent,
          memory: memoryPercent,
          disk: diskPercent,
          network: p.network ?? {
            up: p.net_bytes_sent ?? 0,
            down: p.net_bytes_recv ?? 0,
          },
          gpu: p.gpu_percent != null
            ? {
                usage: p.gpu_percent,
                memory: p.gpu_memory_percent ?? 0,
                temp: p.gpu_temp_c ?? 0,
              }
            : p.gpu,
          battery: p.battery_percent != null
            ? { level: p.battery_percent, charging: Boolean(p.battery_plugged) }
            : p.battery,
          cpu_percent: cpuPercent,
          cpu_per_core: Array.isArray(p.cpu_per_core) ? p.cpu_per_core : [],
          cpu_freq_mhz: p.cpu_freq_mhz ?? 0,
          load_avg: p.load_avg,
          memory_total: p.memory_total ?? 0,
          memory_available: p.memory_available ?? 0,
          memory_used: p.memory_used ?? 0,
          memory_percent: memoryPercent,
          swap_percent: p.swap_percent ?? 0,
          disk_total: p.disk_total ?? 0,
          disk_used: p.disk_used ?? 0,
          disk_free: p.disk_free ?? 0,
          disk_percent: diskPercent,
          disk_io_read_mb: p.disk_io_read_mb,
          disk_io_write_mb: p.disk_io_write_mb,
          net_bytes_sent: p.net_bytes_sent ?? 0,
          net_bytes_recv: p.net_bytes_recv ?? 0,
          net_packets_sent: p.net_packets_sent ?? 0,
          net_packets_recv: p.net_packets_recv ?? 0,
          net_errors: p.net_errors ?? 0,
          net_drop: p.net_drop ?? 0,
          interfaces: p.interfaces,
          battery_percent: p.battery_percent ?? null,
          battery_plugged: p.battery_plugged ?? null,
          battery_time_left: p.battery_time_left ?? null,
          process_count: p.process_count ?? 0,
          top_processes: Array.isArray(p.top_processes) ? p.top_processes : [],
          gpu_percent: p.gpu_percent ?? null,
          gpu_memory_percent: p.gpu_memory_percent ?? null,
          gpu_temp_c: p.gpu_temp_c ?? null,
          custom_metrics: p.custom_metrics,
          timestamp: normalizeTimestampMs(p.timestamp),
        })
      }

      if (type === 'notification') {
        const p: any = payload || {}
        useVegaStore.getState().addNotification({
          id: p.id,
          type: p.level || p.type || 'info',
          title: p.title || 'Notification',
          message: p.message || '',
          timestamp: normalizeTimestampMs(p.timestamp),
          source: p.source || 'system',
          data: p.data,
          metadata: p.metadata ?? p.data,
          actions: Array.isArray(p.actions) ? p.actions : undefined,
        })
      }

      dispatchHandlers(type, payload)
    }

    ws.onerror = () => {
      if (sharedSocket !== ws) return
      notifyState(false, 'poor')
    }

    ws.onclose = (event) => {
      if (sharedSocket !== ws) return
      sharedSocket = null
      if (pingTimer) {
        clearInterval(pingTimer)
        pingTimer = null
      }
      // Reject all pending correlated requests immediately
      pendingRequests.forEach((pending) => {
        clearTimeout(pending.timeout)
        pending.reject(new Error('WebSocket disconnected'))
      })
      pendingRequests.clear()

      notifyState(false, 'disconnected')

      if (event.code === 1008) {
        reconnectAttempts = maxReconnectAttempts
        notifyAuthRequired('WebSocket authentication required')
        return
      }

      if (reconnectAttempts < maxReconnectAttempts) {
        const delay = reconnectDelay
        reconnectAttempts++
        reconnectDelay = Math.min(reconnectDelay * 1.5, 30000)
        reconnectTimer = setTimeout(() => {
          connectSocket()
        }, delay)
      }
    }
  } catch (err) {
    console.error('[WS] Failed to initialize WebSocket:', err)
    notifyState(false, 'disconnected')
  }
}

function disconnectSocket() {
  if (reconnectTimer) {
    clearTimeout(reconnectTimer)
    reconnectTimer = null
  }
  if (pingTimer) {
    clearInterval(pingTimer)
    pingTimer = null
  }
  reconnectAttempts = maxReconnectAttempts
  if (sharedSocket) {
    const prev = sharedSocket
    sharedSocket = null
    prev.onopen = null
    prev.onmessage = null
    prev.onerror = null
    prev.onclose = null
    prev.close()
  }
  notifyState(false, 'disconnected')
}

export function useWebSocket(): UseWebSocketReturn {
  const [isConnected, setIsConnected] = useState(currentConnected)
  const [connectionQuality, setConnectionQuality] = useState<ConnectionQuality>(currentQuality)

  useEffect(() => {
    const listener = (connected: boolean, quality: ConnectionQuality) => {
      setIsConnected(connected)
      setConnectionQuality(quality)
    }
    stateListeners.add(listener)
    const onAuthUpdated = () => {
      disconnectSocket()
      reconnectAttempts = 0
      reconnectDelay = 1000
      connectSocket()
    }
    window.addEventListener('jarvis:auth-updated', onAuthUpdated)
    return () => {
      stateListeners.delete(listener)
      window.removeEventListener('jarvis:auth-updated', onAuthUpdated)
    }
  }, [])

  const connect = useCallback(() => {
    reconnectAttempts = 0
    connectSocket()
  }, [])

  const disconnect = useCallback(() => {
    disconnectSocket()
  }, [])

  const emit = useCallback((type: string, payload: any = {}) => {
    if (sharedSocket && sharedSocket.readyState === WebSocket.OPEN) {
      sharedSocket.send(JSON.stringify({ type, payload, timestamp: Date.now() }))
    }
  }, [])

  const on = useCallback((event: string, handler: Handler) => {
    if (!handlersMap.has(event)) {
      handlersMap.set(event, new Set())
    }
    handlersMap.get(event)!.add(handler)
    return () => {
      handlersMap.get(event)?.delete(handler)
    }
  }, [])

  const send = useCallback((type: string, payload: any = {}, requestId?: string): Promise<any> => {
    return new Promise((resolve, reject) => {
      if (!sharedSocket || sharedSocket.readyState !== WebSocket.OPEN) {
        reject(new Error('WebSocket not connected'))
        return
      }

      const reqId = requestId || crypto.randomUUID()
      const timeoutMs = type === 'chat' ? 120000 : 60000
      const timeout = setTimeout(() => {
        pendingRequests.delete(reqId)
        reject(new Error('Request timeout'))
      }, timeoutMs)

      pendingRequests.set(reqId, { resolve, reject, timeout, timeoutMs })

      sharedSocket.send(
        JSON.stringify({
          type,
          payload,
          requestId: reqId,
          request_id: reqId,
          timestamp: Date.now(),
        })
      )
    })
  }, [])

  const sendApprovalResponse = useCallback(
    async (approvalId: string, approved: boolean, grantMode: 'once' | 'session' | 'scope' = 'once') => {
      if (typeof approved !== 'boolean') {
        throw new Error('Approval decision must be a strict boolean')
      }
      try {
        return await send('approval_response', {
          approval_id: approvalId,
          approved,
          grant_mode: grantMode,
        })
      } finally {
        useVegaStore.getState().resolveApproval(approvalId)
      }
    },
    [send]
  )

  return {
    isConnected,
    connectionQuality,
    connect,
    disconnect,
    send,
    sendApprovalResponse,
    on,
    emit,
  }
}

export function useWebSocketStatus() {
  const { isConnected, connectionQuality } = useWebSocket()
  return { isConnected, connectionQuality }
}
