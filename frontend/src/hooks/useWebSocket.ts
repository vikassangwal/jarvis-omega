/*
JARVIS OMEGA - WebSocket Hook
==============================
Native WebSocket client matching FastAPI /ws endpoint with shared connection,
automatic reconnection, request/response correlation, and store integration.
*/
import { useEffect, useState, useCallback } from 'react'
import { useVegaStore } from '@stores/vegaStore'
import type { WSMessage } from '@/types/protocol'

type ConnectionQuality = 'excellent' | 'good' | 'poor' | 'disconnected'
type Handler = (data: any) => void

interface PendingRequest {
  resolve: (value: any) => void
  reject: (error: Error) => void
  timeout: ReturnType<typeof setTimeout>
}

interface UseWebSocketReturn {
  isConnected: boolean
  connectionQuality: ConnectionQuality
  connect: () => void
  disconnect: () => void
  send: (type: string, payload?: any, requestId?: string) => Promise<any>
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

function getWebSocketUrl(): string {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const isTauri = Boolean((window as any).__TAURI_INTERNALS__ || (window as any).__TAURI__)
  const clientId = localStorage.getItem('vega-client-id') || (() => {
    const id = crypto.randomUUID()
    localStorage.setItem('vega-client-id', id)
    return id
  })()

  if (isTauri || !window.location.host) {
    return `ws://127.0.0.1:8080/ws?client_id=${encodeURIComponent(clientId)}`
  }
  return `${protocol}//${window.location.host}/ws?client_id=${encodeURIComponent(clientId)}`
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

function connectSocket() {
  if (sharedSocket && (sharedSocket.readyState === WebSocket.OPEN || sharedSocket.readyState === WebSocket.CONNECTING)) {
    return
  }

  const url = getWebSocketUrl()
  try {
    const ws = new WebSocket(url)
    sharedSocket = ws

    ws.onopen = () => {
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
    }

    ws.onmessage = (evt) => {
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

      if (type === 'system_metrics') {
        const p: any = payload || {}
        useVegaStore.getState().updateSystemMetrics({
          ...p,
          cpu: p.cpu_percent ?? p.cpu ?? 0,
          memory: p.memory_percent ?? p.memory ?? 0,
          disk: p.disk_percent ?? p.disk ?? 0,
          network: p.network ?? {
            up: p.net_bytes_sent ?? 0,
            down: p.net_bytes_recv ?? 0,
          },
          battery: p.battery_percent != null
            ? { level: p.battery_percent, charging: Boolean(p.battery_plugged) }
            : p.battery,
          timestamp: p.timestamp ?? Date.now(),
        })
      }

      if (type === 'notification') {
        const p: any = payload
        useVegaStore.getState().addNotification({
          type: p.level || 'info',
          title: p.title || 'Notification',
          message: p.message || '',
        })
      }

      dispatchHandlers(type, payload)
    }

    ws.onerror = () => {
      notifyState(false, 'poor')
    }

    ws.onclose = () => {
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
    sharedSocket.close()
    sharedSocket = null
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
    return () => {
      stateListeners.delete(listener)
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
      const timeout = setTimeout(() => {
        pendingRequests.delete(reqId)
        reject(new Error('Request timeout'))
      }, 60000)

      pendingRequests.set(reqId, { resolve, reject, timeout })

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

  return {
    isConnected,
    connectionQuality,
    connect,
    disconnect,
    send,
    on,
    emit,
  }
}

export function useWebSocketStatus() {
  const { isConnected, connectionQuality } = useWebSocket()
  return { isConnected, connectionQuality }
}
