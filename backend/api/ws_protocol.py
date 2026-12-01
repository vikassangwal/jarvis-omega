"""
JARVIS OMEGA - WebSocket Protocol Schema
=========================================
Shared protocol definitions for WebSocket communication between
Python backend and TypeScript frontend.

This file defines the message types, payloads, and schemas used
by both sides to ensure type-safe communication.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional
import json


class WSMessageType(str, Enum):
    """WebSocket message types."""

    # Connection management
    PING = "ping"
    PONG = "pong"
    GET_STATE = "get_state"
    STATE_RESPONSE = "state_response"

    # Chat
    CHAT = "chat"
    CHAT_CHUNK = "chat_chunk"
    CHAT_COMPLETE = "chat_complete"
    CHAT_RESPONSE = "chat_response"

    # Agent communication
    AGENT_COMMAND = "agent_command"
    AGENT_STATUS = "agent_status"

    # Voice
    VOICE_INPUT = "voice_input"
    VOICE_OUTPUT = "voice_output"

    # Vision
    VISION_FRAME = "vision_frame"
    VISION_DETECTION = "vision_detection"

    # System
    SYSTEM_METRICS = "system_metrics"
    NOTIFICATION = "notification"

    # Subscription
    SUBSCRIBE = "subscribe"
    UNSUBSCRIBE = "unsubscribe"

    # Approval
    APPROVAL_REQUEST = "approval_request"
    APPROVAL_RESPONSE = "approval_response"

    # Errors
    ERROR = "error"
    RESPONSE = "response"


class AgentStatus(str, Enum):
    """Agent status values."""
    IDLE = "idle"
    RUNNING = "running"
    PROCESSING = "processing"
    WAITING = "waiting"
    ERROR = "error"
    OFFLINE = "offline"


class NotificationLevel(str, Enum):
    """Notification severity levels."""
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    SUCCESS = "success"


@dataclass
class WSMessage:
    """Base WebSocket message structure."""
    type: str
    payload: dict = field(default_factory=dict)
    request_id: Optional[str] = None
    requestId: Optional[str] = None  # Alias for compatibility
    timestamp: float = field(default_factory=lambda: datetime.now().timestamp())

    def to_json(self) -> str:
        """Serialize to JSON string."""
        data = {
            "type": self.type,
            "payload": self.payload,
            "timestamp": self.timestamp,
        }
        if self.request_id:
            data["requestId"] = self.request_id
        return json.dumps(data)

    @classmethod
    def from_json(cls, json_str: str) -> "WSMessage":
        """Deserialize from JSON string."""
        data = json.loads(json_str)
        return cls(
            type=data.get("type", ""),
            payload=data.get("payload", {}),
            request_id=data.get("requestId") or data.get("request_id"),
            timestamp=data.get("timestamp", datetime.now().timestamp()),
        )


# =============================================================================
# SPECIFIC MESSAGE PAYLOADS
# =============================================================================

@dataclass
class PingPayload:
    """Ping message payload."""
    pass


@dataclass
class PongPayload:
    """Pong message payload."""
    pong: bool = True
    timestamp: float = field(default_factory=lambda: datetime.now().timestamp())


@dataclass
class GetStatePayload:
    """Get state request payload."""
    pass


@dataclass
class StateResponsePayload:
    """State response payload."""
    connected: bool
    uptime: float
    agents: dict[str, dict]


@dataclass
class ChatPayload:
    """Chat message payload."""
    message: str
    context: dict = field(default_factory=dict)
    stream: bool = False
    message_id: Optional[str] = None


@dataclass
class ChatChunkPayload:
    """Chat streaming chunk payload."""
    message_id: str
    chunk: str
    done: bool = False


@dataclass
class ChatCompletePayload:
    """Chat streaming complete payload."""
    message_id: str
    content: str
    done: bool = True


@dataclass
class ChatResponsePayload:
    """Chat response payload."""
    message_id: str
    content: str
    raw: Optional[dict] = None


@dataclass
class AgentCommandPayload:
    """Agent command payload."""
    command: str
    args: dict = field(default_factory=dict)


@dataclass
class AgentStatusPayload:
    """Agent status broadcast payload."""
    agent: str
    status: str
    data: dict = field(default_factory=dict)
    timestamp: float = field(default_factory=lambda: datetime.now().timestamp())


@dataclass
class VoiceInputPayload:
    """Voice input payload."""
    audio_data: str  # Base64 encoded
    sample_rate: int = 16000
    channels: int = 1


@dataclass
class VisionFramePayload:
    """Vision frame payload."""
    frame_data: str  # Base64 encoded
    width: int
    height: int
    format: str = "jpeg"


@dataclass
class VisionDetectionPayload:
    """Vision detection payload."""
    detections: list[dict]
    timestamp: float = field(default_factory=lambda: datetime.now().timestamp())


@dataclass
class SystemMetricsPayload:
    """System metrics broadcast payload."""
    cpu_percent: float
    memory_percent: float
    disk_percent: float
    network_up: int = 0
    network_down: int = 0
    gpu_percent: Optional[float] = None
    gpu_memory_percent: Optional[float] = None
    gpu_temp_c: Optional[float] = None
    battery_percent: Optional[float] = None
    battery_charging: Optional[bool] = None
    timestamp: float = field(default_factory=lambda: datetime.now().timestamp())


@dataclass
class NotificationPayload:
    """Notification broadcast payload."""
    level: str  # info, warning, error, success
    title: str
    message: str
    id: Optional[str] = None
    timestamp: float = field(default_factory=lambda: datetime.now().timestamp())
    data: Optional[dict] = None
    actions: Optional[list[dict]] = None


@dataclass
class SubscribePayload:
    """Subscribe to room payload."""
    room: str


@dataclass
class ApprovalRequestPayload:
    """Approval request payload."""
    approval_id: str
    task: str
    message: str
    timeout: int = 300


@dataclass
class ApprovalResponsePayload:
    """Approval response payload."""
    approval_id: str
    approved: bool


@dataclass
class ErrorPayload:
    """Error response payload."""
    message: str
    code: str


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def create_ping(request_id: Optional[str] = None) -> WSMessage:
    """Create a ping message."""
    return WSMessage(
        type=WSMessageType.PING,
        payload={},
        request_id=request_id,
    )


def create_pong(request_id: Optional[str] = None) -> WSMessage:
    """Create a pong message."""
    return WSMessage(
        type=WSMessageType.PONG,
        payload={"pong": True, "timestamp": datetime.now().timestamp()},
        request_id=request_id,
    )


def create_chat(message: str, context: dict = None, stream: bool = False, message_id: str = None, request_id: str = None) -> WSMessage:
    """Create a chat message."""
    return WSMessage(
        type=WSMessageType.CHAT,
        payload={
            "message": message,
            "context": context or {},
            "stream": stream,
            "message_id": message_id,
        },
        request_id=request_id,
    )


def create_agent_command(command: str, args: dict = None, request_id: str = None) -> WSMessage:
    """Create an agent command message."""
    return WSMessage(
        type=WSMessageType.AGENT_COMMAND,
        payload={
            "command": command,
            "args": args or {},
        },
        request_id=request_id,
    )


def create_subscribe(room: str, request_id: str = None) -> WSMessage:
    """Create a subscribe message."""
    return WSMessage(
        type=WSMessageType.SUBSCRIBE,
        payload={"room": room},
        request_id=request_id,
    )


def create_approval_response(approval_id: str, approved: bool, request_id: str = None) -> WSMessage:
    """Create an approval response message."""
    return WSMessage(
        type=WSMessageType.APPROVAL_RESPONSE,
        payload={
            "approval_id": approval_id,
            "approved": approved,
        },
        request_id=request_id,
    )


def create_error(message: str, code: str, request_id: str = None) -> WSMessage:
    """Create an error message."""
    return WSMessage(
        type=WSMessageType.ERROR,
        payload={"message": message, "code": code},
        request_id=request_id,
    )


def create_response(request_id: str, payload: dict) -> WSMessage:
    """Create a response message."""
    return WSMessage(
        type=WSMessageType.RESPONSE,
        payload=payload,
        request_id=request_id,
    )


# =============================================================================
# TYPE DEFINITIONS FOR TYPESCRIPT GENERATION
# =============================================================================

# TypeScript interface definitions (as comments for reference)
TYPESCRIPT_DEFINITIONS = r"""
// TypeScript interfaces for WebSocket protocol
// These should be kept in sync with Python definitions

