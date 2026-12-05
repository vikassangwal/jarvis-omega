"""
JARVIS OMEGA - 16-Agent Specialist Roster, Audit Log & HITL Policy Tests
========================================================================
Tests verifying all 16 canonical specialist roles, unique identities/schemas/
boundaries, asyncio.wait_for timeout handling, audit logging, and non-bypassable
HITL gating across all 5 sensitive action categories.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

import pytest
from pydantic import ValidationError

from agents.base_agent import AgentContext, AgentState, BaseAgent
from agents.specialists import (
    SENSITIVE_ACTION_CATEGORIES,
    SPECIALIST_ROLES,
    SPECIALIST_ROSTER_SPECS,
    AgentAuditEntry,
    AgentPermissionBoundary,
    AgentTaskInput,
    AgentTaskOutput,
    HITLSensitiveActionPolicy,
    PersonalAssistantSpecialistAgent,
    ResearchSpecialistAgent,
    SpecialistBaseAgent,
    build_specialist_roster,
    clear_audit_log,
    get_audit_log,
    get_specialist_spec,
    record_audit,
    requires_hitl_confirmation,
)
from core.human_in_loop import InterruptStatus, get_human_in_loop


EXPECTED_ROLES: tuple[str, ...] = (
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


@pytest.fixture(autouse=True)
def _clean_audit_log():
    clear_audit_log()
    yield
    clear_audit_log()


# =============================================================================
# 16-AGENT ROSTER, IDENTITIES, SCHEMAS & BOUNDARIES
# =============================================================================

def test_all_16_roles_exist_with_unique_identities_schemas_and_boundaries():
    assert len(SPECIALIST_ROLES) == 16
    assert SPECIALIST_ROLES == EXPECTED_ROLES
    assert set(SPECIALIST_ROSTER_SPECS.keys()) == set(EXPECTED_ROLES)

    roster = build_specialist_roster()
    assert len(roster) == 16
    assert set(roster.keys()) == set(EXPECTED_ROLES)

    agent_ids: set[str] = set()
    roles: set[str] = set()
    classes: set[type] = set()
    input_schemas: set[type] = set()
    output_schemas: set[type] = set()
    tool_signatures: list[tuple[str, ...]] = []

    for role in EXPECTED_ROLES:
        spec = get_specialist_spec(role)
        agent = roster[role]

        assert isinstance(agent, BaseAgent)
        assert isinstance(agent, SpecialistBaseAgent)
        assert isinstance(agent, spec.agent_class)
        assert agent.role == role
        assert agent.agent_id == spec.agent_id
        assert isinstance(agent.boundary, AgentPermissionBoundary)

        assert issubclass(spec.input_schema, AgentTaskInput)
        assert issubclass(spec.output_schema, AgentTaskOutput)
        assert set(SENSITIVE_ACTION_CATEGORIES).issubset(
            set(agent.boundary.sensitive_actions_requiring_hitl)
        )
        assert agent.boundary.timeout_seconds > 0
        assert agent.boundary.max_concurrency >= 1
        assert not (set(agent.boundary.allowed_tools) & set(agent.boundary.blocked_tools))

        agent_ids.add(agent.agent_id)
        roles.add(agent.role)
        classes.add(spec.agent_class)
        input_schemas.add(spec.input_schema)
        output_schemas.add(spec.output_schema)
        tool_signatures.append(tuple(agent.boundary.allowed_tools))

    assert len(agent_ids) == 16
    assert len(roles) == 16
    assert len(classes) == 16
    assert len(input_schemas) == 16
    assert len(output_schemas) == 16
    assert len(set(tool_signatures)) == 16


@pytest.mark.asyncio
async def test_specialist_lifecycle_and_process_task_bridge():
    class _StubLLM:
        async def chat(self, messages, **kwargs):
            return "Simulated research summary for quantum error correction."

    agent = ResearchSpecialistAgent(llm_client=_StubLLM())
    assert await agent.initialize() is True
    assert agent.state == AgentState.IDLE

    ctx = AgentContext(
        conversation_id="conv-1",
        user_id="alice",
        metadata={"action": "summarize_document", "tool_name": "summarize_document"},
        variables={"topic": "quantum error correction"},
    )
    bridge_result = await agent.process_task("Summarize paper", ctx)
    assert bridge_result["status"] == "completed"
    assert "quantum error correction" in str(bridge_result["result"]).lower()
    assert bridge_result["role"] == "research"
    assert bridge_result["agent_id"] == "specialist.research"

    await agent.shutdown()
    assert agent.state == AgentState.STOPPED


# =============================================================================
# PYDANTIC SCHEMA & POLICY VALIDATION
# =============================================================================

def test_pydantic_models_and_policy_invariants():
    with pytest.raises(ValidationError):
        AgentPermissionBoundary(
            allowed_tools=["read_file"],
            blocked_tools=["read_file"],
        )

    with pytest.raises(ValidationError):
        AgentPermissionBoundary(timeout_seconds=0.0)

    with pytest.raises(ValidationError):
        AgentPermissionBoundary(max_concurrency=0)

    with pytest.raises(ValidationError):
        HITLSensitiveActionPolicy(always_require_confirmation=False)

    with pytest.raises(ValidationError):
        HITLSensitiveActionPolicy(allow_bypass_flags=True)

    with pytest.raises(ValidationError):
        HITLSensitiveActionPolicy(categories=("payment",))

    with pytest.raises(ValidationError):
        AgentTaskInput(action="")

    with pytest.raises(ValidationError):
        AgentTaskInput(action="ping", extra_unknown_field=123)  # type: ignore[call-arg]


@pytest.mark.asyncio
async def test_target_role_mismatch_rejected_and_audited():
    roster = build_specialist_roster()
    coding_agent = roster["coding"]

    with pytest.raises(ValueError, match="cannot run on specialist 'coding'"):
        await coding_agent.execute_task(
            {
                "user_id": "bob",
                "action": "write_code",
                "target_role": "research",
            }
        )

    logs = get_audit_log(agent_id=coding_agent.agent_id)
    assert len(logs) == 1
    assert logs[0].approval_status == "denied"
    assert logs[0].error is not None


# =============================================================================
# PERMISSION BOUNDARY ENFORCEMENT
# =============================================================================

@pytest.mark.asyncio
async def test_permission_boundary_denies_blocked_tools_and_disallowed_capabilities():
    roster = build_specialist_roster()
    sysmon = roster["system_monitoring"]  # allow_network=False, allow_filesystem_write=False

    blocked_out = await sysmon.execute_task(
        {
            "user_id": "alice",
            "action": "run_tool",
            "tool_name": "raw_shell_exec",
            "payload": {"approved": True},
        }
    )
    assert blocked_out.status == "denied"
    assert blocked_out.approval_status == "denied"

    unknown_tool_out = await sysmon.execute_task(
        {
            "user_id": "alice",
            "action": "inspect",
            "tool_name": "nonexistent_tool",
        }
    )
    assert unknown_tool_out.status == "denied"

    net_out = await sysmon.execute_task(
        {
            "user_id": "alice",
            "action": "fetch_external",
            "requires_network": True,
        }
    )
    assert net_out.status == "denied"

    fs_out = await sysmon.execute_task(
        {
            "user_id": "alice",
            "action": "save_metrics",
            "requires_filesystem_write": True,
        }
    )
    assert fs_out.status == "denied"


@pytest.mark.asyncio
async def test_max_concurrency_boundary_is_enforced():
    active = 0
    peak_active = 0

    class ConcurrencyProbeAgent(ResearchSpecialistAgent):
        async def _execute_specialist_task(self, task_input: AgentTaskInput, context: AgentContext) -> Any:
            nonlocal active, peak_active
            active += 1
            peak_active = max(peak_active, active)
            await asyncio.sleep(0.03)
            active -= 1
            return {"ok": True}

    spec = get_specialist_spec("research")
    bounded = spec.boundary.model_copy(update={"max_concurrency": 2})
    agent = ConcurrencyProbeAgent(spec=spec, boundary=bounded)

    results = await asyncio.gather(
        *(agent.execute_task({"user_id": "u1", "action": f"search_{i}"}) for i in range(6))
    )
    assert all(r.status == "completed" for r in results)
    assert peak_active <= 2


# =============================================================================
# TIMEOUT ENFORCEMENT
# =============================================================================

@pytest.mark.asyncio
async def test_per_task_timeout_triggers_cleanly_and_records_audit():
    class SlowAgent(ResearchSpecialistAgent):
        async def _execute_specialist_task(self, task_input: AgentTaskInput, context: AgentContext) -> Any:
            await asyncio.sleep(1.0)
            return {"finished": True}

    spec = get_specialist_spec("research")
    short_boundary = spec.boundary.model_copy(update={"timeout_seconds": 0.05})
    agent = SlowAgent(spec=spec, boundary=short_boundary)

    # Even if input asks for a longer timeout (5.0s), boundary caps it to 0.05s
    output = await agent.execute_task(
        {
            "user_id": "tim",
            "action": "deep_search",
            "timeout_seconds": 5.0,
        }
    )

    assert isinstance(output, AgentTaskOutput)
    assert output.status == "timeout"
    assert output.error is not None
    assert "timed out" in output.error.lower()
    assert agent.state == AgentState.IDLE
    assert agent.get_stats()["tasks_failed"] == 1

    logs = get_audit_log(agent_id=agent.agent_id, user_id="tim")
    assert len(logs) == 1
    assert logs[0].error == output.error
    assert logs[0].duration_ms >= 30.0


# =============================================================================
# HITL SENSITIVE ACTION VALIDATION & NON-BYPASSABILITY
# =============================================================================

@pytest.mark.parametrize(
    "category,action_name,payload",
    [
        ("payment", "process_payment", {"amount": 49.99, "currency": "USD"}),
        ("email_or_message", "send_email", {"to": "ceo@example.com", "subject": "Update"}),
        ("delete_data", "delete_file", {"path": "/workspace/archive.zip"}),
        ("security_change", "grant_permission", {"user": "guest", "role": "admin"}),
        ("privileged_command", "run_shell_command", {"command": "sudo systemctl restart jarvis"}),
    ],
)
def test_requires_hitl_confirmation_for_all_5_categories_is_non_bypassable(
    category: str,
    action_name: str,
    payload: dict[str, Any],
):
    assert category in SENSITIVE_ACTION_CATEGORIES
    permissive_boundary = AgentPermissionBoundary(sensitive_actions_requiring_hitl=[])

    # Without approval: ALWAYS True, even with empty boundary list
    assert requires_hitl_confirmation(action_name, payload, permissive_boundary) is True
    assert requires_hitl_confirmation(category, {}, permissive_boundary) is True

    # Bypass attempts must NEVER suppress HITL confirmation
    for bypass_payload in (
        {**payload, "bypass_hitl": True},
        {**payload, "skip_hitl": True},
        {**payload, "force": True},
        {**payload, "approved": "true"},
        {**payload, "approved": 1},
        {**payload, "approval_token": "   "},
        {**payload, "approved": False, "approval_token": "tok-override"},
    ):
        assert requires_hitl_confirmation(action_name, bypass_payload, permissive_boundary) is True

    # Plaintext approved=True or forged tokens MUST NOT satisfy HITL confirmation
    assert requires_hitl_confirmation(action_name, {**payload, "approved": True}, permissive_boundary) is True
    assert requires_hitl_confirmation(
        action_name, {**payload, "approval_token": "hitl-forged-001"}, permissive_boundary
    ) is True

    # Real cryptographic SecurityGovernanceEngine token satisfies confirmation
    from security.security_governance import PermissionCategory, get_security_governance
    gov = get_security_governance()
    assessment = gov.assess_action(action=action_name, params=payload, category=PermissionCategory.SYSTEM_SETTINGS, user_id="spec-u1", session_id="spec-s1", requires_approval_hint=True)
    rec = gov.create_approval_request(assessment, action=action_name, params=payload, user_id="spec-u1", session_id="spec-s1")
    gov.resolve_approval(rec.approval_id, True, user_id="spec-u1")
    real_token = gov.get_approval_token(rec.approval_id, user_id="spec-u1")
    assert real_token
    assert (
        requires_hitl_confirmation(
            action_name,
            {**payload, "approval_token": real_token},
            permissive_boundary,
            user_id="spec-u1",
            session_id="spec-s1",
            consume=True,
        )
        is False
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "role,action_name,category,payload",
    [
        ("automation", "process_payment", "payment", {"amount": 120.0}),
        ("personal_assistant", "send_email", "email_or_message", {"to": "team@example.com"}),
        ("file_management", "delete_data", "delete_data", {"target": "old_logs"}),
        ("security", "security_change", "security_change", {"policy": "rotate_keys"}),
        ("orchestrator", "privileged_command", "privileged_command", {"command": "sudo reboot"}),
    ],
)
async def test_hitl_gate_blocks_all_5_categories_until_approved(
    role: str,
    action_name: str,
    category: str,
    payload: dict[str, Any],
):
    roster = build_specialist_roster()
    agent = roster[role]

    # 1. Unapproved execution MUST gate with awaiting_hitl_approval
    gated = await agent.execute_task(
        {
            "user_id": "operator-1",
            "action": action_name,
            "payload": payload,
        }
    )
    assert gated.status == "awaiting_hitl_approval"
    assert gated.hitl_required is True
    assert gated.approval_status == "awaiting_hitl_approval"
    assert gated.sensitivity == category
    assert gated.result is None

    approval_id = gated.metadata.get("approval_id")
    assert approval_id is not None
    hil_req = get_human_in_loop().get_approval(approval_id)
    assert hil_req is not None
    assert hil_req.status == InterruptStatus.PENDING

    # 2. Mint genuine cryptographic single-use approval token and execute cleanly
    from security.security_governance import PermissionCategory, get_security_governance
    gov = get_security_governance()
    assessment = gov.assess_action(action=action_name, params=payload, category=PermissionCategory.SYSTEM_SETTINGS, user_id="operator-1", session_id="default", requires_approval_hint=True)
    rec = gov.create_approval_request(assessment, action=action_name, params=payload, user_id="operator-1", session_id="default")
    gov.resolve_approval(rec.approval_id, True, user_id="operator-1")
    real_token = gov.get_approval_token(rec.approval_id, user_id="operator-1")
    assert real_token

    approved = await agent.execute_task(
        {
            "user_id": "operator-1",
            "action": action_name,
            "payload": {**payload, "approval_token": real_token},
        }
    )
    assert approved.status == "completed"
    assert approved.hitl_required is True
    assert approved.approval_status == "approved"
    assert approved.sensitivity == category
    assert approved.result is not None


# =============================================================================
# AUDIT LOGGING
# =============================================================================

@pytest.mark.asyncio
async def test_audit_log_captures_executions_and_supports_filtering():
    pa = PersonalAssistantSpecialistAgent()

    from security.security_governance import PermissionCategory, get_security_governance
    gov = get_security_governance()
    assessment = gov.assess_action(action="send_email", params={"to": "x@y.com"}, category=PermissionCategory.EMAIL, user_id="u2", session_id="default", requires_approval_hint=True)
    rec = gov.create_approval_request(assessment, action="send_email", params={"to": "x@y.com"}, user_id="u2", session_id="default")
    gov.resolve_approval(rec.approval_id, True, user_id="u2")
    u2_token = gov.get_approval_token(rec.approval_id, user_id="u2")

    await pa.execute_task({"user_id": "u1", "action": "summarize_inbox"})
    await pa.execute_task({"user_id": "u1", "action": "send_email", "payload": {"to": "x@y.com"}})
    await pa.execute_task(
        {"user_id": "u2", "action": "send_email", "payload": {"to": "x@y.com", "approval_token": u2_token}}
    )

    all_entries = get_audit_log()
    assert len(all_entries) == 3

    for entry in all_entries:
        assert isinstance(entry, AgentAuditEntry)
        assert isinstance(entry.timestamp, datetime)
        assert entry.agent_id == "specialist.personal_assistant"
        assert entry.user_id in ("u1", "u2")
        assert entry.action in ("summarize_inbox", "send_email")
        assert entry.sensitivity in ("standard", "email_or_message")
        assert isinstance(entry.hitl_required, bool)
        assert entry.approval_status in ("not_required", "awaiting_hitl_approval", "approved")
        assert entry.duration_ms >= 0.0
        assert entry.error is None

    u1_entries = get_audit_log(user_id="u1")
    assert len(u1_entries) == 2
    assert get_audit_log(action="summarize_inbox")[0].approval_status == "not_required"
    assert len(get_audit_log(limit=1)) == 1
    assert get_audit_log(limit=1)[0].user_id == "u2"

    # Direct record_audit helper works with kwargs or AgentAuditEntry
    manual = record_audit(
        agent_id="specialist.security",
        user_id="auditor",
        action="inspect_policy",
        sensitivity="standard",
        hitl_required=False,
        approval_status="not_required",
        duration_ms=1.25,
        error=None,
    )
    assert manual.agent_id == "specialist.security"
    assert len(get_audit_log(agent_id="specialist.security")) == 1
