/**
 * JARVIS OMEGA - Frontend/Backend Protocol Types
 * ===============================================
 * Shared TypeScript contract for FastAPI REST & WebSocket messages.
 *
 * AUTO-GENERATED from backend/api/ws_protocol.py
 * DO NOT EDIT MANUALLY - regenerate from Python source instead
 */

// =============================================================================
// MESSAGE TYPES
// =============================================================================

export enum WSMessageType {
  // Connection management
  PING = 'ping',
  PONG = 'pong',
  GET_STATE = 'get_state',
  STATE_RESPONSE = 'state_response',

  // Chat
  CHAT = 'chat',
  CHAT_CHUNK = 'chat_chunk',
  CHAT_COMPLETE = 'chat_complete',
  CHAT_RESPONSE = 'chat_response',

  // Agent communication
  AGENT_COMMAND = 'agent_command',
  AGENT_STATUS = 'agent_status',

  // Voice
  VOICE_INPUT = 'voice_input',
  VOICE_OUTPUT = 'voice_output',

  // Vision
  VISION_FRAME = 'vision_frame',
  VISION_DETECTION = 'vision_detection',
  VISION_RESULT = 'vision_result', // Alias for compatibility

  // System
  SYSTEM_METRICS = 'system_metrics',
  NOTIFICATION = 'notification',

  // Subscription
  SUBSCRIBE = 'subscribe',
  UNSUBSCRIBE = 'unsubscribe',

  // Approval
  APPROVAL_REQUEST = 'approval_request',
  APPROVAL_RESPONSE = 'approval_response',

  // Errors
  ERROR = 'error',
  RESPONSE = 'response',
}

// =============================================================================
// BASE MESSAGE
// =============================================================================

export interface WSMessage<T = unknown> {
  type: WSMessageType | string;
  payload: T;
  requestId?: string;
  request_id?: string;
  timestamp?: number;
}

// =============================================================================
// AGENT & SYSTEM
// =============================================================================

export enum AgentStatus {
  IDLE = 'idle',
  RUNNING = 'running',
  PROCESSING = 'processing',
  WAITING = 'waiting',
  ERROR = 'error',
  OFFLINE = 'offline',
}

export interface AgentStatusPayload {
  agent: string;
  status: AgentStatus | string;
  data?: Record<string, unknown>;
  timestamp: number;
}

export interface SystemMetricsPayload {
  cpu_percent: number;
  memory_percent: number;
  disk_percent: number;
  network_up?: number;
  network_down?: number;
  gpu_percent?: number;
  gpu_memory_percent?: number;
  gpu_temp_c?: number;
  battery_percent?: number | null;
  battery_charging?: boolean;
  timestamp: number;
}

// =============================================================================
// CHAT
// =============================================================================

export interface ChatRequestPayload {
  message: string;
  message_id?: string;
  stream?: boolean;
  context?: Record<string, unknown>;
}

export interface ChatResponsePayload {
  message_id: string;
  content: string;
  conversation_id?: string;
  raw?: unknown;
}

export interface ChatChunkPayload {
  message_id: string;
  chunk: string;
  done: boolean;
}

export interface ChatCompletePayload {
  message_id: string;
  content: string;
  done: boolean;
}

// =============================================================================
// AGENT COMMAND
// =============================================================================

export interface AgentCommandPayload {
  command: string;
  args?: Record<string, unknown>;
}

// =============================================================================
// VOICE
// =============================================================================

export interface VoiceInputPayload {
  audio_data: string; // Base64 encoded
  sample_rate?: number;
  channels?: number;
}

// =============================================================================
// VISION
// =============================================================================

export interface VisionFramePayload {
  frame_data: string; // Base64 encoded
  width: number;
  height: number;
  format?: string;
}

export interface VisionDetection {
  id: string;
  type: 'object' | 'face' | 'gesture' | 'text' | 'screen';
  label: string;
  confidence: number;
  bbox: { x: number; y: number; width: number; height: number };
  metadata?: Record<string, unknown>;
  source: 'webcam' | 'screen';
  timestamp: number;
}

export interface VisionDetectionPayload {
  detections: VisionDetection[];
  timestamp: number;
}

// =============================================================================
// NOTIFICATIONS
// =============================================================================

export enum NotificationLevel {
  INFO = 'info',
  WARNING = 'warning',
  ERROR = 'error',
  SUCCESS = 'success',
}

