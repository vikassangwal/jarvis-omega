"""
JARVIS OMEGA - Centralized Risk-Based Permission Engine, Privacy Ledger & Security Monitor
===========================================================================================
Authoritative backend security governance layer:
- 25 granular user-controlled permissions (allow / deny / ask / session / timed / scoped)
- 3 Autonomy Modes (maximum_protection, balanced, autonomous) with non-bypassable bounds
- Dynamic 5-level Risk Engine (Level 0..4) evaluated before tool/agent/API execution
- Single-use HMAC-SHA256 approval tokens bound to exact action + params digest + user + session
- Privacy Activity Ledger & Real-time Security Monitoring alerts with secret redaction
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from enum import Enum, IntEnum
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import urlparse

from .network_guard import redact_secrets

logger = logging.getLogger("jarvis.security.governance")


class AutonomyMode(str, Enum):
    """Three user-selectable operational autonomy modes."""

    MAXIMUM_PROTECTION = "maximum_protection"
    BALANCED = "balanced"
    AUTONOMOUS = "autonomous"


class PermissionDecision(str, Enum):
    """Granular rule states for each permission category."""

    ALLOW = "allow"
    DENY = "deny"
    ASK = "ask"
    ALLOW_SESSION = "allow_session"
    ALLOW_TIMED = "allow_timed"
    ALLOW_SCOPED = "allow_scoped"


class RiskLevel(IntEnum):
    """Central 5-tier risk classification (Level 0..4)."""

    READ_ONLY = 0        # Pure read / status / telemetry
    REVERSIBLE = 1       # Ordinary reversible operations within workspace
    SENSITIVE_COMM = 2   # Sensitive data read or external communication / web write
    CONSEQUENTIAL = 3    # Destructive, financial, process/app control, plugin load
    CRITICAL = 4         # Power, security changes, system settings, arbitrary shell


class PermissionCategory(str, Enum):
    """All 25 individual desktop permission controls."""

    CAMERA = "camera"
    MICROPHONE = "microphone"
    SCREEN_RECORDING = "screen_recording"
    FILESYSTEM = "filesystem"
    BROWSER = "browser"
    BROWSER_COOKIES = "browser_cookies"
    INTERNET = "internet"
    LOCAL_NETWORK = "local_network"
    SHELL_COMMANDS = "shell_commands"
    APP_EXECUTION = "app_execution"
    EMAIL = "email"
    SMS_MESSAGING = "sms_messaging"
    WEBHOOKS = "webhooks"
    EXTERNAL_API = "external_api"
    AI_PROVIDER = "ai_provider"
    MEMORY = "memory"
    CLIPBOARD = "clipboard"
    NOTIFICATIONS = "notifications"
    BACKGROUND_AUTOMATION = "background_automation"
    SCHEDULED_TASKS = "scheduled_tasks"
    PLUGINS = "plugins"
    SYSTEM_SETTINGS = "system_settings"
    POWER_MANAGEMENT = "power_management"
    PROCESS_MANAGEMENT = "process_management"
    SENSITIVE_DATA = "sensitive_data"


PERMISSION_METADATA: dict[PermissionCategory, dict[str, Any]] = {
    PermissionCategory.CAMERA: {"label": "Camera Access", "description": "Webcam video capture and visual stream access", "group": "Media & Devices", "default": PermissionDecision.ASK, "min_risk": 2, "risk": 2},
    PermissionCategory.MICROPHONE: {"label": "Microphone Access", "description": "Live audio input capture and voice recognition", "group": "Media & Devices", "default": PermissionDecision.ASK, "min_risk": 2, "risk": 2},
    PermissionCategory.SCREEN_RECORDING: {"label": "Screen Recording & Observation", "description": "Capture desktop screenshots or observe active windows", "group": "Media & Devices", "default": PermissionDecision.ASK, "min_risk": 2, "risk": 2},
    PermissionCategory.FILESYSTEM: {"label": "File & Folder Access", "description": "Read, write, archive, and manage files inside authorized folders", "group": "Files & Data", "default": PermissionDecision.ALLOW_SCOPED, "min_risk": 1, "risk": 1},
    PermissionCategory.BROWSER: {"label": "Browser Access", "description": "Automated navigation, interaction, and page inspection", "group": "Web & Browser", "default": PermissionDecision.ASK, "min_risk": 1, "risk": 1},
    PermissionCategory.BROWSER_COOKIES: {"label": "Browser Cookies & Sessions", "description": "Inspect, modify, or clear website session cookies", "group": "Web & Browser", "default": PermissionDecision.ASK, "min_risk": 2, "risk": 2},
    PermissionCategory.INTERNET: {"label": "Internet & Network Access", "description": "Public web requests, search queries, and external downloads", "group": "Web & Browser", "default": PermissionDecision.ALLOW, "min_risk": 1, "risk": 1},
    PermissionCategory.LOCAL_NETWORK: {"label": "Local Network Access", "description": "Access devices and services on your local subnet", "group": "Web & Browser", "default": PermissionDecision.ASK, "min_risk": 2, "risk": 2},
    PermissionCategory.SHELL_COMMANDS: {"label": "Shell & Terminal Commands", "description": "Execute OS commands, scripts, or terminal utilities", "group": "System & Power", "default": PermissionDecision.ASK, "min_risk": 4, "risk": 4},
    PermissionCategory.APP_EXECUTION: {"label": "Application Install & Execution", "description": "Launch or terminate desktop applications and installers", "group": "System & Power", "default": PermissionDecision.ASK, "min_risk": 3, "risk": 3},
    PermissionCategory.EMAIL: {"label": "Email Reading & Sending", "description": "Read mailbox threads and transmit external email", "group": "Communication", "default": PermissionDecision.ASK, "min_risk": 2, "risk": 2},
    PermissionCategory.SMS_MESSAGING: {"label": "SMS & Chat Messaging", "description": "Send SMS, Discord, Slack, or Telegram messages", "group": "Communication", "default": PermissionDecision.ASK, "min_risk": 2, "risk": 2},
    PermissionCategory.WEBHOOKS: {"label": "Webhook Execution", "description": "Dispatch HTTP webhook payloads to external endpoints", "group": "Communication", "default": PermissionDecision.ASK, "min_risk": 2, "risk": 2},
    PermissionCategory.EXTERNAL_API: {"label": "External API Access", "description": "Call third-party REST/GraphQL external services", "group": "Communication", "default": PermissionDecision.ASK, "min_risk": 2, "risk": 2},
    PermissionCategory.AI_PROVIDER: {"label": "AI Provider Access", "description": "Send inference prompts to configured external AI providers", "group": "AI & Automation", "default": PermissionDecision.ALLOW_SCOPED, "min_risk": 1, "risk": 1},
    PermissionCategory.MEMORY: {"label": "Memory Access & Modification", "description": "Store, search, and prune personal long-term memories", "group": "Files & Data", "default": PermissionDecision.ALLOW, "min_risk": 1, "risk": 1},
    PermissionCategory.CLIPBOARD: {"label": "Clipboard Access", "description": "Read or write OS clipboard contents", "group": "Files & Data", "default": PermissionDecision.ASK, "min_risk": 2, "risk": 2},
    PermissionCategory.NOTIFICATIONS: {"label": "Desktop Notifications", "description": "Display desktop alerts and interactive permission prompts", "group": "Media & Devices", "default": PermissionDecision.ALLOW, "min_risk": 0, "risk": 0},
    PermissionCategory.BACKGROUND_AUTOMATION: {"label": "Background Automation", "description": "Run proactive background workflows and agent pipelines", "group": "AI & Automation", "default": PermissionDecision.ALLOW, "min_risk": 1, "risk": 1},
    PermissionCategory.SCHEDULED_TASKS: {"label": "Scheduled Tasks", "description": "Create or modify recurring background routines", "group": "AI & Automation", "default": PermissionDecision.ASK, "min_risk": 2, "risk": 2},
    PermissionCategory.PLUGINS: {"label": "Plugin Install & Execution", "description": "Install or run isolated plugin extensions", "group": "AI & Automation", "default": PermissionDecision.ASK, "min_risk": 3, "risk": 3},
    PermissionCategory.SYSTEM_SETTINGS: {"label": "System Settings Changes", "description": "Modify host configuration, services, or audio settings", "group": "System & Power", "default": PermissionDecision.ASK, "min_risk": 4, "risk": 4},
    PermissionCategory.POWER_MANAGEMENT: {"label": "Shutdown, Restart & Power", "description": "Lock screen, sleep, hibernate, restart, or shut down host", "group": "System & Power", "default": PermissionDecision.ASK, "min_risk": 4, "risk": 4},
    PermissionCategory.PROCESS_MANAGEMENT: {"label": "Process Management", "description": "Inspect or terminate running OS processes", "group": "System & Power", "default": PermissionDecision.ASK, "min_risk": 3, "risk": 3},
    PermissionCategory.SENSITIVE_DATA: {"label": "Sensitive Data & Credentials", "description": "Configure or access API keys, tokens, and credentials", "group": "Files & Data", "default": PermissionDecision.ASK, "min_risk": 4, "risk": 4},
}


# Mapping of canonical tool names -> (PermissionCategory, base RiskLevel, reversibility, description)
TOOL_RISK_PROFILE: dict[str, tuple[PermissionCategory, RiskLevel, bool, str]] = {
    # System read-only
    "system_info": (PermissionCategory.SYSTEM_SETTINGS, RiskLevel.READ_ONLY, True, "Read host hardware & OS metrics"),
    "process_list": (PermissionCategory.PROCESS_MANAGEMENT, RiskLevel.READ_ONLY, True, "List running host processes"),
    "network_info": (PermissionCategory.LOCAL_NETWORK, RiskLevel.READ_ONLY, True, "Inspect local network interfaces & sockets"),
    "disk_usage": (PermissionCategory.FILESYSTEM, RiskLevel.READ_ONLY, True, "Check filesystem capacity"),
    # System active / destructive
    "process_kill": (PermissionCategory.PROCESS_MANAGEMENT, RiskLevel.CONSEQUENTIAL, False, "Terminate a running OS process"),
    "app_open": (PermissionCategory.APP_EXECUTION, RiskLevel.CONSEQUENTIAL, False, "Launch a desktop application or URL"),
    "app_close": (PermissionCategory.APP_EXECUTION, RiskLevel.CONSEQUENTIAL, False, "Close/terminate a running application"),
    "volume_control": (PermissionCategory.SYSTEM_SETTINGS, RiskLevel.REVERSIBLE, True, "Adjust system audio volume"),
    "screen_capture": (PermissionCategory.SCREEN_RECORDING, RiskLevel.SENSITIVE_COMM, True, "Capture a screen image"),
    "power_control": (PermissionCategory.POWER_MANAGEMENT, RiskLevel.CRITICAL, False, "Shutdown, restart, hibernate, sleep, or lock host"),
    "service_control": (PermissionCategory.SYSTEM_SETTINGS, RiskLevel.CRITICAL, False, "Modify OS service state"),
    # Filesystem
    "file_read": (PermissionCategory.FILESYSTEM, RiskLevel.READ_ONLY, True, "Read file content from authorized workspace"),
    "file_list": (PermissionCategory.FILESYSTEM, RiskLevel.READ_ONLY, True, "List files in authorized workspace"),
    "file_search": (PermissionCategory.FILESYSTEM, RiskLevel.READ_ONLY, True, "Search filenames/text in authorized workspace"),
    "file_info": (PermissionCategory.FILESYSTEM, RiskLevel.READ_ONLY, True, "Inspect file metadata"),
    "file_temp": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Create temporary workspace file"),
    "file_write": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Write file inside authorized workspace"),
    "file_append": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Append to file inside authorized workspace"),
    "file_copy": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Copy file inside workspace"),
    "file_move": (PermissionCategory.FILESYSTEM, RiskLevel.SENSITIVE_COMM, False, "Move/rename file inside workspace"),
    "file_archive": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Create zip/tar archive"),
    "file_extract": (PermissionCategory.FILESYSTEM, RiskLevel.SENSITIVE_COMM, False, "Extract archive into workspace"),
    "file_delete": (PermissionCategory.FILESYSTEM, RiskLevel.CONSEQUENTIAL, False, "Delete file or folder"),
    # Web
    "web_search": (PermissionCategory.INTERNET, RiskLevel.READ_ONLY, True, "Search public web indexes"),
    "fetch_page": (PermissionCategory.INTERNET, RiskLevel.READ_ONLY, True, "Fetch and parse external web page"),
    "fetch_rss": (PermissionCategory.INTERNET, RiskLevel.READ_ONLY, True, "Fetch RSS/Atom feed"),
    # Web & Browser extras
    "extract_content": (PermissionCategory.INTERNET, RiskLevel.READ_ONLY, True, "Extract structured web page fields"),
    "take_screenshot": (PermissionCategory.INTERNET, RiskLevel.REVERSIBLE, True, "Render and screenshot external URL"),
    "download_file": (PermissionCategory.INTERNET, RiskLevel.CONSEQUENTIAL, False, "Download external file into workspace"),
    "browser_navigate": (PermissionCategory.BROWSER, RiskLevel.READ_ONLY, True, "Navigate sandboxed browser to URL"),
    "browser_goto": (PermissionCategory.BROWSER, RiskLevel.READ_ONLY, True, "Navigate sandboxed browser to URL"),
    "browser_extract": (PermissionCategory.BROWSER, RiskLevel.READ_ONLY, True, "Extract content from active page"),
    "browser_screenshot": (PermissionCategory.BROWSER, RiskLevel.READ_ONLY, True, "Capture browser page screenshot"),
    "browser_scroll": (PermissionCategory.BROWSER, RiskLevel.READ_ONLY, True, "Scroll active browser page"),
    "browser_wait": (PermissionCategory.BROWSER, RiskLevel.READ_ONLY, True, "Wait for browser state"),
    "browser_click": (PermissionCategory.BROWSER, RiskLevel.SENSITIVE_COMM, False, "Click interactive element on website"),
    "browser_visual_click": (PermissionCategory.BROWSER, RiskLevel.SENSITIVE_COMM, False, "Visually click element on website"),
    "browser_type": (PermissionCategory.BROWSER, RiskLevel.SENSITIVE_COMM, False, "Type text / form data on website"),
    "browser_fill": (PermissionCategory.BROWSER, RiskLevel.SENSITIVE_COMM, False, "Submit/populate web form field"),
    "browser_select": (PermissionCategory.BROWSER, RiskLevel.SENSITIVE_COMM, False, "Select option on website"),
    "browser_upload": (PermissionCategory.BROWSER, RiskLevel.CONSEQUENTIAL, False, "Upload file from workspace to website"),
    "browser_evaluate": (PermissionCategory.BROWSER, RiskLevel.CONSEQUENTIAL, False, "Execute JavaScript in browser context"),
    "browser_eval": (PermissionCategory.BROWSER, RiskLevel.CONSEQUENTIAL, False, "Execute JavaScript in browser context"),
    "browser_download": (PermissionCategory.BROWSER, RiskLevel.CONSEQUENTIAL, False, "Download website file into workspace"),
    "browser_pdf": (PermissionCategory.BROWSER, RiskLevel.SENSITIVE_COMM, False, "Render active page as workspace PDF"),
    "browser_cookies": (PermissionCategory.BROWSER_COOKIES, RiskLevel.SENSITIVE_COMM, False, "Inspect or modify browser session cookies"),
    "browser_close": (PermissionCategory.BROWSER, RiskLevel.READ_ONLY, True, "Close isolated browser context"),
    # Media
    "audio_info": (PermissionCategory.FILESYSTEM, RiskLevel.READ_ONLY, True, "Inspect audio file metadata"),
    "audio_convert": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Transcode workspace audio"),
    "audio_extract": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Extract audio track from video"),
    "audio_trim": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Trim workspace audio file"),
    "audio_merge": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Concatenate workspace audio files"),
    "audio_normalize": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Normalize workspace audio volume"),
    "video_info": (PermissionCategory.FILESYSTEM, RiskLevel.READ_ONLY, True, "Inspect video file metadata"),
    "video_convert": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Convert workspace video format"),
    "video_trim": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Trim workspace video"),
    "video_extract_frames": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Extract workspace video frames"),
    "video_merge": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Concatenate workspace videos"),
    "video_resize": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Resize workspace video"),
    "image_convert": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Convert workspace image format"),
    "image_resize": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Resize workspace image"),
    "image_crop": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Crop workspace image"),
    "image_filter": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Apply workspace image filter"),
    # Communication
    "email_configure": (PermissionCategory.SENSITIVE_DATA, RiskLevel.CRITICAL, False, "Configure external SMTP/IMAP credentials"),
    "email_send": (PermissionCategory.EMAIL, RiskLevel.CONSEQUENTIAL, False, "Send outbound email to external recipient"),
    "email_send_template": (PermissionCategory.EMAIL, RiskLevel.CONSEQUENTIAL, False, "Send templated outbound email"),
    "sms_configure": (PermissionCategory.SENSITIVE_DATA, RiskLevel.CRITICAL, False, "Configure external SMS API credentials"),
    "sms_send": (PermissionCategory.SMS_MESSAGING, RiskLevel.CONSEQUENTIAL, False, "Send external SMS message"),
    "sms_send_bulk": (PermissionCategory.SMS_MESSAGING, RiskLevel.CRITICAL, False, "Send bulk SMS broadcast"),
    "push_configure": (PermissionCategory.SENSITIVE_DATA, RiskLevel.CRITICAL, False, "Configure FCM/APNs credentials"),
    "push_send_fcm": (PermissionCategory.NOTIFICATIONS, RiskLevel.SENSITIVE_COMM, False, "Send remote FCM push notification"),
    "push_send_apns": (PermissionCategory.NOTIFICATIONS, RiskLevel.SENSITIVE_COMM, False, "Send remote APNs push notification"),
    "webhook_send": (PermissionCategory.WEBHOOKS, RiskLevel.SENSITIVE_COMM, False, "Dispatch outbound HTTP webhook"),
    "webhook_send_batch": (PermissionCategory.WEBHOOKS, RiskLevel.CONSEQUENTIAL, False, "Dispatch batch outbound webhooks"),
    "chat_configure": (PermissionCategory.SENSITIVE_DATA, RiskLevel.CRITICAL, False, "Configure external chat bot tokens"),
    "discord_send": (PermissionCategory.SMS_MESSAGING, RiskLevel.SENSITIVE_COMM, False, "Post message to Discord channel"),
    "slack_send": (PermissionCategory.SMS_MESSAGING, RiskLevel.SENSITIVE_COMM, False, "Post message to Slack channel"),
    "telegram_send": (PermissionCategory.SMS_MESSAGING, RiskLevel.SENSITIVE_COMM, False, "Send Telegram bot message"),
    # Shell / Code execution / Plugins
    "execute_python": (PermissionCategory.SHELL_COMMANDS, RiskLevel.CONSEQUENTIAL, False, "Execute Python code"),
    "execute_javascript": (PermissionCategory.SHELL_COMMANDS, RiskLevel.CONSEQUENTIAL, False, "Execute JavaScript/Node code"),
    "execute_shell": (PermissionCategory.SHELL_COMMANDS, RiskLevel.CRITICAL, False, "Execute OS shell command"),
    "shell_execute": (PermissionCategory.SHELL_COMMANDS, RiskLevel.CRITICAL, False, "Execute OS shell command"),
    "run_shell_command": (PermissionCategory.SHELL_COMMANDS, RiskLevel.CRITICAL, False, "Execute OS shell command"),
    "run_command": (PermissionCategory.SHELL_COMMANDS, RiskLevel.CRITICAL, False, "Execute OS shell command"),
    "execute_command": (PermissionCategory.SHELL_COMMANDS, RiskLevel.CRITICAL, False, "Execute OS shell command"),
    "execute_sql": (PermissionCategory.FILESYSTEM, RiskLevel.SENSITIVE_COMM, False, "Run SQL statement"),
    # GitHub mutating operations
    "github_create_issue": (PermissionCategory.EXTERNAL_API, RiskLevel.SENSITIVE_COMM, False, "Create GitHub issue"),
    "github_create_pr": (PermissionCategory.EXTERNAL_API, RiskLevel.CONSEQUENTIAL, False, "Create GitHub pull request"),
    "github_merge_pr": (PermissionCategory.EXTERNAL_API, RiskLevel.CRITICAL, False, "Merge GitHub pull request"),
    "github_create_comment": (PermissionCategory.EXTERNAL_API, RiskLevel.SENSITIVE_COMM, False, "Post comment on GitHub"),
    "github_push_files": (PermissionCategory.EXTERNAL_API, RiskLevel.CRITICAL, False, "Push file changes to GitHub repository"),
    "github_delete_branch": (PermissionCategory.EXTERNAL_API, RiskLevel.CRITICAL, False, "Delete GitHub branch"),
    # Self-Evolution, Dynamic UI & Local Document RAG
    "mutate_ui": (PermissionCategory.SYSTEM_SETTINGS, RiskLevel.READ_ONLY, True, "Mutate HUD color palette & 3D hologram shape"),
    "reset_ui": (PermissionCategory.SYSTEM_SETTINGS, RiskLevel.READ_ONLY, True, "Reset HUD theme & 3D hologram geometry"),
    "absorb_script": (PermissionCategory.PLUGINS, RiskLevel.CONSEQUENTIAL, False, "AST-validate and absorb workspace script as dynamic skill"),
    "create_new_skill": (PermissionCategory.PLUGINS, RiskLevel.CONSEQUENTIAL, False, "Generate and register new sandboxed skill"),
    "index_document": (PermissionCategory.FILESYSTEM, RiskLevel.REVERSIBLE, True, "Index workspace document into local RAG database"),
    "ask_documents": (PermissionCategory.FILESYSTEM, RiskLevel.READ_ONLY, True, "Search & answer questions from indexed workspace documents"),
    "repo_doctor": (PermissionCategory.FILESYSTEM, RiskLevel.READ_ONLY, True, "Run Python AST syntax & dependency health diagnostic"),
}

_SENSITIVE_PARAM_KEYWORDS = (
    "password", "passwd", "secret", "api_key", "token", "private_key",
    "credential", "cookie", "session", "ssn", "credit_card",
    ".ssh", ".env", "id_rsa", "appdata", "system32", "wallet",
)
_DESTRUCTIVE_WORDS = ("delete", "erase", "wipe", "purge", "destroy", "drop", "format", "shutdown", "restart", "kill")


@dataclass
class PermissionRule:
    """User-configured permission rule for a single capability."""

    category: PermissionCategory
    decision: PermissionDecision
    expires_at: Optional[float] = None
    session_id: Optional[str] = None
    allowed_scopes: list[str] = field(default_factory=list)
    updated_at: float = field(default_factory=time.time)
    updated_by: str = "system"
    note: str = ""

    def is_expired(self, now: float | None = None) -> bool:
        if self.decision == PermissionDecision.ALLOW_TIMED and self.expires_at is not None:
            return (now or time.time()) >= self.expires_at
        return False

    def to_dict(self) -> dict[str, Any]:
        meta = PERMISSION_METADATA.get(self.category, {})
        return {
            "category": self.category.value,
            "label": meta.get("label", self.category.value),
            "decision": self.decision.value,
            "expires_at": self.expires_at,
            "session_id": self.session_id,
            "allowed_scopes": list(self.allowed_scopes),
            "updated_at": self.updated_at,
            "updated_by": self.updated_by,
            "note": self.note,
            "expired": self.is_expired(),
        }


@dataclass
class RiskAssessment:
    """Detailed risk and policy evaluation result."""

    allowed: bool
    requires_approval: bool
    category: PermissionCategory
    risk_level: RiskLevel
    risk_score: int
    decision: PermissionDecision
    autonomy_mode: AutonomyMode
    reason: str
    target_scope: str = ""
    what: str = ""
    why: str = ""
    data_accessed: str = ""
    risks: list[str] = field(default_factory=list)
    reversible: bool = True
    recurring_eligible: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "requires_approval": self.requires_approval,
            "category": self.category.value,
            "risk_level": int(self.risk_level),
            "risk_level_label": self.risk_level.name,
            "risk_score": self.risk_score,
            "decision": self.decision.value,
            "autonomy_mode": self.autonomy_mode.value,
            "reason": self.reason,
            "target_scope": self.target_scope,
            "what": self.what,
            "why": self.why,
            "data_accessed": self.data_accessed,
            "risks": list(self.risks),
            "reversible": self.reversible,
            "recurring_eligible": self.recurring_eligible,
        }


@dataclass
class PendingApprovalRecord:
    """Short-lived single-use approval prompt bound to exact action/params/user/session."""

    approval_id: str
    nonce: str
    signature: str
    user_id: str
    session_id: str
    action: str
    params_digest: str
    category: PermissionCategory
    risk_level: RiskLevel
    target_scope: str
    what: str
    why: str
    data_accessed: str
    risks: list[str]
    recurring_eligible: bool
    created_at: float
    expires_at: float
    status: str = "pending"  # pending | approved | denied | expired
    grant_mode: str = "once"  # once | session | scope
    resolved_at: Optional[float] = None
    consumed: bool = False

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "approval_id": self.approval_id,
            "task": self.what,
            "action": self.action,
            "message": self.what,
            "why": self.why,
            "target": self.target_scope,
            "target_scope": self.target_scope,
            "data_accessed": self.data_accessed,
            "risks": list(self.risks),
            "risk_level": int(self.risk_level),
            "risk_level_label": self.risk_level.name,
            "category": self.category.value,
            "permission_category": self.category.value,
            "recurring": self.recurring_eligible,
            "recurring_eligible": self.recurring_eligible,
            "user_id": self.user_id,
            "session_id": self.session_id,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "timeout": max(0, int(self.expires_at - time.time())),
            "status": self.status,
        }


def compute_params_digest(params: dict[str, Any] | None) -> str:
    """Deterministic SHA-256 digest of canonicalized tool/action parameters."""
    clean = params or {}
    canonical = json.dumps(clean, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _extract_target_scope(action: str, params: dict[str, Any] | None) -> str:
    """Extract canonical target scope (path / domain / app / recipient) from params."""
    p = params or {}
    for key in ("url", "endpoint", "base_url"):
        val = p.get(key)
        if isinstance(val, str) and val.strip():
            parsed = urlparse(val.strip())
            if parsed.hostname:
                return parsed.hostname.lower()
            return val.strip()[:200]
    for key in ("path", "output", "src", "dst", "input", "archive", "file", "folder"):
        val = p.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()[:240]
    for key in ("app", "service", "command", "to", "channel_id", "channel", "chat_id"):
        val = p.get(key)
        if isinstance(val, list) and val:
            return ", ".join(str(x) for x in val[:3])
        if isinstance(val, str) and val.strip():
            return val.strip()[:200]
    if isinstance(p.get("pid"), int):
        return f"pid:{p['pid']}"
    return action


def _scope_matches(pattern: str, target_scope: str) -> bool:
    """Verify whether target_scope is explicitly covered by a configured scope pattern."""
    pat = (pattern or "").strip()
    tgt = (target_scope or "").strip()
    if not pat or not tgt:
        return False
    if pat == tgt:
        return True
    pat_lower = pat.lower()
    tgt_lower = tgt.lower()
    # Domain suffix match: *.example.com or example.com matches sub.example.com
    if pat_lower.startswith("*."):
        suffix = pat_lower[1:]  # .example.com
        if tgt_lower.endswith(suffix) or tgt_lower == pat_lower[2:]:
            return True
    elif "." in pat_lower and "/" not in pat_lower and "\\" not in pat_lower:
        if tgt_lower == pat_lower or tgt_lower.endswith(f".{pat_lower}"):
            return True
    # Directory containment match (anchoring safe relative paths inside active workspace)
    try:
        pat_path = Path(pat).resolve(strict=False)
        raw_tgt = Path(tgt)
        if not raw_tgt.is_absolute():
            from tools.builtin.file_tools import get_workspace
            ws_root = get_workspace().workspace_root.resolve(strict=False)
            tgt_path = (ws_root / raw_tgt).resolve(strict=False)
            # Treat active isolated test/workspace root symmetrically with default workspace
            if pat_path == (Path.home() / ".vega" / "workspace").resolve(strict=False):
                pat_path = ws_root
        else:
            tgt_path = raw_tgt.resolve(strict=False)
        if tgt_path == pat_path or tgt_path.is_relative_to(pat_path):
            return True
    except Exception:
        pass
    return False


class SecurityGovernanceEngine:
    """
    Central Security, Permission, Autonomy, Privacy, Approval, and Monitoring Engine.
    Never trusts an AI agent parameter to skip checks.
    """

    def __init__(
        self,
        storage_path: str | Path | None = None,
        hmac_secret: str | None = None,
    ):
        default_dir = Path(os.getenv("JARVIS_DATA_DIR", "./data"))
        self.storage_path = Path(storage_path or (default_dir / "security_policy.json"))
        self._hmac_secret = (
            hmac_secret
            or os.getenv("JWT_SECRET", "")
            or os.getenv("JARVIS_API_KEY", "")
            or secrets.token_urlsafe(32)
        ).encode("utf-8")

        self._lock = threading.RLock()
        self._autonomy_mode: AutonomyMode = AutonomyMode.BALANCED
        self._data_retention_days: int = 30
        self._data_minimization: bool = True
        self._rules: dict[PermissionCategory, PermissionRule] = {}
        self._permission_history: deque[dict[str, Any]] = deque(maxlen=500)
        self._security_events: deque[dict[str, Any]] = deque(maxlen=500)
        self._privacy_events: deque[dict[str, Any]] = deque(maxlen=500)
        self._pending_approvals: dict[str, PendingApprovalRecord] = {}
        self._approval_futures: dict[str, asyncio.Future[bool]] = {}
        self._consumed_tokens: deque[str] = deque(maxlen=1000)
        self._failed_auth_tracker: dict[str, deque[float]] = {}
        self._approval_denial_tracker: dict[str, deque[float]] = {}
        self._alert_callbacks: list[Callable[[dict[str, Any]], Awaitable[None]]] = []
        self._approval_callbacks: list[Callable[[dict[str, Any]], Awaitable[None]]] = []

        self._init_default_rules()
        self._load_policy()

    def _init_default_rules(self) -> None:
        for cat, meta in PERMISSION_METADATA.items():
            default_scopes = [str((Path.home() / ".vega" / "workspace").resolve(strict=False))] if cat == PermissionCategory.FILESYSTEM else []
            self._rules[cat] = PermissionRule(
                category=cat,
                decision=meta["default"],
                allowed_scopes=default_scopes,
                updated_by="default",
            )

    def _load_policy(self) -> None:
        if not self.storage_path.exists():
            return
        try:
            raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
            mode_val = raw.get("autonomy_mode")
            if mode_val:
                self._autonomy_mode = AutonomyMode(mode_val)
            self._data_retention_days = max(1, min(365, int(raw.get("data_retention_days", 30))))
            self._data_minimization = bool(raw.get("data_minimization", True))
            for item in raw.get("rules", []):
                try:
                    cat = PermissionCategory(item["category"])
                    dec = PermissionDecision(item["decision"])
                    # Session-scoped permissions never persist across restarts
                    if dec == PermissionDecision.ALLOW_SESSION:
                        dec = PermissionDecision.ASK
                    rule = PermissionRule(
                        category=cat,
                        decision=dec,
                        expires_at=item.get("expires_at"),
                        session_id=None,
                        allowed_scopes=list(item.get("allowed_scopes") or []),
                        updated_at=float(item.get("updated_at") or time.time()),
                        updated_by=str(item.get("updated_by") or "persisted"),
                        note=str(item.get("note") or ""),
                    )
                    if rule.is_expired():
                        rule.decision = PermissionDecision.ASK
                        rule.expires_at = None
                    self._rules[cat] = rule
                except Exception:
                    continue
        except Exception as exc:
            logger.warning("Failed loading security policy from %s: %s", self.storage_path, redact_secrets(str(exc)))

    def _save_policy(self) -> None:
        try:
            self.storage_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "autonomy_mode": self._autonomy_mode.value,
                "data_retention_days": self._data_retention_days,
                "data_minimization": self._data_minimization,
                "rules": [r.to_dict() for r in self._rules.values()],
            }
            self.storage_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            try:
                os.chmod(self.storage_path, 0o600)
            except OSError:
                pass
        except Exception as exc:
            logger.warning("Failed persisting security policy: %s", redact_secrets(str(exc)))

    # ------------------------------------------------------------------
    # Policy Configuration & Revocation API
    # ------------------------------------------------------------------

    def get_autonomy_mode(self) -> AutonomyMode:
        with self._lock:
            return self._autonomy_mode

    def set_autonomy_mode(self, mode: AutonomyMode | str, actor: str = "user") -> AutonomyMode:
        resolved = mode if isinstance(mode, AutonomyMode) else AutonomyMode(str(mode).strip().lower())
        with self._lock:
            prev = self._autonomy_mode
            self._autonomy_mode = resolved
            self._save_policy()
            self._permission_history.appendleft({
                "id": str(uuid.uuid4())[:12],
                "timestamp": time.time(),
                "actor": actor,
                "action": "autonomy_mode_changed",
                "previous": prev.value,
                "current": resolved.value,
            })
        self.record_security_event(
            event_type="autonomy_mode_changed",
            severity="info" if resolved != AutonomyMode.AUTONOMOUS else "medium",
            message=f"Autonomy mode changed from {prev.value} to {resolved.value} by {actor}",
            recommendation="Verify permission scopes match your comfort level when using autonomous mode.",
        )
        return resolved

    def set_privacy_settings(
        self,
        *,
        data_retention_days: int | None = None,
        data_minimization: bool | None = None,
        actor: str = "user",
    ) -> dict[str, Any]:
        with self._lock:
            if data_retention_days is not None:
                self._data_retention_days = max(1, min(365, int(data_retention_days)))
            if data_minimization is not None:
                self._data_minimization = bool(data_minimization)
            self._save_policy()
            self._permission_history.appendleft({
                "id": str(uuid.uuid4())[:12],
                "timestamp": time.time(),
                "actor": actor,
                "action": "privacy_settings_updated",
                "data_retention_days": self._data_retention_days,
                "data_minimization": self._data_minimization,
            })
            return {
                "data_retention_days": self._data_retention_days,
                "data_minimization": self._data_minimization,
            }

    def get_rule(self, category: PermissionCategory | str) -> PermissionRule:
        cat = category if isinstance(category, PermissionCategory) else PermissionCategory(str(category))
        with self._lock:
            rule = self._rules[cat]
            if rule.is_expired():
                rule.decision = PermissionDecision.ASK
                rule.expires_at = None
                rule.updated_at = time.time()
                rule.updated_by = "expiration"
                self._save_policy()
            return rule

    def set_permission(
        self,
        category: PermissionCategory | str,
        decision: PermissionDecision | str,
        *,
        duration_seconds: float | None = None,
        session_id: str | None = None,
        allowed_scopes: list[str] | None = None,
        actor: str = "user",
        note: str = "",
    ) -> PermissionRule:
        cat = category if isinstance(category, PermissionCategory) else PermissionCategory(str(category))
        dec = decision if isinstance(decision, PermissionDecision) else PermissionDecision(str(decision))
        now = time.time()
        expires_at = (now + max(1.0, float(duration_seconds))) if dec == PermissionDecision.ALLOW_TIMED and duration_seconds else None
        clean_scopes = [str(s).strip() for s in (allowed_scopes or []) if str(s).strip()]

        with self._lock:
            prev = self._rules.get(cat)
            rule = PermissionRule(
                category=cat,
                decision=dec,
                expires_at=expires_at,
                session_id=session_id if dec == PermissionDecision.ALLOW_SESSION else None,
                allowed_scopes=clean_scopes if clean_scopes else (list(prev.allowed_scopes) if prev and dec == PermissionDecision.ALLOW_SCOPED else clean_scopes),
                updated_at=now,
                updated_by=actor,
                note=note,
            )
            self._rules[cat] = rule
            self._save_policy()
            self._permission_history.appendleft({
                "id": str(uuid.uuid4())[:12],
                "timestamp": now,
                "actor": actor,
                "category": cat.value,
                "action": "permission_updated",
                "previous_decision": prev.decision.value if prev else None,
                "decision": dec.value,
                "expires_at": expires_at,
                "session_id": rule.session_id,
                "allowed_scopes": list(rule.allowed_scopes),
            })
        return rule

    def revoke_permission(self, category: PermissionCategory | str, actor: str = "user") -> PermissionRule:
        """Immediately revoke granted permission back to strict ASK (or DENY if desired)."""
        return self.set_permission(
            category=category,
            decision=PermissionDecision.ASK,
            allowed_scopes=[],
            actor=actor,
            note="Revoked",
        )

    def list_permissions(self) -> dict[str, Any]:
        with self._lock:
            now = time.time()
            rules_out: list[dict[str, Any]] = []
            dirty = False
            for cat in PermissionCategory:
                rule = self._rules[cat]
                if rule.is_expired(now):
                    rule.decision = PermissionDecision.ASK
                    rule.expires_at = None
                    rule.updated_at = now
                    dirty = True
                rules_out.append(rule.to_dict())
            if dirty:
                self._save_policy()
            return {
                "autonomy_mode": self._autonomy_mode.value,
                "data_retention_days": self._data_retention_days,
                "data_minimization": self._data_minimization,
                "permissions": rules_out,
                "history": list(self._permission_history)[:100],
            }

    # ------------------------------------------------------------------
    # Dynamic Risk Assessment Engine
    # ------------------------------------------------------------------

    def assess_action(
        self,
        action: str,
        params: dict[str, Any] | None = None,
        *,
        category: PermissionCategory | str | None = None,
        user_id: str = "dev_local",
        session_id: str = "default",
        target_scope: str | None = None,
        why: str = "",
        requires_approval_hint: bool = False,
    ) -> RiskAssessment:
        """
        Evaluate risk level (0..4) and effective policy decision for an operation.
        """
        clean_params = params or {}
        profile = TOOL_RISK_PROFILE.get(action)
        if profile:
            inferred_cat, base_risk, reversible, default_what = profile
        else:
            inferred_cat = PermissionCategory.BACKGROUND_AUTOMATION
            base_risk = RiskLevel.CONSEQUENTIAL if requires_approval_hint else RiskLevel.REVERSIBLE
            reversible = not any(w in action.lower() for w in _DESTRUCTIVE_WORDS)
            default_what = f"Execute action '{action}'"

        resolved_cat = (
            category
            if isinstance(category, PermissionCategory)
            else (PermissionCategory(category) if isinstance(category, str) else inferred_cat)
        )
        scope = target_scope or _extract_target_scope(action, clean_params)

        # Escalate risk if parameters touch sensitive files, bulk targets, or secrets
        serialized_params = json.dumps(clean_params, default=str).lower()
        effective_risk = base_risk
        risks: list[str] = []

        if any(kw in serialized_params for kw in _SENSITIVE_PARAM_KEYWORDS):
            effective_risk = max(effective_risk, RiskLevel.CRITICAL)
            resolved_cat = PermissionCategory.SENSITIVE_DATA if resolved_cat != PermissionCategory.SHELL_COMMANDS else resolved_cat
            risks.append("Parameters reference sensitive credentials or protected system paths.")
        if any(w in action.lower() or w in serialized_params for w in _DESTRUCTIVE_WORDS):
            effective_risk = max(effective_risk, RiskLevel.CONSEQUENTIAL)
            reversible = False
            risks.append("Operation modifies or deletes data and may not be reversible.")
        if clean_params.get("recursive") is True:
            effective_risk = max(effective_risk, RiskLevel.CONSEQUENTIAL)
            risks.append("Recursive operation affects multiple files or folders.")
        if resolved_cat in (
            PermissionCategory.EMAIL,
            PermissionCategory.SMS_MESSAGING,
            PermissionCategory.WEBHOOKS,
            PermissionCategory.EXTERNAL_API,
        ):
            risks.append(f"Transmits data externally via {resolved_cat.value} to '{scope}'.")
        if resolved_cat in (PermissionCategory.SHELL_COMMANDS, PermissionCategory.POWER_MANAGEMENT, PermissionCategory.PLUGINS):
            risks.append("Executes privileged or native code on host system.")
        if not risks:
            risks.append(f"Standard {resolved_cat.value} operation at risk level {int(effective_risk)}.")

        if requires_approval_hint and effective_risk < RiskLevel.SENSITIVE_COMM:
            effective_risk = RiskLevel.SENSITIVE_COMM

        risk_score = min(100, int(effective_risk) * 23 + (8 if not reversible else 0) + (5 if len(risks) > 1 else 0))

        with self._lock:
            mode = self._autonomy_mode
            rule = self.get_rule(resolved_cat)
            now = time.time()

            # Check explicit user permission rule
            if rule.decision == PermissionDecision.DENY:
                return RiskAssessment(
                    allowed=False,
                    requires_approval=False,
                    category=resolved_cat,
                    risk_level=effective_risk,
                    risk_score=risk_score,
                    decision=rule.decision,
                    autonomy_mode=mode,
                    reason=f"Permission '{resolved_cat.value}' is explicitly denied by user policy.",
                    target_scope=scope,
                    what=default_what,
                    why=why or f"Triggered by '{action}'",
                    data_accessed=f"{resolved_cat.value}: {scope}",
                    risks=risks,
                    reversible=reversible,
                    recurring_eligible=effective_risk < RiskLevel.CRITICAL,
                )

            rule_allows = False
            if rule.decision == PermissionDecision.ALLOW:
                rule_allows = True
            elif rule.decision == PermissionDecision.ALLOW_SESSION:
                rule_allows = (not rule.session_id) or (rule.session_id == session_id)
            elif rule.decision == PermissionDecision.ALLOW_TIMED:
                rule_allows = rule.expires_at is None or now < rule.expires_at
            elif rule.decision == PermissionDecision.ALLOW_SCOPED:
                rule_allows = any(_scope_matches(pat, scope) for pat in rule.allowed_scopes)

            # Enforce Three Autonomy Modes strictly on top of user rule:
            needs_approval = False
            reason = "Authorized by policy"

            if mode == AutonomyMode.MAXIMUM_PROTECTION:
                if effective_risk >= RiskLevel.REVERSIBLE or not rule_allows:
                    if not (
                        rule.decision in (PermissionDecision.ALLOW_SESSION, PermissionDecision.ALLOW_TIMED)
                        and rule_allows
                        and effective_risk <= RiskLevel.SENSITIVE_COMM
                    ):
                        needs_approval = effective_risk > RiskLevel.READ_ONLY or not rule_allows
                        reason = "Mode A (Maximum Protection): user approval required for action."
            elif mode == AutonomyMode.BALANCED:
                if effective_risk >= RiskLevel.CONSEQUENTIAL:
                    if not (
                        rule.decision in (PermissionDecision.ALLOW, PermissionDecision.ALLOW_SESSION, PermissionDecision.ALLOW_TIMED)
                        and rule_allows
                        and effective_risk == RiskLevel.CONSEQUENTIAL
                        and resolved_cat not in (PermissionCategory.POWER_MANAGEMENT, PermissionCategory.SENSITIVE_DATA, PermissionCategory.SHELL_COMMANDS)
                    ):
                        needs_approval = True
                        reason = f"Mode B (Balanced Autonomy): Risk Level {int(effective_risk)} requires confirmation."
                elif effective_risk == RiskLevel.SENSITIVE_COMM:
                    if not rule_allows:
                        needs_approval = True
                        reason = f"Mode B (Balanced Autonomy): permission '{resolved_cat.value}' requires confirmation for '{scope}'."
                elif not rule_allows and effective_risk >= RiskLevel.REVERSIBLE:
                    needs_approval = True
                    reason = f"Permission '{resolved_cat.value}' is set to ask/scoped."
            elif mode == AutonomyMode.AUTONOMOUS:
                # Autonomous mode STILL NEVER provides an unrestricted master bypass:
                # Level 4 CRITICAL, SENSITIVE_DATA, POWER_MANAGEMENT, SHELL_COMMANDS without explicit grant,
                # or unapproved scope always require approval.
                if effective_risk >= RiskLevel.CRITICAL or resolved_cat in (
                    PermissionCategory.SENSITIVE_DATA,
                    PermissionCategory.POWER_MANAGEMENT,
                ):
                    needs_approval = True
                    reason = "Mode C safety invariant: critical / sensitive data operations cannot auto-bypass."
                elif not rule_allows and effective_risk >= RiskLevel.SENSITIVE_COMM:
                    needs_approval = True
                    reason = f"Mode C: target '{scope}' is outside granted scopes for '{resolved_cat.value}'."

            return RiskAssessment(
                allowed=not needs_approval,
                requires_approval=needs_approval,
                category=resolved_cat,
                risk_level=effective_risk,
                risk_score=risk_score,
                decision=rule.decision,
                autonomy_mode=mode,
                reason=reason,
                target_scope=scope,
                what=default_what,
                why=why or f"Requested by action '{action}'",
                data_accessed=f"{resolved_cat.value} ({scope})",
                risks=risks,
                reversible=reversible,
                recurring_eligible=effective_risk < RiskLevel.CRITICAL,
            )

    # ------------------------------------------------------------------
    # Single-Use Approval Token Workflow
    # ------------------------------------------------------------------

    def _sign_token(
        self,
        approval_id: str,
        nonce: str,
        user_id: str,
        session_id: str,
        action: str,
        params_digest: str,
        expires_at: float,
    ) -> str:
        msg = f"{approval_id}|{nonce}|{user_id}|{session_id}|{action}|{params_digest}|{int(expires_at)}".encode("utf-8")
        return hmac.new(self._hmac_secret, msg, hashlib.sha256).hexdigest()

    def create_approval_request(
        self,
        assessment: RiskAssessment,
        action: str,
        params: dict[str, Any] | None = None,
        *,
        user_id: str = "dev_local",
        session_id: str = "default",
        ttl_seconds: float = 180.0,
    ) -> PendingApprovalRecord:
        now = time.time()
        approval_id = f"apr_{uuid.uuid4().hex[:16]}"
        nonce = secrets.token_urlsafe(16)
        params_digest = compute_params_digest(params)
        expires_at = now + max(15.0, min(600.0, float(ttl_seconds)))
        sig = self._sign_token(approval_id, nonce, user_id, session_id, action, params_digest, expires_at)

        rec = PendingApprovalRecord(
            approval_id=approval_id,
            nonce=nonce,
            signature=sig,
            user_id=user_id,
            session_id=session_id,
            action=action,
            params_digest=params_digest,
            category=assessment.category,
            risk_level=assessment.risk_level,
            target_scope=assessment.target_scope,
            what=assessment.what,
            why=assessment.why,
            data_accessed=assessment.data_accessed,
            risks=list(assessment.risks),
            recurring_eligible=assessment.recurring_eligible,
            created_at=now,
            expires_at=expires_at,
        )
        with self._lock:
            self._pending_approvals[approval_id] = rec
        return rec

    def register_approval_notifier(self, callback: Callable[[dict[str, Any]], Awaitable[None]]) -> None:
        self._approval_callbacks.append(callback)

    def register_alert_notifier(self, callback: Callable[[dict[str, Any]], Awaitable[None]]) -> None:
        self._alert_callbacks.append(callback)

    async def request_and_wait_approval(
        self,
        assessment: RiskAssessment,
        action: str,
        params: dict[str, Any] | None = None,
        *,
        user_id: str = "dev_local",
        session_id: str = "default",
        timeout: float = 60.0,
    ) -> tuple[bool, Optional[str], str]:
        """
        Issue a smart notification/dialog approval request and fail closed on timeout.
        Returns ``(approved, minted_single_use_token, reason)``.
        """
        rec = self.create_approval_request(
            assessment,
            action,
            params,
            user_id=user_id,
            session_id=session_id,
            ttl_seconds=max(timeout + 30.0, 120.0),
        )
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[bool] = loop.create_future()
        with self._lock:
            self._approval_futures[rec.approval_id] = fut

        payload = rec.to_public_dict()
        for cb in list(self._approval_callbacks):
            try:
                await cb(payload)
            except Exception as exc:
                logger.warning("Approval callback failed: %s", redact_secrets(str(exc)))

        try:
            approved = await asyncio.wait_for(fut, timeout=timeout)
            if approved is True:
                return True, f"{rec.approval_id}.{rec.nonce}.{rec.signature}", "Approved by user"
            return False, None, "Denied by user"
        except asyncio.TimeoutError:
            with self._lock:
                self._approval_futures.pop(rec.approval_id, None)
                rec.status = "expired"
                rec.resolved_at = time.time()
            self.record_security_event(
                event_type="approval_timeout_fail_closed",
                severity="medium",
                message=f"Approval request '{rec.approval_id}' for '{action}' timed out and failed closed.",
                recommendation="Review pending approvals in Security & Privacy Center.",
                user_id=user_id,
            )
            return False, None, "Approval timed out (fail-closed)"

    def resolve_approval(
        self,
        approval_id: str,
        approved: Any,
        *,
        user_id: str | None = None,
        grant_mode: str = "once",
    ) -> tuple[bool, str]:
        """Resolve a pending approval using strict boolean validation."""
        if type(approved) is not bool:
            raise ValueError("Approval decision must be a strict JSON boolean (true or false)")

        clean_mode = (grant_mode or "once").strip().lower()
        if clean_mode not in ("once", "session", "scope"):
            raise ValueError("grant_mode must be 'once', 'session', or 'scope'")

        with self._lock:
            rec = self._pending_approvals.get(approval_id)
            if rec is None:
                return False, "Approval request not found"
            if user_id and not hmac.compare_digest(rec.user_id, user_id):
                self.record_security_event(
                    event_type="cross_user_approval_attempt",
                    severity="high",
                    message=f"User '{user_id}' attempted to resolve approval '{approval_id}' owned by '{rec.user_id}'.",
                    recommendation="Investigate unauthorized session access immediately.",
                    user_id=user_id,
                )
                return False, "Forbidden: approval belongs to another user"
            if rec.status != "pending":
                return False, f"Approval already {rec.status}"
            if time.time() > rec.expires_at:
                rec.status = "expired"
                rec.resolved_at = time.time()
                return False, "Approval request expired"

            rec.status = "approved" if approved else "denied"
            rec.grant_mode = clean_mode
            rec.resolved_at = time.time()

            if approved:
                if clean_mode == "session":
                    self.set_permission(
                        rec.category,
                        PermissionDecision.ALLOW_SESSION,
                        session_id=rec.session_id,
                        actor=user_id or rec.user_id,
                        note=f"Approved for session via {rec.approval_id}",
                    )
                elif clean_mode == "scope" and rec.recurring_eligible and rec.target_scope:
                    existing = self.get_rule(rec.category)
                    merged_scopes = list(dict.fromkeys([*existing.allowed_scopes, rec.target_scope]))
                    self.set_permission(
                        rec.category,
                        PermissionDecision.ALLOW_SCOPED,
                        allowed_scopes=merged_scopes,
                        actor=user_id or rec.user_id,
                        note=f"Scoped allow added via {rec.approval_id}",
                    )
            else:
                self._track_denial(user_id or rec.user_id)

            fut = self._approval_futures.pop(approval_id, None)
            if fut and not fut.done():
                fut.set_result(approved)

            self._permission_history.appendleft({
                "id": str(uuid.uuid4())[:12],
                "timestamp": rec.resolved_at,
                "actor": user_id or rec.user_id,
                "category": rec.category.value,
                "action": "approval_resolved",
                "approval_id": approval_id,
                "approved": approved,
                "grant_mode": clean_mode,
                "target_scope": rec.target_scope,
            })
            return True, rec.status

    def verify_and_consume_approval_token(
        self,
        token: str,
        *,
        action: str,
        params: dict[str, Any] | None = None,
        user_id: str | None = None,
        session_id: str | None = None,
    ) -> tuple[bool, str]:
        """Verify and consume a single-use approval token bound to exact action + params + user + session."""
        if not token or not isinstance(token, str):
            return False, "Missing approval token"
        parts = token.strip().split(".")
        if len(parts) != 3:
            self.record_security_event(
                event_type="forged_approval_token",
                severity="high",
                message="Malformed approval token presented.",
                recommendation="Reject request and audit caller.",
                user_id=user_id,
            )
            return False, "Malformed approval token"

        approval_id, nonce, sig = parts
        params_digest = compute_params_digest(params)

        with self._lock:
            rec = self._pending_approvals.get(approval_id)
            if rec is None:
                return False, "Unknown or expired approval token"
            if rec.consumed or token in self._consumed_tokens:
                self.record_security_event(
                    event_type="approval_token_replay",
                    severity="high",
                    message=f"Replay detected for consumed approval token '{approval_id}'.",
                    recommendation="Investigate automation loop or token replay attack.",
                    user_id=user_id or rec.user_id,
                )
                return False, "Approval token has already been used (replay blocked)"
            if rec.status != "approved":
                return False, f"Approval token status is '{rec.status}', not 'approved'"
            if time.time() > rec.expires_at:
                rec.status = "expired"
                return False, "Approval token expired"
            if not hmac.compare_digest(nonce, rec.nonce):
                return False, "Invalid approval nonce"
            if rec.action != action:
                return False, "Approval token action mismatch"
            if not hmac.compare_digest(params_digest, rec.params_digest):
                self.record_security_event(
                    event_type="approval_params_mismatch",
                    severity="high",
                    message=f"Approval token '{approval_id}' parameters do not match signed digest.",
                    recommendation="Block execution and prompt user cleanly for modified parameters.",
                    user_id=user_id or rec.user_id,
                )
                return False, "Approval token parameters do not match approved operation"
            if user_id and not hmac.compare_digest(rec.user_id, user_id):
                return False, "Approval token user mismatch"
            if session_id and not hmac.compare_digest(rec.session_id, session_id):
                return False, "Approval token session mismatch"

            expected_sig = self._sign_token(
                rec.approval_id,
                rec.nonce,
                rec.user_id,
                rec.session_id,
                rec.action,
                rec.params_digest,
                rec.expires_at,
            )
            if not hmac.compare_digest(expected_sig, sig) or not hmac.compare_digest(rec.signature, sig):
                self.record_security_event(
                    event_type="forged_approval_token",
                    severity="critical",
                    message=f"Forged approval token signature rejected for '{approval_id}'.",
                    recommendation="Rotate secrets and inspect unauthorized local callers.",
                    user_id=user_id,
                )
                return False, "Invalid approval token signature"

            rec.consumed = True
            self._consumed_tokens.append(token)
            return True, "Approval token verified"

    def get_approval_token(self, approval_id: str, *, user_id: str | None = None) -> str | None:
        """Return signed single-use token if approval_id is approved for caller and unconsumed."""
        with self._lock:
            rec = self._pending_approvals.get(approval_id)
            if rec is None or rec.status != "approved" or rec.consumed:
                return None
            if user_id and not hmac.compare_digest(rec.user_id, user_id):
                return None
            if time.time() > rec.expires_at:
                rec.status = "expired"
                return None
            return f"{rec.approval_id}.{rec.nonce}.{rec.signature}"

    def list_pending_approvals(self, user_id: str | None = None) -> list[dict[str, Any]]:
        now = time.time()
        out: list[dict[str, Any]] = []
        with self._lock:
            for rec in self._pending_approvals.values():
                if rec.status == "pending" and now > rec.expires_at:
                    rec.status = "expired"
                if rec.status == "pending":
                    if user_id and not hmac.compare_digest(rec.user_id, user_id):
                        continue
                    out.append(rec.to_public_dict())
        out.sort(key=lambda x: x["created_at"], reverse=True)
        return out

    # ------------------------------------------------------------------
    # Continuous Security Monitoring & Privacy Activity Ledger
    # ------------------------------------------------------------------

    def _track_denial(self, actor: str) -> None:
        now = time.time()
        dq = self._approval_denial_tracker.setdefault(actor, deque(maxlen=20))
        dq.append(now)
        while dq and now - dq[0] > 300:
            dq.popleft()
        if len(dq) >= 3:
            self.record_security_event(
                event_type="repeated_approval_failures",
                severity="high",
                message=f"3+ approval rejections recorded for '{actor}' within 5 minutes.",
                recommendation="Switch to Maximum Protection mode or review active agents/plugins.",
                user_id=actor,
            )

    def record_auth_failure(self, identifier: str, reason: str = "invalid_credentials") -> None:
        now = time.time()
        with self._lock:
            dq = self._failed_auth_tracker.setdefault(identifier, deque(maxlen=30))
            dq.append(now)
            while dq and now - dq[0] > 300:
                dq.popleft()
            count = len(dq)
        if count >= 3:
            self.record_security_event(
                event_type="repeated_failed_auth",
                severity="high",
                message=f"{count} failed authentication attempts from '{identifier}' ({reason}).",
                recommendation="Check network exposure, enforce rate limiting, and rotate credentials if unexpected.",
            )

    def record_security_event(
        self,
        *,
        event_type: str,
        severity: str,
        message: str,
        recommendation: str = "",
        category: str | None = None,
        user_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        entry = {
            "id": f"sec_{uuid.uuid4().hex[:12]}",
            "timestamp": time.time(),
            "event_type": event_type,
            "severity": severity,
            "category": category or "security",
            "user_id": user_id or "system",
            "message": redact_secrets(message),
            "recommendation": recommendation,
            "metadata": {k: redact_secrets(str(v)) for k, v in (metadata or {}).items()},
        }
        with self._lock:
            self._security_events.appendleft(entry)

        if self._alert_callbacks and severity in ("high", "critical"):
            try:
                loop = asyncio.get_running_loop()
                for cb in list(self._alert_callbacks):
                    loop.create_task(cb(entry))
            except RuntimeError:
                pass
        return entry

    def record_privacy_event(
        self,
        *,
        kind: str,  # file | network | ai_provider | memory | media_device | background_task
        target: str,
        action: str,
        user_id: str = "dev_local",
        pii_redacted: bool = False,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        entry = {
            "id": f"prv_{uuid.uuid4().hex[:12]}",
            "timestamp": time.time(),
            "kind": kind,
            "target": redact_secrets(target),
            "action": action,
            "user_id": user_id,
            "pii_redacted": bool(pii_redacted),
            "details": {k: redact_secrets(str(v)) for k, v in (details or {}).items()},
        }
        with self._lock:
            self._privacy_events.appendleft(entry)
        return entry

    def get_privacy_dashboard(self, limit: int = 100) -> dict[str, Any]:
        with self._lock:
            events = list(self._privacy_events)[:limit]
            counts: dict[str, int] = {}
            for ev in self._privacy_events:
                k = ev["kind"]
                counts[k] = counts.get(k, 0) + 1
            return {
                "autonomy_mode": self._autonomy_mode.value,
                "data_retention_days": self._data_retention_days,
                "data_minimization": self._data_minimization,
                "summary_counts": counts,
                "recent_activity": events,
            }

    def clear_privacy_history(self) -> int:
        with self._lock:
            count = len(self._privacy_events)
            self._privacy_events.clear()
            return count

    def list_security_events(self, limit: int = 100, severity: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            events = list(self._security_events)
        if severity:
            sev = severity.strip().lower()
            events = [e for e in events if str(e.get("severity", "")).lower() == sev]
        return events[:limit]


_governance_singleton: Optional[SecurityGovernanceEngine] = None
_governance_lock = threading.Lock()


def get_security_governance() -> SecurityGovernanceEngine:
    """Return process-wide SecurityGovernanceEngine singleton."""
    global _governance_singleton
    with _governance_lock:
        if _governance_singleton is None:
            _governance_singleton = SecurityGovernanceEngine()
        return _governance_singleton


def reset_security_governance(storage_path: str | Path | None = None) -> SecurityGovernanceEngine:
    """Reset singleton cleanly (for isolated tests)."""
    global _governance_singleton
    with _governance_lock:
        _governance_singleton = SecurityGovernanceEngine(storage_path=storage_path)
        return _governance_singleton


__all__ = [
    "AutonomyMode",
    "PERMISSION_METADATA",
    "PendingApprovalRecord",
    "PermissionCategory",
    "PermissionDecision",
    "PermissionRule",
    "RiskAssessment",
    "RiskLevel",
    "SecurityGovernanceEngine",
    "TOOL_RISK_PROFILE",
    "compute_params_digest",
    "get_security_governance",
    "reset_security_governance",
]
