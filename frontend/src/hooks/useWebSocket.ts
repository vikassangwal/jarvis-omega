/*
JARVIS OMEGA - WebSocket Hook
==============================
Custom hook for WebSocket connection management with automatic reconnection,
message handling, and event emission.
*/
import { useEffect, useRef, useState, useCallback } from 'react'
import { io, Socket } from 'socket.io-client'
import { useVegaStore } from '@stores/vegaStore'
const get_settings = () => ({
  websocket_host: 'localhost',
  websocket_port: 8081,
})

interface WebSocketMessage {
  type: string
  payload: any
  requestId?: string
  timestamp: number
}

interface UseWebSocketReturn {
  isConnected: boolean
  connectionQuality: 'excellent' | 'good' | 'poor' | 'disconnected'
  send: (type: string, payload: any, requestId?: string) => Promise<any>
  on: (event: string, handler: (data: any) => void) => () => void
  emit: (event: string, data: any) => void
}

export function useWebSocket(): UseWebSocketReturn {
  const socketRef = useRef<Socket | null>(null)
  const reconnectAttemptsRef = useRef(0)
  const maxReconnectAttempts = 10
  const reconnectDelayRef = useRef(1000)
  const handlersRef = useRef<Map<string, Set<(data: any) => void>>>(new Map())
  const pendingRequestsRef = useRef<Map<string, { resolve: (value: any) => void; reject: (error: Error) => void; timeout: NodeJS.Timeout }>>(new Map())
  const pingIntervalRef = useRef<NodeJS.Timeout | null>(null)
  const lastPingRef = useRef<number>(0)
  const [isConnected, setIsConnected] = useState(false)
  const [connectionQuality, setConnectionQuality] = useState<'excellent' | 'good' | 'poor' | 'disconnected'>('disconnected')

  const { setConnected, setConnectionQuality: setStoreConnectionQuality } = useVegaStore(
    (state) => ({ setConnected: state.setConnected, setConnectionQuality: state.setConnectionQuality })
  )
  const settings = get_settings()

  const getWebSocketUrl = useCallback(() => {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const host = settings.websocket_host || window.location.hostname
    const port = settings.websocket_port || 8081
    return `${protocol}//${host}:${port}/ws`
  }, [settings.websocket_host, settings.websocket_port])

  const emit = useCallback((event: string, data: any) => {
    socketRef.current?.emit(event, data)
  }, [])

  const on = useCallback((event: string, handler: (data: any) => void) => {
    if (!handlersRef.current.has(event)) {
      handlersRef.current.set(event, new Set())
    }
    handlersRef.current.get(event)!.add(handler)

    return () => {
      handlersRef.current.get(event)?.delete(handler)
    }
  }, [])

  const send = useCallback(async (type: string, payload: any, requestId?: string): Promise<any> => {
    return new Promise((resolve, reject) => {
      if (!socketRef.current?.connected) {
        reject(new Error('WebSocket not connected'))
        return
      }

      const reqId = requestId || crypto.randomUUID()
      const timeout = setTimeout(() => {
        pendingRequestsRef.current.delete(reqId)
        reject(new Error('Request timeout'))
      }, 30000)

      pendingRequestsRef.current.set(reqId, { resolve, reject, timeout })

      socketRef.current!.emit('message', {
        type,
        payload,
        requestId: reqId,
        timestamp: Date.now(),
      })
    })
  }, [])

  const connect = useCallback(async () => {
    if (socketRef.current?.connected) return

    const url = getWebSocketUrl()
    console.log('[WS] Connecting to:', url)

    try {
      const { io } = await import('socket.io-client')
      socketRef.current = io(url, {
        transports: ['websocket', 'polling'],
        reconnection: false, // We handle reconnection manually
        timeout: 10000,
        auth: {
          clientVersion: '1.0.0',
          clientId: localStorage.getItem('vega-client-id') || crypto.randomUUID(),
        },
      })

      socketRef.current.on('connect', () => {
        console.log('[WS] Connected')
        setIsConnected(true)
        setConnectionQuality('excellent')
        reconnectAttemptsRef.current = 0
        reconnectDelayRef.current = 1000

        // Start ping interval
        if (pingIntervalRef.current) clearInterval(pingIntervalRef.current)
        pingIntervalRef.current = setInterval(() => {
          if (socketRef.current?.connected) {
            lastPingRef.current = Date.now()
            socketRef.current!.emit('ping', { timestamp: Date.now() })
          }
        }, 30000)

        // Request initial state
        socketRef.current.emit('message', {
          type: 'get_state',
          payload: {},
          timestamp: Date.now(),
        })
      })

      socketRef.current.on('disconnect', (reason) => {
        console.log('[WS] Disconnected:', reason)
        setIsConnected(false)
        setConnectionQuality('disconnected')

        if (pingIntervalRef.current) {
          clearInterval(pingIntervalRef.current)
          pingIntervalRef.current = null
        }

        // Attempt reconnection
        if (reconnectAttemptsRef.current < maxReconnectAttempts) {
          const delay = reconnectDelayRef.current
          console.log(`[WS] Reconnecting in ${delay}ms (attempt ${reconnectAttemptsRef.current + 1})`)
          setTimeout(() => {
            reconnectAttemptsRef.current++
            reconnectDelayRef.current = Math.min(reconnectDelayRef.current * 1.5, 30000)
            connect()
          }, delay)
        } else {
          console.error('[WS] Max reconnection attempts reached')
        }
      })

      socketRef.current.on('connect_error', (error) => {
        console.error('[WS] Connection error:', error)
        setConnectionQuality('poor')
      })

      socketRef.current.on('message', (message: any) => {
        const { type, payload, requestId } = message

        // Handle request responses
        if (requestId && pendingRequestsRef.current.has(requestId)) {
          const { resolve, reject, timeout } = pendingRequestsRef.current.get(requestId)!
          clearTimeout(timeout)
          pendingRequestsRef.current.delete(requestId)
          resolve(payload)
          return
        }

        // Handle event handlers
        const handlers = handlersRef.current.get(type)
        if (handlers) {
          handlers.forEach(handler => {
            try {
              handler(payload)
            } catch (error) {
              console.error(`Handler error for ${type}:`, error)
            }
          })
        }

        // Handle specific message types
        switch (type) {
          case 'pong':
            const latency = Date.now() - lastPingRef.current
            setConnectionQuality(latency < 100 ? 'excellent' : latency < 300 ? 'good' : 'poor')
            break
          case 'agent_status':
            // Handled by handlers
            break
          case 'system_metrics':
            // Handled by handlers
            break
          case 'vision_frame':
            // Handled by handlers
            break
          case 'stt_interim':
          case 'stt_final':
            // Handled by handlers
            break
          case 'voice_state':
          case 'anomaly':
          case 'alert':
          case 'notification':
          case 'briefing':
          case 'system_health_changed':
          case 'custom_check':
            // All handled by registered handlers
            break
        }
      })

      socketRef.current.on('reconnect', (attemptNumber) => {
        console.log('[WS] Reconnected after', attemptNumber, 'attempts')
        reconnectAttemptsRef.current = 0
        reconnectDelayRef.current = 1000
      })

      socketRef.current.on('connect_error', (error) => {
        console.error('[WS] Connection error:', error)
        setConnectionQuality('poor')
      })

      socketRef.current.on('connect_timeout', () => {
        console.error('[WS] Connection timeout')
        socketRef.current?.disconnect()
      })
    } catch (error) {
      console.error('[WS] Connection failed:', error)
      setIsConnected(false)
      setConnectionQuality('disconnected')
    }
  }, [getWebSocketUrl])

    const disconnect = useCallback(() => {
      if (socketRef.current) {
        socketRef.current.disconnect()
        socketRef.current = null
      }
      if (pingIntervalRef.current) {
        clearInterval(pingIntervalRef.current)
        pingIntervalRef.current = null
      }
      setIsConnected(false)
      setConnectionQuality('disconnected')
      reconnectAttemptsRef.current = 0
      reconnectDelayRef.current = 1000
    }, [])

    // Initialize connection
    useEffect(() => {
      connect()

      return () => {
        disconnect()
      }
    }, [connect])

    // Cleanup on unmount
    useEffect(() => {
      return () => {
        disconnect()
        handlersRef.current.clear()
        pendingRequestsRef.current.clear()
      }
    }, [])

    return {
      isConnected,
      connectionQuality,
      send,
      on,
      emit,
    }
  }

export function useWebSocketStatus() {
  const { isConnected, connectionQuality } = useWebSocket()
  return { isConnected, connectionQuality }
}