export enum WSMessageType {
  PING = 'ping',
  PONG = 'pong',
  GET_STATE = 'get_state',
  STATE_RESPONSE = 'state_response',
  CHAT = 'chat',
  CHAT_CHUNK = 'chat_chunk',
  CHAT_COMPLETE = 'chat_complete',
  CHAT_RESPONSE = 'chat_response',
  AGENT_COMMAND = 'agent_command',
  AGENT_STATUS = 'agent_status',
  VOICE_INPUT = 'voice_input',
  VOICE_OUTPUT = 'voice_output',
  VISION_FRAME = 'vision_frame',
  VISION_DETECTION = 'vision_detection',
  SYSTEM_METRICS = 'system_metrics',
  NOTIFICATION = 'notification',
  SUBSCRIBE = 'subscribe',
  UNSUBSCRIBE = 'unsubscribe',
  APPROVAL_REQUEST = 'approval_request',
  APPROVAL_RESPONSE = 'approval_response',
  ERROR = 'error',
  RESPONSE = 'response',
}

export enum AgentStatus {
  IDLE = 'idle',
  RUNNING = 'running',
  PROCESSING = 'processing',
  WAITING = 'waiting',
  ERROR = 'error',
  OFFLINE = 'offline',
}

export enum NotificationLevel {
  INFO = 'info',
  WARNING = 'warning',
  ERROR = 'error',
  SUCCESS = 'success',
}