export interface NotificationAction {
  label: string;
  action: () => void;
  variant?: 'primary' | 'danger' | 'secondary';
}

export interface NotificationPayload {
  level: NotificationLevel;
  title: string;
  message: string;
  id?: string;
  timestamp: number;
  data?: Record<string, unknown>;
  actions?: NotificationAction[];
}

// =============================================================================
// SUBSCRIPTION
// =============================================================================

export interface SubscribePayload {
  room: string;
}

// =============================================================================
// APPROVAL
// =============================================================================

export interface ApprovalRequestPayload {
  approval_id: string;
  task: string;
  message: string;
  timeout: number;
}

export interface ApprovalResponsePayload {
  approval_id: string;
  approved: boolean;
}

// =============================================================================
// ERROR
// =============================================================================

export interface ErrorPayload {
  message: string;
  code: string;
}

// =============================================================================
// STATE
// =============================================================================

export interface StateResponsePayload {
  connected: boolean;
  uptime: number;
  agents: Record<string, {
    name: string;
    status: string;
    lastUpdate: number;
  }>;
}

// =============================================================================
// GENERIC RESPONSE
// =============================================================================

export interface GenericResponsePayload {
  [key: string]: unknown;
}

// =============================================================================
// TYPE GUARDS
// =============================================================================

export function isChatMessage(msg: WSMessage): msg is WSMessage<ChatRequestPayload> {
  return msg.type === WSMessageType.CHAT;
}

export function isAgentCommand(msg: WSMessage): msg is WSMessage<AgentCommandPayload> {
  return msg.type === WSMessageType.AGENT_COMMAND;
}

export function isSystemMetrics(msg: WSMessage): msg is WSMessage<SystemMetricsPayload> {
  return msg.type === WSMessageType.SYSTEM_METRICS;
}

export function isNotification(msg: WSMessage): msg is WSMessage<NotificationPayload> {
  return msg.type === WSMessageType.NOTIFICATION;
}

export function isAgentStatus(msg: WSMessage): msg is WSMessage<AgentStatusPayload> {
  return msg.type === WSMessageType.AGENT_STATUS;
}

export function isError(msg: WSMessage): msg is WSMessage<ErrorPayload> {
  return msg.type === WSMessageType.ERROR;
}

export function isResponse(msg: WSMessage): msg is WSMessage<GenericResponsePayload> {
  return msg.type === WSMessageType.RESPONSE;
}

// =============================================================================
// HELPER FUNCTIONS
// =============================================================================

export function createPing(requestId?: string): WSMessage {
  return {
    type: WSMessageType.PING,
    payload: {},
    requestId,
    timestamp: Date.now(),
  };
}

export function createPong(requestId?: string): WSMessage {
  return {
    type: WSMessageType.PONG,
    payload: { pong: true, timestamp: Date.now() },
    requestId,
    timestamp: Date.now(),
  };
}

export function createChat(
  message: string,
  context: Record<string, unknown> = {},
  stream = false,
  messageId?: string,
  requestId?: string
): WSMessage<ChatRequestPayload> {
  return {
    type: WSMessageType.CHAT,
    payload: { message, context, stream, message_id: messageId },
    requestId,
    timestamp: Date.now(),
  };
}

export function createAgentCommand(
  command: string,
  args: Record<string, unknown> = {},
  requestId?: string
): WSMessage<AgentCommandPayload> {
  return {
    type: WSMessageType.AGENT_COMMAND,
    payload: { command, args },
    requestId,
    timestamp: Date.now(),
  };
}

export function createSubscribe(room: string, requestId?: string): WSMessage<SubscribePayload> {
  return {
    type: WSMessageType.SUBSCRIBE,
    payload: { room },
    requestId,
    timestamp: Date.now(),
  };
}

export function createApprovalResponse(
  approvalId: string,
  approved: boolean,
  requestId?: string
): WSMessage<ApprovalResponsePayload> {
  return {
    type: WSMessageType.APPROVAL_RESPONSE,
    payload: { approval_id: approvalId, approved },
    requestId,
    timestamp: Date.now(),
  };
}

export function createError(message: string, code: string, requestId?: string): WSMessage<ErrorPayload> {
  return {
    type: WSMessageType.ERROR,
    payload: { message, code },
    requestId,
    timestamp: Date.now(),
  };
}