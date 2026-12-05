"""
JARVIS OMEGA - 16-Agent Specialist Roster, Audit Log & HITL Policy
==================================================================
Canonical specialist agent definitions, strict permission boundaries,
non-bypassable HITL confirmation policy for sensitive actions, typed
input/output schemas, per-task timeout enforcement, and audit logging.
"""
from __future__ import annotations

import asyncio
import logging
import re
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, create_model, field_validator, model_validator

from .base_agent import AgentConfig, AgentContext, AgentState, BaseAgent

try:
    from core.human_in_loop import get_human_in_loop
except ImportError:  # pragma: no cover - fallback when imported as backend.agents.*
    from backend.core.human_in_loop import get_human_in_loop

logger = logging.getLogger("jarvis.agents.specialists")


# =============================================================================
# SENSITIVE ACTION CATEGORIES & HITL POLICY CONSTANTS
# =============================================================================

SENSITIVE_ACTION_CATEGORIES: tuple[str, ...] = (
    "payment",
    "email_or_message",
    "delete_data",
    "security_change",
    "privileged_command",
)

SPECIALIST_ROLES: tuple[str, ...] = (
    "orchestrator",
    "research",
    "coding",
    "debugger",
    "browser",
    "computer_automation",
    "file_management",
    "system_monitoring",
    "security",
    "data_analysis",
    "voice",
    "vision",
    "memory",
    "planning",
    "personal_assistant",
    "automation",
)

_CATEGORY_RISK_LEVELS: dict[str, str] = {
    "payment": "critical",
    "email_or_message": "high",
    "delete_data": "critical",
    "security_change": "critical",
    "privileged_command": "critical",
}

_SENSITIVE_ACTION_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "payment": (
        re.compile(r"\b(payment|pay|purchase|charge|refund|invoice|billing|checkout|payout|wire_transfer|transfer_funds|subscription)\b"),
    ),
    "email_or_message": (
        re.compile(r"\b(email|send_email|mail|send_message|sms|slack|discord|whatsapp|telegram|direct_message|dm|broadcast|notify_user|post_message|reply_email)\b"),
    ),
    "delete_data": (
        re.compile(r"\b(delete|delete_data|delete_file|delete_repo|delete_record|delete_database|remove_data|drop_table|truncate|purge|erase|wipe|destroy|unlink|clear_data)\b"),
    ),
    "security_change": (
        re.compile(r"\b(security_change|grant_permission|revoke_permission|change_password|rotate_key|modify_firewall|create_user|delete_user|update_acl|security_policy|ssh_key|credential_update|auth_config)\b"),
    ),
    "privileged_command": (
        re.compile(r"\b(privileged_command|privileged|sudo|run_shell_command|raw_shell_exec|shell_exec|root_exec|admin_exec|systemctl|chmod|chown|reboot|shutdown|deploy_production|modify_kernel|registry_edit)\b"),
    ),
}

_COMMAND_PRIVILEGE_PATTERN = re.compile(
    r"(^|\s)(sudo|su|rm\s+-rf|chmod|chown|systemctl|shutdown|reboot|mkfs|dd\s+if=|powershell\s+-enc)\b",
    re.IGNORECASE,
)


# =============================================================================
# PYDANTIC MODELS
# =============================================================================

class AgentPermissionBoundary(BaseModel):
    """Strict execution and capability boundary for a specialist agent."""

    model_config = ConfigDict(extra="forbid")

    allowed_tools: list[str] = Field(default_factory=list)
    blocked_tools: list[str] = Field(default_factory=list)
    timeout_seconds: float = Field(default=60.0, gt=0.0, le=600.0)
    max_concurrency: int = Field(default=4, ge=1, le=64)
    allow_network: bool = False
    allow_filesystem_write: bool = False
    sensitive_actions_requiring_hitl: list[str] = Field(
        default_factory=lambda: list(SENSITIVE_ACTION_CATEGORIES)
    )

    @model_validator(mode="after")
    def _validate_tool_disjointness(self) -> "AgentPermissionBoundary":
        overlap = set(self.allowed_tools) & set(self.blocked_tools)
        if overlap:
            raise ValueError(
                f"Tools cannot appear in both allowed_tools and blocked_tools: {sorted(overlap)}"
            )
        return self