export interface WSMessage {
  type: string;
  payload: Record<string, unknown>;
  requestId?: string;
  timestamp: number;
}

// Specific payloads
export interface PingPayload {}
export interface PongPayload { pong: boolean; timestamp: number; }
export interface GetStatePayload {}
export interface StateResponsePayload {
  connected: boolean;
  uptime: number;
  agents: Record<string, { name: string; status: string; lastUpdate: number }>;
}
export interface ChatPayload {
  message: string;
  context?: Record<string, unknown>;
  stream?: boolean;
  messageId?: string;
}
export interface ChatChunkPayload {
  messageId: string;
  chunk: string;
  done?: boolean;
}
export interface ChatCompletePayload {
  messageId: string;
  content: string;
  done: boolean;
}
export interface ChatResponsePayload {
  messageId: string;
  content: string;
  raw?: unknown;
}
export interface AgentCommandPayload {
  command: string;
  args?: Record<string, unknown>;
}
export interface AgentStatusPayload {
  agent: string;
  status: string;
  data?: Record<string, unknown>;
  timestamp: number;
}
export interface VoiceInputPayload {
  audioData: string;
  sampleRate?: number;
  channels?: number;
}
export interface VisionFramePayload {
  frameData: string;
  width: number;
  height: number;
  format?: string;
}
export interface VisionDetectionPayload {
  detections: Detection[];
  timestamp: number;
}
export interface Detection {
  id: string;
  type: 'object' | 'face' | 'gesture' | 'text' | 'screen';
  label: string;
  confidence: number;
  bbox: { x: number; y: number; width: number; height: number };
  metadata?: Record<string, unknown>;
  source: 'webcam' | 'screen';
  timestamp: number;
}
export interface SystemMetricsPayload {
  cpuPercent: number;
  memoryPercent: number;
  diskPercent: number;
  networkUp: number;
  networkDown: number;
  gpuPercent?: number;
  gpuMemoryPercent?: number;
  gpuTempC?: number;
  batteryPercent?: number;
  batteryCharging?: boolean;
  timestamp: number;
}
export interface NotificationPayload {
  level: NotificationLevel;
  title: string;
  message: string;
  id?: string;
  timestamp: number;
  data?: Record<string, unknown>;
  actions?: Array<{ label: string; action: () => void; variant?: 'primary' | 'danger' | 'secondary' }>;
}
export interface SubscribePayload { room: string; }
export interface ApprovalRequestPayload {
  approvalId: string;
  task: string;
  message: string;
  timeout: number;
}
export interface ApprovalResponsePayload {
  approvalId: string;
  approved: boolean;
}
export interface ErrorPayload {
  message: string;
  code: string;
}
"""


def generate_typescript_file(output_path: str) -> None:
    """Generate TypeScript definitions file from protocol."""
    with open(output_path, "w") as f:
        f.write("// Auto-generated from backend/api/ws_protocol.py\n")
        f.write("// DO NOT EDIT MANUALLY\n\n")
        f.write(TYPESCRIPT_DEFINITIONS)


if __name__ == "__main__":
    # Example: generate TypeScript definitions
    import sys
    if len(sys.argv) > 1:
        generate_typescript_file(sys.argv[1])
    else:
        print(TYPESCRIPT_DEFINITIONS)

__all__ = [
    # Enums
    "WSMessageType",
    "AgentStatus",
    "NotificationLevel",

    # Base message
    "WSMessage",

    # Payload types
    "PingPayload",
    "PongPayload",
    "GetStatePayload",
    "StateResponsePayload",
    "ChatPayload",
    "ChatChunkPayload",
    "ChatCompletePayload",
    "ChatResponsePayload",
    "AgentCommandPayload",
    "AgentStatusPayload",
    "VoiceInputPayload",
    "VisionFramePayload",
    "VisionDetectionPayload",
    "SystemMetricsPayload",
    "NotificationPayload",
    "SubscribePayload",
    "ApprovalRequestPayload",
    "ApprovalResponsePayload",
    "ErrorPayload",

    # Helpers
    "create_ping",
    "create_pong",
    "create_chat",
    "create_agent_command",
    "create_subscribe",
    "create_approval_response",
    "create_error",
    "create_response",

    # TypeScript generation
    "generate_typescript_file",
    "TYPESCRIPT_DEFINITIONS",
]