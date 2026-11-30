/**
 * JARVIS OMEGA - WebSocket Hook
 * ==============================
 * React hook for WebSocket connection management.
 */

import { useEffect, useRef, useState, useCallback } from 'react';

interface WebSocketMessage {
  type: string;
  payload: any;
  request_id?: string;
}

interface UseWebSocketOptions {
  url?: string;
  onOpen?: () => void;
  onClose?: () => void;
  onError?: (error: Event) => void;
  onMessage?: (message: WebSocketMessage) => void;
  reconnect?: boolean;
  reconnectInterval?: number;
  autoConnect?: boolean;
}

export function useWebSocket(options: UseWebSocketOptions = {}) {
  const {
    url = '/ws',
    onOpen,
    onClose,
    onError,
    onMessage,
    reconnect = true,
    reconnectInterval = 5000,
    autoConnect = true,
  } = options;

  const [isConnected, setIsConnected] = useState(false);
  const [lastMessage, setLastMessage] = useState<WebSocketMessage | null>(null);
  const [error, setError] = useState<Event | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimeoutRef = useRef<NodeJS.Timeout | null>(null);
  const messageHandlersRef = useRef<Map<string, (payload: any) => void>>(new Map());
  const pendingRequestsRef = useRef<Map<string, (response: any) => void>>(new Map());

  const connect = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      return;
    }

    try {
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        setIsConnected(true);
        setError(null);
        onOpen?.();
      };

      ws.onclose = () => {
        setIsConnected(false);
        onClose?.();

        if (reconnect) {
          reconnectTimeoutRef.current = setTimeout(() => {
            connect();
          }, reconnectInterval);
        }
      };

      ws.onerror = (err) => {
        setError(err);
        onError?.(err);
      };

      ws.onmessage = (event) => {
        try {
          const message: WebSocketMessage = JSON.parse(event.data);
          setLastMessage(message);

          // Handle response to pending request
          if (message.request_id && pendingRequestsRef.current.has(message.request_id)) {
            const resolver = pendingRequestsRef.current.get(message.request_id);
            if (resolver) {
              resolver(message.payload);
              pendingRequestsRef.current.delete(message.request_id);
            }
          } else {
            // Handle general message
            onMessage?.(message);

            // Call registered handlers
            const handler = messageHandlersRef.current.get(message.type);
            if (handler) {
              handler(message.payload);
            }
          }
        } catch (e) {
          console.error('Failed to parse WebSocket message:', e);
        }
      };
    } catch (e) {
      console.error('Failed to create WebSocket:', e);
    }
  }, [url, onOpen, onClose, onError, onMessage, reconnect, reconnectInterval]);

  const disconnect = useCallback(() => {
    if (reconnectTimeoutRef.current) {
      clearTimeout(reconnectTimeoutRef.current);
    }

    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }
    setIsConnected(false);
  }, []);

  const send = useCallback((message: WebSocketMessage) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(message));
      return true;
    }
    return false;
  }, []);

  const sendRequest = useCallback(
    (type: string, payload: any): Promise<any> => {
      return new Promise((resolve, reject) => {
        const requestId = `req_${Date.now()}_${Math.random().toString(36).slice(2)}`;

        pendingRequestsRef.current.set(requestId, resolve);

        const sent = send({
          type,
          payload,
          request_id: requestId,
        });

        if (!sent) {
          pendingRequestsRef.current.delete(requestId);
          reject(new Error('WebSocket not connected'));
        }

        // Timeout after 30 seconds
        setTimeout(() => {
          if (pendingRequestsRef.current.has(requestId)) {
            pendingRequestsRef.current.delete(requestId);
            reject(new Error('Request timeout'));
          }
        }, 30000);
      });
    },
    [send]
  );

  const on = useCallback((messageType: string, handler: (payload: any) => void) => {
    messageHandlersRef.current.set(messageType, handler);

    return () => {
      messageHandlersRef.current.delete(messageType);
    };
  }, []);

  useEffect(() => {
    if (autoConnect) {
      connect();
    }

    return () => {
      disconnect();
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current);
      }
    };
  }, [connect, disconnect, autoConnect]);

  return {
    isConnected,
    lastMessage,
    error,
    connect,
    disconnect,
    send,
    sendRequest,
    on,
  };
}

export default useWebSocket;