class HITLSensitiveActionPolicy(BaseModel):
    """Non-bypassable HITL policy governing sensitive specialist actions."""

    model_config = ConfigDict(extra="forbid")

    categories: tuple[str, ...] = Field(default=SENSITIVE_ACTION_CATEGORIES)
    always_require_confirmation: bool = True
    require_explicit_approval_flag: bool = True
    allow_bypass_flags: bool = False
    risk_levels: dict[str, str] = Field(default_factory=lambda: dict(_CATEGORY_RISK_LEVELS))

    @field_validator("categories")
    @classmethod
    def _ensure_all_canonical_categories(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        missing = [cat for cat in SENSITIVE_ACTION_CATEGORIES if cat not in value]
        if missing:
            raise ValueError(
                f"HITLSensitiveActionPolicy must retain all canonical sensitive categories; missing: {missing}"
            )
        return value

    @model_validator(mode="after")
    def _enforce_non_bypassable_policy(self) -> "HITLSensitiveActionPolicy":
        if not self.always_require_confirmation:
            raise ValueError("always_require_confirmation cannot be disabled")
        if self.allow_bypass_flags:
            raise ValueError("allow_bypass_flags must remain False")
        return self

    def evaluate(
        self,
        action_name: str,
        payload: dict[str, Any] | None = None,
        boundary: AgentPermissionBoundary | None = None,
    ) -> tuple[bool, str | None, bool]:
        """Return (hitl_required, matched_category, explicitly_approved)."""
        category = classify_sensitive_action(action_name, payload, boundary)
        if category is None:
            return False, None, False
        approved = has_explicit_approval(payload)
        return (not approved), category, approved


class AgentTaskInput(BaseModel):
    """Typed task request accepted by every specialist agent."""

    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str = Field(default="system", min_length=1)
    action: str = Field(..., min_length=1)
    task: str = Field(default="")
    payload: dict[str, Any] = Field(default_factory=dict)
    tool_name: str | None = None
    target_role: str | None = None
    conversation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str | None = None
    timeout_seconds: float | None = Field(default=None, gt=0.0)
    requires_network: bool = False
    requires_filesystem_write: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _populate_task_from_action(self) -> "AgentTaskInput":
        if not self.task.strip():
            self.task = self.action
        return self


class AgentTaskOutput(BaseModel):
    """Typed structured output emitted by every specialist agent."""

    model_config = ConfigDict(extra="forbid")

    task_id: str
    agent_id: str
    role: str
    status: Literal["completed", "awaiting_hitl_approval", "denied", "timeout", "error"]
    result: Any = None
    message: str = ""
    error: str | None = None
    sensitivity: str = "standard"
    hitl_required: bool = False
    approval_status: Literal["not_required", "awaiting_hitl_approval", "approved", "denied"] = (
        "not_required"
    )
    duration_ms: float = Field(default=0.0, ge=0.0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentAuditEntry(BaseModel):
    """Immutable-style audit record for every specialist task execution."""

    model_config = ConfigDict(extra="forbid")

    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    agent_id: str = Field(..., min_length=1)
    user_id: str = Field(..., min_length=1)
    action: str = Field(..., min_length=1)
    sensitivity: str = Field(..., min_length=1)
    hitl_required: bool
    approval_status: str = Field(..., min_length=1)
    duration_ms: float = Field(..., ge=0.0)
    error: str | None = None
    task_id: str | None = None
    role: str | None = None


# =============================================================================
# AUDIT LOGGING
# =============================================================================

_AUDIT_LOCK = threading.RLock()
_AUDIT_LOG: list[AgentAuditEntry] = []


def record_audit(entry: AgentAuditEntry | None = None, **kwargs: Any) -> AgentAuditEntry:
    """Validate and append an audit entry to the specialist audit log."""
    validated = (
        AgentAuditEntry.model_validate(entry)
        if entry is not None
        else AgentAuditEntry(**kwargs)
    )
    with _AUDIT_LOCK:
        _AUDIT_LOG.append(validated)
    return validated


def get_audit_log(
    agent_id: str | None = None,
    user_id: str | None = None,
    action: str | None = None,
    limit: int | None = None,
) -> list[AgentAuditEntry]:
    """Retrieve recorded audit entries with optional filters."""
    with _AUDIT_LOCK:
        entries = list(_AUDIT_LOG)

    if agent_id is not None:
        entries = [e for e in entries if e.agent_id == agent_id]
    if user_id is not None:
        entries = [e for e in entries if e.user_id == user_id]
    if action is not None:
        entries = [e for e in entries if e.action == action]
    if limit is not None:
        if limit <= 0:
            return []
        entries = entries[-limit:]
    return entries


def clear_audit_log() -> None:
    """Clear all recorded audit log entries (primarily for test isolation)."""
    with _AUDIT_LOCK:
        _AUDIT_LOG.clear()


# =============================================================================
# HITL SENSITIVE ACTION VALIDATOR
# =============================================================================

def _normalize_identifier(value: str) -> str:
    return value.strip().lower().replace("-", "_").replace(" ", "_")


def _match_category_in_text(text: str) -> str | None:
    normalized = _normalize_identifier(text)
    if normalized in SENSITIVE_ACTION_CATEGORIES:
        return normalized
    tokenized = normalized.replace("_", " ")
    for category, patterns in _SENSITIVE_ACTION_PATTERNS.items():
        if any(pattern.search(normalized) or pattern.search(tokenized) for pattern in patterns):
            return category
    return None


def classify_sensitive_action(
    action_name: str,
    payload: dict[str, Any] | None = None,
    boundary: AgentPermissionBoundary | None = None,
) -> str | None:
    """
    Classify an action into one of SENSITIVE_ACTION_CATEGORIES or boundary-defined
    sensitive actions. Always checks canonical categories regardless of boundary overrides.
    """
    payload_dict = payload if isinstance(payload, dict) else {}

    for key in ("category", "sensitivity_category", "action_category"):
        raw_cat = payload_dict.get(key)
        if isinstance(raw_cat, str):
            norm_cat = _normalize_identifier(raw_cat)
            if norm_cat in SENSITIVE_ACTION_CATEGORIES:
                return norm_cat

    matched = _match_category_in_text(action_name)
    if matched is not None:
        return matched

    for key in ("tool", "tool_name", "operation"):
        raw_op = payload_dict.get(key)
        if isinstance(raw_op, str):
            matched_op = _match_category_in_text(raw_op)
            if matched_op is not None:
                return matched_op

    raw_cmd = payload_dict.get("command")
    if isinstance(raw_cmd, str) and _COMMAND_PRIVILEGE_PATTERN.search(raw_cmd):
        return "privileged_command"

    if boundary is not None:
        norm_action = _normalize_identifier(action_name)
        boundary_actions = {
            _normalize_identifier(item) for item in boundary.sensitive_actions_requiring_hitl
        }
        if norm_action in boundary_actions:
            return norm_action

    return None


def has_explicit_approval(
    payload: dict[str, Any] | None,
    *,
    action: str = "",
    user_id: str | None = None,
    session_id: str | None = None,
    consume: bool = False,
) -> bool:
    """
    Validate explicit HITL approval strictly via cryptographic single-use
    SecurityGovernanceEngine approval tokens. Never trusts boolean `approved=True`
    or self-asserted strings / bypass flags.
    """
    if not isinstance(payload, dict):
        return False
    if payload.get("approved") is False:
        return False
    token = payload.get("approval_token")
    if not isinstance(token, str) or not token.strip():
        return False
    try:
        from security.security_governance import get_security_governance

        gov = get_security_governance()
        cleaned_params = {k: v for k, v in payload.items() if k not in ("approval_token", "approved")}
        if consume:
            ok, _ = gov.verify_and_consume_approval_token(
                token.strip(),
                action=action or str(payload.get("action") or "specialist_action"),
                params=cleaned_params,
                user_id=user_id,
                session_id=session_id,
            )
            return ok
        parts = token.strip().split(".")
        if len(parts) != 3:
            return False
        minted = gov.get_approval_token(parts[0], user_id=user_id)
        return isinstance(minted, str) and minted == token.strip()
    except Exception:
        return False


def requires_hitl_confirmation(
    action_name: str,
    payload: dict[str, Any] | None = None,
    boundary: AgentPermissionBoundary | None = None,
    *,
    user_id: str | None = None,
    session_id: str | None = None,
    consume: bool = False,
) -> bool:
    """
    Validate whether an action requires HITL confirmation prior to execution.
    ALWAYS enforces HITL confirmation for SENSITIVE_ACTION_CATEGORIES and cannot
    be bypassed by boundary omissions or non-approval payload flags.
    """
    category = classify_sensitive_action(action_name, payload, boundary)
    if category is None:
        return False
    return not has_explicit_approval(
        payload,
        action=action_name,
        user_id=user_id,
        session_id=session_id,
        consume=consume,
    )


# =============================================================================
# SPECIALIST ROLE SCHEMA FACTORY & REGISTRY METADATA
# =============================================================================

def _to_pascal_case(role: str) -> str:
    return "".join(part.capitalize() for part in role.split("_"))


def _make_role_schemas(role: str) -> tuple[type[AgentTaskInput], type[AgentTaskOutput]]:
    """Build distinct typed Pydantic input/output schema subclasses per specialist role."""
    prefix = _to_pascal_case(role)
    input_cls = create_model(
        f"{prefix}TaskInput",
        __base__=AgentTaskInput,
        specialist_role=(str, Field(default=role)),
    )
    output_cls = create_model(
        f"{prefix}TaskOutput",
        __base__=AgentTaskOutput,
        specialist_role=(str, Field(default=role)),
    )
    return input_cls, output_cls


# =============================================================================
# SPECIALIST BASE AGENT
# =============================================================================

class SpecialistBaseAgent(BaseAgent):
    """
    Concrete-ready base class for all 16 JARVIS specialist agents.
    Enforces input/output schema validation, permission boundaries,
    non-bypassable HITL confirmation gates, per-task timeouts, and audit logging.
    """

    ROLE: str = ""
    DISPLAY_NAME: str = ""
    AGENT_ID: str = ""

    def __init__(
        self,
        spec: "SpecialistRoleSpec | None" = None,
        boundary: AgentPermissionBoundary | None = None,
        policy: HITLSensitiveActionPolicy | None = None,
        event_bus: Any = None,
        memory_manager: Any = None,
        tool_registry: Any = None,
        llm_client: Any = None,
    ):
        resolved_spec = spec or SPECIALIST_ROSTER_SPECS[self.ROLE]
        self.spec = resolved_spec
        self.agent_id = resolved_spec.agent_id
        self.role = resolved_spec.role
        self.display_name = resolved_spec.display_name
        self.boundary = boundary or resolved_spec.boundary.model_copy(deep=True)
        self.policy = policy or HITLSensitiveActionPolicy()
        self.input_schema = resolved_spec.input_schema
        self.output_schema = resolved_spec.output_schema
        self._semaphore = asyncio.Semaphore(self.boundary.max_concurrency)

        config = AgentConfig(
            name=self.agent_id,
            role=self.role,
            description=resolved_spec.description,
            model="default",
            temperature=0.3,
            max_tokens=4096,
            system_prompt=resolved_spec.system_prompt,
            tools=list(self.boundary.allowed_tools),
            can_delegate=resolved_spec.can_delegate,
            can_handoff=resolved_spec.can_handoff,
            timeout=self.boundary.timeout_seconds,
        )
        super().__init__(
            config=config,
            event_bus=event_bus,
            memory_manager=memory_manager,
            tool_registry=tool_registry,
            llm_client=llm_client,
        )

    async def _agent_initialize(self) -> None:
        logger.debug("Specialist '%s' (%s) initialized", self.agent_id, self.role)

    async def _agent_shutdown(self) -> None:
        logger.debug("Specialist '%s' (%s) shutdown", self.agent_id, self.role)

    async def process_task(self, task: str, context: AgentContext) -> Any:
        """Bridge BaseAgent.process_task into schema-validated execute_task."""
        payload = dict(context.variables) if context.variables else {}
        task_input = AgentTaskInput(
            user_id=context.user_id or "system",
            action=str(context.metadata.get("action") or task or "execute"),
            task=task,
            payload=payload,
            tool_name=context.metadata.get("tool_name"),
            conversation_id=context.conversation_id,
            session_id=context.session_id,
            requires_network=bool(context.metadata.get("requires_network", False)),
            requires_filesystem_write=bool(context.metadata.get("requires_filesystem_write", False)),
            metadata=dict(context.metadata),
        )
        output = await self.execute_task(task_input, context=context)
        return output.model_dump()

    def _validate_input(self, task_input: AgentTaskInput | dict[str, Any]) -> AgentTaskInput:
        raw = task_input.model_dump() if isinstance(task_input, BaseModel) else dict(task_input)
        raw.setdefault("specialist_role", self.role)
        validated = self.input_schema.model_validate(raw)
        if validated.target_role and validated.target_role != self.role:
            raise ValueError(
                f"Task targeted role '{validated.target_role}' cannot run on specialist '{self.role}'"
            )
        return validated

    def _check_boundary(self, validated: AgentTaskInput) -> str | None:
        """Return denial reason if task violates permission boundary, else None."""
        norm_action = _normalize_identifier(validated.action)
        blocked = {_normalize_identifier(t) for t in self.boundary.blocked_tools}
        if norm_action in blocked:
            return f"Action '{validated.action}' is blocked by {self.role} permission boundary"

        if validated.tool_name:
            norm_tool = _normalize_identifier(validated.tool_name)
            if norm_tool in blocked:
                return f"Tool '{validated.tool_name}' is blocked by {self.role} permission boundary"
            allowed = {_normalize_identifier(t) for t in self.boundary.allowed_tools}
            if allowed and norm_tool not in allowed:
                return f"Tool '{validated.tool_name}' is not in {self.role} allowed_tools"

        if validated.requires_network and not self.boundary.allow_network:
            return f"Network access denied by {self.role} permission boundary"
        if validated.requires_filesystem_write and not self.boundary.allow_filesystem_write:
            return f"Filesystem write access denied by {self.role} permission boundary"
        return None

    def _create_hitl_approval_request(
        self,
        validated: AgentTaskInput,
        category: str,
    ) -> str | None:
        """Register an approval request on the shared HumanInLoop coordinator."""
        try:
            hil = get_human_in_loop()
            risk_level = self.policy.risk_levels.get(category, "high")
            approval = hil.request_approval(
                thread_id=validated.conversation_id,
                operation=validated.action,
                description=f"{self.display_name} requested sensitive '{category}' action: {validated.action}",
                risk_level=risk_level,
                details={
                    "agent_id": self.agent_id,
                    "role": self.role,
                    "task_id": validated.task_id,
                    "category": category,
                },
            )
            return approval.id
        except Exception as exc:  # pragma: no cover - defensive guard
            logger.warning("Unable to register HumanInLoop request: %s", exc)
            return None

    def _build_and_record(
        self,
        *,
        validated: AgentTaskInput,
        status: Literal["completed", "awaiting_hitl_approval", "denied", "timeout", "error"],
        result: Any,
        message: str,
        error: str | None,
        sensitivity: str,
        hitl_required: bool,
        approval_status: Literal["not_required", "awaiting_hitl_approval", "approved", "denied"],
        started_monotonic: float,
        metadata: dict[str, Any] | None = None,
    ) -> AgentTaskOutput:
        duration_ms = round((time.perf_counter() - started_monotonic) * 1000.0, 3)
        output_payload = {
            "task_id": validated.task_id,
            "agent_id": self.agent_id,
            "role": self.role,
            "specialist_role": self.role,
            "status": status,
            "result": result,
            "message": message,
            "error": error,
            "sensitivity": sensitivity,
            "hitl_required": hitl_required,
            "approval_status": approval_status,
            "duration_ms": duration_ms,
            "metadata": metadata or {},
        }
        output = self.output_schema.model_validate(output_payload)
        record_audit(
            agent_id=self.agent_id,
            user_id=validated.user_id,
            action=validated.action,
            sensitivity=sensitivity,
            hitl_required=hitl_required,
            approval_status=approval_status,
            duration_ms=duration_ms,
            error=error,
            task_id=validated.task_id,
            role=self.role,
        )
        return output

    async def execute_task(
        self,
        task_input: AgentTaskInput | dict[str, Any],
        context: AgentContext | None = None,
    ) -> AgentTaskOutput:
        """
        Validate input, enforce permission boundary and HITL gate, execute inside
        asyncio.wait_for(..., timeout=boundary.timeout_seconds), validate output,
        and record an audit log entry.
        """
        started = time.perf_counter()
        try:
            validated = self._validate_input(task_input)
        except Exception as exc:
            duration_ms = round((time.perf_counter() - started) * 1000.0, 3)
            raw_dict = task_input if isinstance(task_input, dict) else {}
            record_audit(
                agent_id=self.agent_id,
                user_id=str(raw_dict.get("user_id") or "unknown"),
                action=str(raw_dict.get("action") or "invalid_input"),
                sensitivity="standard",
                hitl_required=False,
                approval_status="denied",
                duration_ms=duration_ms,
                error=str(exc),
                role=self.role,
            )
            raise

        denial_reason = self._check_boundary(validated)
        if denial_reason is not None:
            self._stats["tasks_failed"] += 1
            return self._build_and_record(
                validated=validated,
                status="denied",
                result=None,
                message=denial_reason,
                error=denial_reason,
                sensitivity="boundary_violation",
                hitl_required=False,
                approval_status="denied",
                started_monotonic=started,
            )

        hitl_needed = requires_hitl_confirmation(
            validated.action,
            validated.payload,
            self.boundary,
            user_id=validated.user_id,
            session_id=validated.session_id,
            consume=True,
        )
        matched_category = classify_sensitive_action(validated.action, validated.payload, self.boundary)
        sensitivity_label = matched_category or "standard"

        if hitl_needed:
            approval_id = self._create_hitl_approval_request(validated, sensitivity_label)
            return self._build_and_record(
                validated=validated,
                status="awaiting_hitl_approval",
                result=None,
                message=(
                    f"Action '{validated.action}' classified as sensitive '{sensitivity_label}' "
                    "and requires explicit single-use cryptographic approval_token."
                ),
                error=None,
                sensitivity=sensitivity_label,
                hitl_required=True,
                approval_status="awaiting_hitl_approval",
                started_monotonic=started,
                metadata={"approval_id": approval_id, "category": sensitivity_label},
            )

        was_sensitive_approved = matched_category is not None
        effective_timeout = (
            min(validated.timeout_seconds, self.boundary.timeout_seconds)
            if validated.timeout_seconds is not None
            else self.boundary.timeout_seconds
        )
        exec_context = context or AgentContext(
            conversation_id=validated.conversation_id,
            user_id=validated.user_id,
            session_id=validated.session_id,
            metadata=dict(validated.metadata),
        )

        self._set_state(AgentState.PROCESSING)
        try:
            async with self._semaphore:
                raw_result = await asyncio.wait_for(
                    self._execute_specialist_task(validated, exec_context),
                    timeout=effective_timeout,
                )
            self._stats["tasks_completed"] += 1
            return self._build_and_record(
                validated=validated,
                status="completed",
                result=raw_result,
                message=f"{self.display_name} completed action '{validated.action}'",
                error=None,
                sensitivity=sensitivity_label,
                hitl_required=was_sensitive_approved,
                approval_status="approved" if was_sensitive_approved else "not_required",
                started_monotonic=started,
            )
        except asyncio.TimeoutError:
            self._stats["tasks_failed"] += 1
            err_msg = f"Task '{validated.action}' timed out after {effective_timeout}s"
            return self._build_and_record(
                validated=validated,
                status="timeout",
                result=None,
                message=err_msg,
                error=err_msg,
                sensitivity=sensitivity_label,
                hitl_required=was_sensitive_approved,
                approval_status="approved" if was_sensitive_approved else "not_required",
                started_monotonic=started,
            )
        except Exception as exc:
            self._stats["tasks_failed"] += 1
            err_msg = f"Specialist execution error: {exc}"
            return self._build_and_record(
                validated=validated,
                status="error",
                result=None,
                message=err_msg,
                error=str(exc),
                sensitivity=sensitivity_label,
                hitl_required=was_sensitive_approved,
                approval_status="approved" if was_sensitive_approved else "not_required",
                started_monotonic=started,
            )
        finally:
            self._set_state(AgentState.IDLE)

    async def _execute_specialist_task(
        self,
        task_input: AgentTaskInput,
        context: AgentContext,
    ) -> Any:
        """Default specialist execution using tool_registry, llm_client, or deterministic response."""
        if task_input.tool_name and self.tool_registry:
            raw_token = task_input.payload.get("approval_token") if isinstance(task_input.payload, dict) else None
            return await self.tool_registry.execute(
                task_input.tool_name,
                task_input.payload,
                requestor=self.agent_id,
                approval_token=str(raw_token) if raw_token else None,
                user_id=task_input.user_id,
                session_id=task_input.session_id,
            )
        if self.llm_client:
            messages = self._build_messages(task_input.task, context)
            return await self._call_llm(messages)
        return {
            "agent_id": self.agent_id,
            "role": self.role,
            "action": task_input.action,
            "task": task_input.task,
            "handled_payload_keys": sorted(task_input.payload.keys()),
        }


# =============================================================================
# 16 CONCRETE SPECIALIST CLASSES
# =============================================================================

class OrchestratorSpecialistAgent(SpecialistBaseAgent):
    """Main JARVIS (Orchestrator) specialist agent."""
    ROLE = "orchestrator"
    DISPLAY_NAME = "Main JARVIS (Orchestrator)"
    AGENT_ID = "specialist.orchestrator"


class ResearchSpecialistAgent(SpecialistBaseAgent):
    """Research specialist agent."""
    ROLE = "research"
    DISPLAY_NAME = "Research Agent"
    AGENT_ID = "specialist.research"


class CodingSpecialistAgent(SpecialistBaseAgent):
    """Coding specialist agent."""
    ROLE = "coding"
    DISPLAY_NAME = "Coding Agent"
    AGENT_ID = "specialist.coding"


class DebuggerSpecialistAgent(SpecialistBaseAgent):
    """Debugger specialist agent."""
    ROLE = "debugger"
    DISPLAY_NAME = "Debugger Agent"
    AGENT_ID = "specialist.debugger"


class BrowserSpecialistAgent(SpecialistBaseAgent):
    """Browser automation specialist agent."""
    ROLE = "browser"
    DISPLAY_NAME = "Browser Agent"
    AGENT_ID = "specialist.browser"


class ComputerAutomationSpecialistAgent(SpecialistBaseAgent):
    """Computer GUI and desktop automation specialist agent."""
    ROLE = "computer_automation"
    DISPLAY_NAME = "Computer Automation Agent"
    AGENT_ID = "specialist.computer_automation"


class FileManagementSpecialistAgent(SpecialistBaseAgent):
    """File management specialist agent."""
    ROLE = "file_management"
    DISPLAY_NAME = "File Management Agent"
    AGENT_ID = "specialist.file_management"


class SystemMonitoringSpecialistAgent(SpecialistBaseAgent):
    """System monitoring and telemetry specialist agent."""
    ROLE = "system_monitoring"
    DISPLAY_NAME = "System Monitoring Agent"
    AGENT_ID = "specialist.system_monitoring"


class SecuritySpecialistAgent(SpecialistBaseAgent):
    """Security (Guardian) specialist agent."""
    ROLE = "security"
    DISPLAY_NAME = "Security (Guardian) Agent"
    AGENT_ID = "specialist.security"


class DataAnalysisSpecialistAgent(SpecialistBaseAgent):
    """Data analysis specialist agent."""
    ROLE = "data_analysis"
    DISPLAY_NAME = "Data Analysis Agent"
    AGENT_ID = "specialist.data_analysis"


class VoiceSpecialistAgent(SpecialistBaseAgent):
    """Voice STT/TTS specialist agent."""
    ROLE = "voice"
    DISPLAY_NAME = "Voice Agent"
    AGENT_ID = "specialist.voice"


class VisionSpecialistAgent(SpecialistBaseAgent):
    """Computer vision specialist agent."""
    ROLE = "vision"
    DISPLAY_NAME = "Vision Agent"
    AGENT_ID = "specialist.vision"


class MemorySpecialistAgent(SpecialistBaseAgent):
    """Memory recall and knowledge graph specialist agent."""
    ROLE = "memory"
    DISPLAY_NAME = "Memory Agent"
    AGENT_ID = "specialist.memory"


class PlanningSpecialistAgent(SpecialistBaseAgent):
    """Planning, goals, and scheduling specialist agent."""
    ROLE = "planning"
    DISPLAY_NAME = "Planning Agent"
    AGENT_ID = "specialist.planning"


class PersonalAssistantSpecialistAgent(SpecialistBaseAgent):
    """Personal assistant specialist agent."""
    ROLE = "personal_assistant"
    DISPLAY_NAME = "Personal Assistant Agent"
    AGENT_ID = "specialist.personal_assistant"


class AutomationSpecialistAgent(SpecialistBaseAgent):
    """Workflow and macro automation specialist agent."""
    ROLE = "automation"
    DISPLAY_NAME = "Automation Agent"
    AGENT_ID = "specialist.automation"


# =============================================================================
# CANONICAL 16-AGENT ROSTER SPECIFICATION & FACTORY
# =============================================================================

@dataclass(frozen=True)
class SpecialistRoleSpec:
    """Canonical registry entry describing a specialist agent role."""

    agent_id: str
    role: str
    display_name: str
    description: str
    agent_class: type[SpecialistBaseAgent]
    boundary: AgentPermissionBoundary
    input_schema: type[AgentTaskInput]
    output_schema: type[AgentTaskOutput]
    can_delegate: bool = False
    can_handoff: bool = True
    system_prompt: str = ""


_ROSTER_SEED: tuple[dict[str, Any], ...] = (
    {
        "agent_class": OrchestratorSpecialistAgent,
        "description": "Master coordinator for task decomposition, routing, delegation, and response synthesis.",
        "allowed_tools": ["route_task", "decompose_plan", "delegate_agent", "aggregate_results", "query_state"],
        "blocked_tools": ["raw_shell_exec", "format_disk", "direct_payment"],
        "timeout_seconds": 120.0,
        "max_concurrency": 8,
        "allow_network": True,
        "allow_filesystem_write": False,
        "can_delegate": True,
    },
    {
        "agent_class": ResearchSpecialistAgent,
        "description": "Web search, literature synthesis, citation verification, and information retrieval.",
        "allowed_tools": ["web_search", "fetch_url", "summarize_document", "cite_sources", "arxiv_search"],
        "blocked_tools": ["raw_shell_exec", "format_disk", "modify_system_config"],
        "timeout_seconds": 90.0,
        "max_concurrency": 5,
        "allow_network": True,
        "allow_filesystem_write": False,
    },
    {
        "agent_class": CodingSpecialistAgent,
        "description": "Software design, code generation, refactoring, linting, and unit testing.",
        "allowed_tools": ["read_file", "write_file", "edit_file", "run_tests", "lint_code", "ast_parse"],
        "blocked_tools": ["payment_transfer", "modify_firewall", "format_disk"],
        "timeout_seconds": 120.0,
        "max_concurrency": 4,
        "allow_network": False,
        "allow_filesystem_write": True,
    },
    {
        "agent_class": DebuggerSpecialistAgent,
        "description": "Root-cause analysis, stack trace inspection, diagnostics, and regression verification.",
        "allowed_tools": ["read_logs", "inspect_stacktrace", "run_diagnostics", "run_tests", "profile_memory"],
        "blocked_tools": ["delete_database", "payment_transfer", "raw_shell_exec"],
        "timeout_seconds": 90.0,
        "max_concurrency": 4,
        "allow_network": False,
        "allow_filesystem_write": False,
    },
    {
        "agent_class": BrowserSpecialistAgent,
        "description": "Controlled web browser navigation, DOM extraction, form interaction, and page capture.",
        "allowed_tools": ["navigate_url", "click_element", "extract_dom", "screenshot_page", "fill_form"],
        "blocked_tools": ["raw_shell_exec", "write_system_file", "modify_ssh_keys"],
        "timeout_seconds": 60.0,
        "max_concurrency": 3,
        "allow_network": True,
        "allow_filesystem_write": False,
    },
    {
        "agent_class": ComputerAutomationSpecialistAgent,
        "description": "Desktop UI interaction, window management, mouse/keyboard actions, and screen capture.",
        "allowed_tools": ["mouse_click", "keyboard_type", "window_focus", "screen_capture", "launch_app"],
        "blocked_tools": ["format_disk", "modify_kernel", "delete_user_account"],
        "timeout_seconds": 45.0,
        "max_concurrency": 1,
        "allow_network": False,
        "allow_filesystem_write": False,
    },
    {
        "agent_class": FileManagementSpecialistAgent,
        "description": "Workspace directory traversal, file organization, archiving, and metadata search.",
        "allowed_tools": ["list_directory", "read_file", "move_file", "copy_file", "archive_files", "search_files"],
        "blocked_tools": ["raw_shell_exec", "payment_transfer", "modify_firewall"],
        "timeout_seconds": 60.0,
        "max_concurrency": 4,
        "allow_network": False,
        "allow_filesystem_write": True,
    },
    {
        "agent_class": SystemMonitoringSpecialistAgent,
        "description": "Read-only host telemetry, CPU/memory/disk probes, process inspection, and health checks.",
        "allowed_tools": ["cpu_metrics", "memory_metrics", "disk_usage", "network_stats", "process_list", "health_probe"],
        "blocked_tools": ["write_file", "raw_shell_exec", "payment_transfer"],
        "timeout_seconds": 30.0,
        "max_concurrency": 6,
        "allow_network": False,
        "allow_filesystem_write": False,
    },
    {
        "agent_class": SecuritySpecialistAgent,
        "description": "Permission auditing, anomaly detection, vulnerability checks, and policy enforcement.",
        "allowed_tools": ["audit_permissions", "scan_vulnerabilities", "verify_identity", "detect_anomaly", "inspect_policy"],
        "blocked_tools": ["disable_audit_log", "bypass_hitl", "payment_transfer"],
        "timeout_seconds": 60.0,
        "max_concurrency": 4,
        "allow_network": False,
        "allow_filesystem_write": False,
    },
    {
        "agent_class": DataAnalysisSpecialistAgent,
        "description": "Statistical computation, dataset querying, metric aggregation, and analytical reporting.",
        "allowed_tools": ["query_dataset", "compute_statistics", "aggregate_metrics", "generate_chart", "export_report"],
        "blocked_tools": ["raw_shell_exec", "delete_database", "modify_firewall"],
        "timeout_seconds": 90.0,
        "max_concurrency": 4,
        "allow_network": False,
        "allow_filesystem_write": True,
    },
    {
        "agent_class": VoiceSpecialistAgent,
        "description": "Speech-to-text transcription, text-to-speech synthesis, wake-word, and audio pipelines.",
        "allowed_tools": ["transcribe_audio", "synthesize_speech", "detect_wake_word", "manage_audio_stream"],
        "blocked_tools": ["raw_shell_exec", "payment_transfer", "modify_firewall"],
        "timeout_seconds": 30.0,
        "max_concurrency": 2,
        "allow_network": True,
        "allow_filesystem_write": False,
    },
    {
        "agent_class": VisionSpecialistAgent,
        "description": "Image understanding, OCR extraction, object detection, and visual scene analysis.",
        "allowed_tools": ["analyze_image", "ocr_extract", "detect_objects", "recognize_face", "describe_scene"],
        "blocked_tools": ["raw_shell_exec", "payment_transfer", "modify_firewall"],
        "timeout_seconds": 45.0,
        "max_concurrency": 3,
        "allow_network": False,
        "allow_filesystem_write": False,
    },
    {
        "agent_class": MemorySpecialistAgent,
        "description": "Episodic/semantic memory search, ingestion, summarization, and knowledge recall.",
        "allowed_tools": ["memory_search", "memory_ingest", "memory_summarize", "graph_query", "context_recall"],
        "blocked_tools": ["raw_shell_exec", "payment_transfer", "modify_firewall"],
        "timeout_seconds": 30.0,
        "max_concurrency": 6,
        "allow_network": False,
        "allow_filesystem_write": False,
    },
    {
        "agent_class": PlanningSpecialistAgent,
        "description": "Goal breakdown, milestone tracking, scheduling, and multi-step execution planning.",
        "allowed_tools": ["create_plan", "add_goal", "list_goals", "add_milestone", "schedule_task"],
        "blocked_tools": ["raw_shell_exec", "delete_database", "payment_transfer"],
        "timeout_seconds": 60.0,
        "max_concurrency": 5,
        "allow_network": False,
        "allow_filesystem_write": False,
    },
    {
        "agent_class": PersonalAssistantSpecialistAgent,
        "description": "Calendar coordination, reminders, contacts, inbox triage, and gated communications.",
        "allowed_tools": ["manage_calendar", "draft_email", "send_email", "set_reminder", "manage_contacts", "summarize_inbox"],
        "blocked_tools": ["raw_shell_exec", "modify_kernel", "delete_database"],
        "timeout_seconds": 45.0,
        "max_concurrency": 4,
        "allow_network": True,
        "allow_filesystem_write": False,
    },
    {
        "agent_class": AutomationSpecialistAgent,
        "description": "Event-driven workflows, cron triggers, webhooks, and multi-step task chaining.",
        "allowed_tools": ["create_workflow", "trigger_webhook", "schedule_cron", "run_macro", "chain_tasks"],
        "blocked_tools": ["disable_audit_log", "bypass_hitl", "format_disk"],
        "timeout_seconds": 90.0,
        "max_concurrency": 4,
        "allow_network": True,
        "allow_filesystem_write": False,
    },
)


def _build_roster_specs() -> dict[str, SpecialistRoleSpec]:
    specs: dict[str, SpecialistRoleSpec] = {}
    for entry in _ROSTER_SEED:
        agent_cls: type[SpecialistBaseAgent] = entry["agent_class"]
        role = agent_cls.ROLE
        input_schema, output_schema = _make_role_schemas(role)
        boundary = AgentPermissionBoundary(
            allowed_tools=list(entry["allowed_tools"]),
            blocked_tools=list(entry["blocked_tools"]),
            timeout_seconds=float(entry["timeout_seconds"]),
            max_concurrency=int(entry["max_concurrency"]),
            allow_network=bool(entry["allow_network"]),
            allow_filesystem_write=bool(entry["allow_filesystem_write"]),
            sensitive_actions_requiring_hitl=list(SENSITIVE_ACTION_CATEGORIES),
        )
        specs[role] = SpecialistRoleSpec(
            agent_id=agent_cls.AGENT_ID,
            role=role,
            display_name=agent_cls.DISPLAY_NAME,
            description=entry["description"],
            agent_class=agent_cls,
            boundary=boundary,
            input_schema=input_schema,
            output_schema=output_schema,
            can_delegate=bool(entry.get("can_delegate", False)),
            can_handoff=bool(entry.get("can_handoff", True)),
            system_prompt=f"You are {agent_cls.DISPLAY_NAME}. {entry['description']}",
        )
    return specs


SPECIALIST_ROSTER_SPECS: dict[str, SpecialistRoleSpec] = _build_roster_specs()


def get_specialist_spec(role: str) -> SpecialistRoleSpec:
    """Look up the canonical SpecialistRoleSpec for a specialist role."""
    if role not in SPECIALIST_ROSTER_SPECS:
        raise KeyError(f"Unknown specialist role: '{role}'")
    return SPECIALIST_ROSTER_SPECS[role]


def build_specialist_roster(
    *,
    event_bus: Any = None,
    memory_manager: Any = None,
    tool_registry: Any = None,
    llm_client: Any = None,
    policy: HITLSensitiveActionPolicy | None = None,
    boundary_overrides: dict[str, AgentPermissionBoundary] | None = None,
) -> dict[str, SpecialistBaseAgent]:
    """Instantiate all 16 canonical specialist agents keyed by role."""
    overrides = boundary_overrides or {}
    roster: dict[str, SpecialistBaseAgent] = {}
    for role in SPECIALIST_ROLES:
        spec = SPECIALIST_ROSTER_SPECS[role]
        roster[role] = spec.agent_class(
            spec=spec,
            boundary=overrides.get(role),
            policy=policy,
            event_bus=event_bus,
            memory_manager=memory_manager,
            tool_registry=tool_registry,
            llm_client=llm_client,
        )
    return roster


__all__ = [
    "SENSITIVE_ACTION_CATEGORIES",
    "SPECIALIST_ROLES",
    "AgentPermissionBoundary",
    "HITLSensitiveActionPolicy",
    "AgentTaskInput",
    "AgentTaskOutput",
    "AgentAuditEntry",
    "record_audit",
    "get_audit_log",
    "clear_audit_log",
    "classify_sensitive_action",
    "has_explicit_approval",
    "requires_hitl_confirmation",
    "SpecialistBaseAgent",
    "SpecialistRoleSpec",
    "SPECIALIST_ROSTER_SPECS",
    "get_specialist_spec",
    "build_specialist_roster",
    "OrchestratorSpecialistAgent",
    "ResearchSpecialistAgent",
    "CodingSpecialistAgent",
    "DebuggerSpecialistAgent",
    "BrowserSpecialistAgent",
    "ComputerAutomationSpecialistAgent",
    "FileManagementSpecialistAgent",
    "SystemMonitoringSpecialistAgent",
    "SecuritySpecialistAgent",
    "DataAnalysisSpecialistAgent",
    "VoiceSpecialistAgent",
    "VisionSpecialistAgent",
    "MemorySpecialistAgent",
    "PlanningSpecialistAgent",
    "PersonalAssistantSpecialistAgent",
    "AutomationSpecialistAgent",
]
