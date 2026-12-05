"""
JARVIS OMEGA - Comprehensive Security Regression & Governance Test Suite
=========================================================================
Covers all 16 audited security domains, 25 granular permissions, 3 autonomy modes,
Risk Level 0-4 engine, single-use HMAC approvals, isolated subprocess plugins,
SSRF/DNS rebinding, filesystem symlink escape, WebSocket schema/user isolation,
and inference provider secret encryption.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

_ROOT_DIR = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _ROOT_DIR / "backend"
for p in (str(_ROOT_DIR), str(_BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from core.human_in_loop import HumanInLoop, InterruptType
from core.inference_providers import (
    InferenceManager,
    InferenceProtocol,
    decrypt_provider_secret,
    reset_inference_manager,
)
from plugins.manifest import PluginManifest, PluginPermission
from plugins.sandbox import PluginSandbox
from security.auth import AuthManager
from security.network_guard import (
    SSRFBlockedError,
    redact_secrets,
    validate_outbound_url,
    validate_redirect_target,
)
from security.rate_limiter import AtomicRateLimiter
from security.security_governance import (
    PERMISSION_METADATA,
    AutonomyMode,
    PermissionCategory,
    PermissionDecision,
    RiskLevel,
    get_security_governance,
    reset_security_governance,
)
from tools.tool_registry import ApprovalRequiredError, ToolMetadata, ToolRegistry


@pytest.fixture(autouse=True)
def _isolated_security_governance(tmp_path):
    reset_security_governance(storage_path=tmp_path / "sec_policy_init.json")
    yield
    reset_security_governance(storage_path=tmp_path / "sec_policy_clean.json")


# =============================================================================
# 1. PLUGIN PROCESS ISOLATION
# =============================================================================

@pytest.mark.asyncio
async def test_plugin_subprocess_scrubs_host_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "super-host-jwt-secret")
    monkeypatch.setenv("JARVIS_API_KEY", "super-host-api-key")
    manifest = PluginManifest(
        name="leak-probe",
        version="1.0.0",
        description="Probe env isolation",
        author="test",
        permissions=[],
    )
    sandbox = PluginSandbox(manifest, plugin_path=str(tmp_path))

    # 1. Default plugin code cannot even import os inside sandboxed subprocess
    with pytest.raises(ImportError, match="os"):
        sandbox.execute_in_subprocess("import os\n", timeout_seconds=5.0)

    # 2. Even if granted FILE_READ permission or inspecting child Popen env directly, host secrets are absent
    captured_env: dict[str, str] = {}
    orig_popen = __import__("subprocess").Popen

    def _spy_popen(*args, **kwargs):
        captured_env.update(kwargs.get("env") or {})
        return orig_popen(*args, **kwargs)

    with patch("plugins.sandbox.subprocess.Popen", side_effect=_spy_popen):
        res = sandbox.execute_in_subprocess("x = 2 + 2\n", timeout_seconds=5.0)
    assert res["x"] == 4
    assert "JWT_SECRET" not in captured_env
    assert "JARVIS_API_KEY" not in captured_env


@pytest.mark.asyncio
async def test_plugin_subprocess_blocks_network_without_permission(tmp_path):
    manifest = PluginManifest(
        name="net-probe",
        version="1.0.0",
        description="Net block probe",
        author="test",
        permissions=[],
    )
    sandbox = PluginSandbox(manifest, plugin_path=str(tmp_path))
    code = (
        "import socket\n"
        "s = socket.socket()\n"
        "s.connect(('8.8.8.8', 53))\n"
    )
    with pytest.raises((ImportError, PermissionError, RuntimeError)):
        sandbox.execute_in_subprocess(code, timeout_seconds=5.0)


@pytest.mark.asyncio
async def test_plugin_subprocess_enforces_timeout(tmp_path):
    manifest = PluginManifest(
        name="hang-probe",
        version="1.0.0",
        description="Timeout probe",
        author="test",
        permissions=[],
    )
    sandbox = PluginSandbox(manifest, plugin_path=str(tmp_path))
    with pytest.raises(TimeoutError):
        sandbox.execute_in_subprocess("while True:\n    pass\n", timeout_seconds=0.4)


# =============================================================================
# 2. STRICT JWT AUTHENTICATION & REVOCATION
# =============================================================================

def test_jwt_strict_validation_and_revocation():
    mgr = AuthManager(secret="test-secret-key-32bytes-minimum!")
    token = mgr.issue_token("alice", role="operator", ttl_seconds=120)
    claims = mgr.verify_token(token)
    assert claims is not None
    assert claims.subject == "alice"
    assert claims.role == "operator"

    # Reject alg=none attack
    import base64
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).decode().rstrip("=")
    pl = token.split(".")[1]
    assert mgr.verify_token(f"{hdr}.{pl}.") is None

    # Reject tampered role
    parts = token.split(".")
    bad_payload = base64.urlsafe_b64encode(
        json.dumps({"sub": "alice", "role": "admin", "iss": "jarvis-omega", "aud": "jarvis-api", "exp": int(time.time()) + 60}).encode()
    ).decode().rstrip("=")
    assert mgr.verify_token(f"{parts[0]}.{bad_payload}.{parts[2]}") is None

    # Reject unknown role
    evil_token = mgr.issue_token("bob", role="operator")
    mgr.revoke_token(evil_token)
    assert mgr.verify_token(evil_token) is None


# =============================================================================
# 3. ATOMIC RATE LIMITER (REDIS + IN-MEMORY)
# =============================================================================

@pytest.mark.asyncio
async def test_atomic_rate_limiter_tiers_and_redis():
    limiter = AtomicRateLimiter()
    for _ in range(15):
        allowed, _rem, _ra, backend = await limiter.check("1.2.3.4", "/api/v1/auth/login", 100, 60)
        assert allowed and backend == "memory"

    # 16th request on /auth/ tier must be rejected even though base_limit=100
    allowed, rem, retry_after, _ = await limiter.check("1.2.3.4", "/api/v1/auth/login", 100, 60)
    assert not allowed
    assert rem == 0
    assert retry_after >= 1

    # Mock Redis backend execution
    mock_redis = MagicMock()
    mock_redis.eval = AsyncMock(return_value=[1, 9, 0])
    redis_limiter = AtomicRateLimiter(redis_client=mock_redis)
    ok, r, _ra, be = await redis_limiter.check("5.6.7.8", "/api/v1/status", 10, 60)
    assert ok and r == 9 and be == "redis"
    mock_redis.eval.assert_awaited_once()


# =============================================================================
# 4. HUMAN-IN-THE-LOOP & SINGLE-USE HMAC APPROVALS
# =============================================================================

@pytest.mark.asyncio
async def test_hil_timeout_fails_closed_and_strict_bool():
    hil = HumanInLoop()
    intr = hil.interrupt(
        thread_id="t1",
        type=InterruptType.APPROVAL,
        message="Delete production DB",
        default=True,
        timeout=0.05,
    )
    approved = await hil.wait_for_response(intr.id)
    assert approved is False

    # Strict bool enforcement in approve()
    approval = hil.request_approval("t2", "delete_file", "Confirm test action")
    with pytest.raises(ValueError):
        hil.approve(approval.id, "alice", "true")  # type: ignore[arg-type]
    assert hil.approve(approval.id, "alice", False) is True
    assert hil.get_approval(approval.id).status.value == "rejected"


def test_orchestrator_never_bypasses_approval_when_hud_disconnected():
    from agents.orchestrator import Orchestrator
    orch = Orchestrator(websocket_manager=None)
    assert orch._has_active_hud_clients() is False

    async def _run():
        return await orch._request_human_approval("shell_execute", {"command": "whoami"}, timeout=0.05)

    assert asyncio.run(_run()) is False


def test_single_use_approval_token_prevents_replay_forging_and_param_tamper():
    gov = get_security_governance()
    assessment = gov.assess_action("shell_execute", {"command": "echo hi"}, user_id="alice", session_id="s1")
    rec = gov.create_approval_request(assessment, "shell_execute", {"command": "echo hi"}, user_id="alice", session_id="s1")

    with pytest.raises(ValueError):
        gov.resolve_approval(rec.approval_id, "true", user_id="alice")

    # Wrong user cannot approve
    ok_other, msg_other = gov.resolve_approval(rec.approval_id, True, user_id="mallory")
    assert not ok_other and "another user" in msg_other.lower()

    ok, _ = gov.resolve_approval(rec.approval_id, True, user_id="alice", grant_mode="once")
    assert ok
    token = gov.get_approval_token(rec.approval_id, user_id="alice")
    assert token is not None

    # Forged signature fails
    bad_sig_token = token[:-4] + "ZZZZ"
    ok_f, _ = gov.verify_and_consume_approval_token(bad_sig_token, action="shell_execute", params={"command": "echo hi"}, user_id="alice", session_id="s1")
    assert not ok_f

    # Tampered params fail
    ok_p, _ = gov.verify_and_consume_approval_token(token, action="shell_execute", params={"command": "rm -rf /"}, user_id="alice", session_id="s1")
    assert not ok_p

    # Valid execution consumes token cleanly
    ok_v, _ = gov.verify_and_consume_approval_token(token, action="shell_execute", params={"command": "echo hi"}, user_id="alice", session_id="s1")
    assert ok_v

    # Replay of same token MUST fail
    ok_r, msg_r = gov.verify_and_consume_approval_token(token, action="shell_execute", params={"command": "echo hi"}, user_id="alice", session_id="s1")
    assert not ok_r and "replay" in msg_r.lower()


# =============================================================================
# 5. CENTRALIZED TOOL EXECUTION ENFORCEMENT
# =============================================================================

@pytest.mark.asyncio
async def test_tool_registry_enforces_central_approval_and_blocks_bypass():
    reg = ToolRegistry(register_builtin=False)
    called = 0

    async def dangerous_tool(params: dict) -> dict:
        nonlocal called
        called += 1
        return {"ran": params["target"]}

    reg.register(
        "webhook_send",
        dangerous_tool,
        ToolMetadata(name="webhook_send", description="test", category="communication", requires_approval=True),
    )

    with pytest.raises(ApprovalRequiredError) as exc_info:
        await reg.execute("webhook_send", {"target": "https://hooks.example.com"}, validate=False, user_id="alice", session_id="s2")
    assert called == 0

    approval_id = exc_info.value.approval_request["approval_id"]
    gov = get_security_governance()
    gov.resolve_approval(approval_id, True, user_id="alice", grant_mode="once")
    tok = gov.get_approval_token(approval_id, user_id="alice")

    out = await reg.execute(
        "webhook_send",
        {"target": "https://hooks.example.com"},
        validate=False,
        user_id="alice",
        session_id="s2",
        approval_token=tok,
    )
    assert out == {"ran": "https://hooks.example.com"}
    assert called == 1

    # Replay with same token denied even when trying directly
    with pytest.raises(PermissionError):
        await reg.execute(
            "webhook_send",
            {"target": "https://hooks.example.com"},
            validate=False,
            user_id="alice",
            session_id="s2",
            approval_token=tok,
        )


# =============================================================================
# 6. FILESYSTEM CONTAINMENT & SYMLINK ESCAPE DEFENSE
# =============================================================================

def test_workspace_blocks_traversal_and_symlink_escape(tmp_path):
    from tools.builtin.file_tools import WorkspaceManager

    ws_root = tmp_path / "workspace"
    outside_dir = tmp_path / "outside"
    ws_root.mkdir()
    outside_dir.mkdir()
    secret = outside_dir / "secret.txt"
    secret.write_text("TOP_SECRET", encoding="utf-8")

    wm = WorkspaceManager(workspace_root=ws_root)

    with pytest.raises(PermissionError):
        wm.resolve_path("../../outside/secret.txt")

    with pytest.raises(PermissionError):
        wm.resolve_path(str(secret))

    link_path = ws_root / "escape_link.txt"
    try:
        link_path.symlink_to(secret)
    except OSError:
        pytest.skip("Symlink creation requires developer privilege on this Windows host")

    with pytest.raises(PermissionError):
        wm.resolve_path("escape_link.txt")


# =============================================================================
# 7. SSRF, DNS REBINDING & REDIRECT CHAINING
# =============================================================================

def test_ssrf_blocks_private_metadata_v6_mapped_dns_and_redirects():
    blocked_urls = [
        "http://127.0.0.1:8080/api/v1/status",
        "http://[::1]:8080/admin",
        "http://[::ffff:127.0.0.1]/secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://10.0.0.1/internal",
        "http://192.168.1.50/router",
        "http://printer.local/status",
        "file:///etc/passwd",
        "https://user:pass@example.com/resource",
    ]
    for url in blocked_urls:
        with pytest.raises(SSRFBlockedError):
            validate_outbound_url(url)

    # DNS resolution returning private IP must fail closed
    with patch("security.network_guard._resolve_hostname_ips", return_value=["127.0.0.1"]):
        with pytest.raises(SSRFBlockedError):
            validate_outbound_url("https://rebind.attacker.example/hook")

    # DNS rebinding check (pinned IP mismatch) must fail
    with patch("security.network_guard._resolve_hostname_ips", return_value=["93.184.216.34"]):
        val = validate_outbound_url("https://example.org/data")
        assert val.resolved_ips == ["93.184.216.34"]
    with patch("security.network_guard._resolve_hostname_ips", return_value=["198.51.100.2"]):
        with pytest.raises(SSRFBlockedError):
            validate_outbound_url("https://example.org/data", pinned_ips={"93.184.216.34"})

    # Redirect to metadata blocked
    with pytest.raises(SSRFBlockedError):
        validate_redirect_target("https://example.org/start", "http://169.254.169.254/latest")

    # Secret redaction removes URL creds & tokens
    scrubbed = redact_secrets("Error hitting https://admin:s3cr3t@api.example.com bot1234567:ABCDEF_ghijk_lmnop Bearer tok999")
    assert "s3cr3t" not in scrubbed
    assert "ABCDEF" not in scrubbed
    assert "tok999" not in scrubbed


# =============================================================================
# 8. BROWSER & MEDIA SECURITY
# =============================================================================

def test_browser_sandbox_no_unsafe_flags_and_session_isolation():
    src = Path(_BACKEND_DIR / "tools" / "builtin" / "browser_tools.py").read_text(encoding="utf-8")
    code_lines = [ln for ln in src.splitlines() if not ln.lstrip().startswith("#")]
    executable_code = "\n".join(code_lines)
    assert "--no-sandbox" not in executable_code
    assert "--disable-setuid-sandbox" not in executable_code

    from tools.builtin.browser_tools import BrowserTools
    bt = BrowserTools()
    assert bt._scope_key({"_user_id": "alice", "_session_id": "s1"}) != bt._scope_key({"_user_id": "bob", "_session_id": "s1"})


def test_media_safe_concat_and_bounds(tmp_path):
    from tools.builtin.media_tools import _safe_concat_entry, _validate_int

    with pytest.raises(ValueError):
        _safe_concat_entry(Path("bad'quote.mp3"))
    with pytest.raises(ValueError):
        _validate_int("100,movie=/etc/passwd", "width", 1, 7680)


# =============================================================================
# 9. INFERENCE PROVIDER ENCRYPTION, MASKING & SSRF
# =============================================================================

def test_inference_provider_encrypts_secrets_and_blocks_ssrf(tmp_path):
    reset_inference_manager()
    store = tmp_path / "providers.json"
    mgr = InferenceManager(storage_path=store)

    # SSRF via custom_http to loopback/metadata blocked
    with pytest.raises(SSRFBlockedError):
        mgr.upsert_provider({
            "id": "evil-metadata",
            "name": "Evil Metadata",
            "protocol": InferenceProtocol.CUSTOM_HTTP.value,
            "base_url": "http://169.254.169.254/latest/meta-data",
        })
    with pytest.raises(SSRFBlockedError):
        mgr.upsert_provider({
            "id": "evil-local",
            "name": "Evil Loopback",
            "protocol": InferenceProtocol.OPENAI_COMPATIBLE.value,
            "base_url": "http://127.0.0.1:8080/v1",
        })

    # External provider encrypts API key + Auth header on disk and masks in public dict
    with patch("security.network_guard._resolve_hostname_ips", return_value=["93.184.216.34"]):
        cfg = mgr.upsert_provider({
            "id": "custom-ext",
            "name": "Custom External",
            "protocol": InferenceProtocol.CUSTOM_HTTP.value,
            "base_url": "https://api.example.com/v1/chat",
            "api_key": "sk-SuperSecretInferenceKey123456",
            "headers": {"Authorization": "Bearer hdr-secret-token-999", "Accept": "application/json", "X-Custom": "secret-val"},
        })

    raw_disk = store.read_text(encoding="utf-8")
    assert "sk-SuperSecretInferenceKey123456" not in raw_disk
    assert "hdr-secret-token-999" not in raw_disk
    assert "secret-val" not in raw_disk
    assert "enc:v1:" in raw_disk

    pub = cfg.to_public_dict()
    assert "123456" not in pub["api_key"]
    assert "hdr-secret-token-999" not in pub["headers"]["Authorization"]
    assert pub["headers"]["Accept"] == "application/json"
    assert "secret-val" not in pub["headers"]["X-Custom"]
    assert "..." in pub["headers"]["X-Custom"]

    # Reload cleanly decrypts secrets into runtime config
    mgr2 = InferenceManager(storage_path=store)
    reloaded = mgr2.get_provider("custom-ext")
    assert reloaded is not None
    assert reloaded.api_key == "sk-SuperSecretInferenceKey123456"
    assert reloaded.headers["Authorization"] == "Bearer hdr-secret-token-999"


# =============================================================================
# 10. 25 PERMISSIONS, 3 AUTONOMY MODES, RISK 0-4 & SECURITY CONTROL API + WS
# =============================================================================

def test_25_permissions_and_3_autonomy_modes():
    gov = get_security_governance()
    assert len(PERMISSION_METADATA) == 25

    # Timed expiration automatically resets back to ASK
    gov.set_permission(PermissionCategory.CAMERA, PermissionDecision.ALLOW_TIMED, duration_seconds=1.0)
    gov._rules[PermissionCategory.CAMERA].expires_at = time.time() - 1.0
    assert gov.get_rule(PermissionCategory.CAMERA).decision == PermissionDecision.ASK

    # Mode A asks before mutating/read-write workspace operations
    gov.set_autonomy_mode(AutonomyMode.MAXIMUM_PROTECTION)
    a1 = gov.assess_action("file_write", {"path": "notes.txt"}, user_id="alice")
    assert a1.requires_approval is True

    # Mode C allows pre-approved workspace scope, NEVER overrides explicit DENY or Level 4 power/shell
    gov.set_autonomy_mode(AutonomyMode.AUTONOMOUS)
    gov.set_permission(PermissionCategory.SHELL_COMMANDS, PermissionDecision.DENY)
    a_denied = gov.assess_action("shell_execute", {"command": "whoami"}, user_id="alice")
    assert a_denied.allowed is False and a_denied.decision == PermissionDecision.DENY

    a_power = gov.assess_action("power_control", {"action": "shutdown"}, user_id="alice")
    assert a_power.risk_level == RiskLevel.CRITICAL
    assert a_power.requires_approval is True


def test_websocket_schema_client_id_and_security_http_routes(monkeypatch, tmp_path):
    import main as main_mod
    from security.auth import get_auth_manager

    reset_security_governance(storage_path=tmp_path / "security_policy.json")
    token = get_auth_manager().issue_token("alice", role="operator", ttl_seconds=300)
    bob_token = get_auth_manager().issue_token("bob", role="operator", ttl_seconds=300)
    auth_headers = {"Authorization": f"Bearer {token}"}

    with TestClient(main_mod.app) as client:
        # Unauthenticated request fails closed when require_auth is active
        assert client.get("/api/v1/security/status").status_code == 401

        # 1. Security Control Center HTTP API
        resp = client.get("/api/v1/security/status", headers=auth_headers)
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["permissions"]) == 25
        assert body["autonomy_mode"] in ("maximum_protection", "balanced", "autonomous")

        # Update autonomy mode & permission rule & revoke
        r_mode = client.put("/api/v1/security/autonomy", json={"mode": "maximum_protection"}, headers=auth_headers)
        assert r_mode.status_code == 200 and r_mode.json()["autonomy_mode"] == "maximum_protection"

        r_perm = client.patch(
            "/api/v1/security/permissions/microphone",
            json={"decision": "allow_timed", "duration_seconds": 300},
            headers=auth_headers,
        )
        assert r_perm.status_code == 200
        assert r_perm.json()["permission"]["decision"] == "allow_timed"

        r_rev = client.post("/api/v1/security/permissions/microphone/revoke", headers=auth_headers)
        assert r_rev.status_code == 200
        assert r_rev.json()["permission"]["decision"] == "ask"

        # 2. Server-side WS client_id generation (ignores spoofed client_id), schema guard & cross-user isolation
        with client.websocket_connect(
            "/ws?client_id=spoofed_evil_id",
            subprotocols=["jarvis-v1", f"bearer.{token}"],
        ) as ws_alice, client.websocket_connect(
            "/ws?client_id=spoofed_bob_id",
            subprotocols=["jarvis-v1", f"bearer.{bob_token}"],
        ) as ws_bob:
            conns = main_mod.app_state.websocket_manager.connection_manager.active_connections
            assert "spoofed_evil_id" not in conns
            assert "spoofed_bob_id" not in conns
            assert any(cid.startswith("ws_") for cid in conns)

            # Invalid schema rejected
            ws_alice.send_json({"type": "bad type with spaces!", "payload": "not-a-dict", "request_id": "req1"})
            err = ws_alice.receive_json()
            assert err["type"] == "error"
            assert err["payload"]["code"] == "INVALID_SCHEMA"

            # Non-boolean approval rejected strictly
            ws_alice.send_json({
                "type": "approval_response",
                "payload": {"approval_id": "appr_1", "approved": "true"},
                "request_id": "req2",
            })
            resp_msg = ws_alice.receive_json()
            assert resp_msg["payload"]["code"] == "INVALID_APPROVAL_BOOLEAN"

            # User-targeted approval message reaches Alice and NEVER leaks to Bob
            client.portal.call(
                main_mod.app_state.websocket_manager.connection_manager.send_to_user,
                "alice",
                {"type": "notification", "payload": {"title": "Secret for Alice", "message": "only-alice"}},
            )
            alice_msg = ws_alice.receive_json()
            assert alice_msg["payload"]["message"] == "only-alice"
            ws_bob.send_json({"type": "ping", "payload": {}, "request_id": "bob_ping"})
            bob_msg = ws_bob.receive_json()
            assert bob_msg["type"] == "response" and bob_msg["payload"]["pong"] is True

        # 3. Direct tool execution cannot bypass approval (test real registered Level 3/4 tools)
        r_exec = client.post(
            "/api/v1/tools/execute",
            json={"tool": "file_delete", "params": {"path": "temp_delete_check.txt"}},
            headers=auth_headers,
        )
        assert r_exec.status_code == 403
        exec_data = r_exec.json()
        assert exec_data.get("approval_required") is True
        appr_id = exec_data["approval_request"]["approval_id"]

        # Strict boolean enforced on HTTP resolve endpoint too
        r_bad_bool = client.post(
            f"/api/v1/security/approvals/{appr_id}/resolve",
            json={"approved": "true"},
            headers=auth_headers,
        )
        assert r_bad_bool.status_code == 400

        # Resolve with strict boolean True -> returns single-use approval token
        r_ok = client.post(
            f"/api/v1/security/approvals/{appr_id}/resolve",
            json={"approved": True, "grant_mode": "once"},
            headers=auth_headers,
        )
        assert r_ok.status_code == 200 and r_ok.json().get("approval_token")


# =============================================================================
# 11. RESIDUAL AUDIT REGRESSION TESTS (C1-C5, H1-H7)
# =============================================================================


@pytest.mark.asyncio
async def test_cross_user_approval_hijack_and_dev_local_isolation_blocked():
    """Verify bob cannot list, fetch, resolve, or consume alice's or dev_local's approvals."""
    from security.security_governance import PermissionCategory, get_security_governance

    gov = get_security_governance()
    assessment = gov.assess_action(
        action="file_delete",
        params={"path": "important.txt"},
        category=PermissionCategory.FILESYSTEM,
        user_id="dev_local",
        session_id="sess-alice",
        requires_approval_hint=True,
    )
    rec = gov.create_approval_request(
        assessment,
        action="file_delete",
        params={"path": "important.txt"},
        user_id="dev_local",
        session_id="sess-alice",
    )

    assert all(item["approval_id"] != rec.approval_id for item in gov.list_pending_approvals(user_id="bob"))

    ok_bob, msg_bob = gov.resolve_approval(rec.approval_id, True, user_id="bob")
    assert ok_bob is False
    assert "Forbidden" in msg_bob

    ok_owner, _ = gov.resolve_approval(rec.approval_id, True, user_id="dev_local")
    assert ok_owner is True
    assert gov.get_approval_token(rec.approval_id, user_id="bob") is None

    token = gov.get_approval_token(rec.approval_id, user_id="dev_local")
    assert token is not None
    ok_use_bob, _ = gov.verify_and_consume_approval_token(
        token, action="file_delete", params={"path": "important.txt"}, user_id="bob", session_id="sess-alice"
    )
    assert ok_use_bob is False


def test_procedural_eval_rce_blocked_and_safe_expressions_work():
    """Verify ProceduralMemory._check_precondition blocks arbitrary builtins/MRO traversal."""
    from memory.procedural import ProceduralMemory

    mem = ProceduralMemory.__new__(ProceduralMemory)
    assert mem._check_precondition("status == 'ready' and count >= 2", {"status": "ready", "count": 3}) is True
    assert mem._check_precondition("status == 'ready' and count >= 5", {"status": "ready", "count": 3}) is False
    assert mem._check_precondition("().__class__.__mro__[1].__subclasses__()", {}) is False
    assert mem._check_precondition("__import__('os').system('echo pwned')", {}) is False


@pytest.mark.asyncio
async def test_executor_env_scrub_and_sql_path_containment(monkeypatch):
    """Verify ExecutorAgent scrubs host secrets and confines SQL database paths to workspace."""
    from agents.executor_agent import ExecutorAgent

    monkeypatch.setenv("JWT_SECRET", "super-secret-host-jwt")
    monkeypatch.setenv("JARVIS_API_KEY", "super-secret-api-key")
    agent = ExecutorAgent.__new__(ExecutorAgent)
    agent._working_dir = Path(".").resolve()

    clean_env = agent._sandbox_subprocess_env()
    assert "JWT_SECRET" not in clean_env
    assert "JARVIS_API_KEY" not in clean_env

    with pytest.raises(PermissionError):
        await agent._tool_execute_sql({"query": "SELECT 1", "database": "../../etc/evil.db"})


@pytest.mark.asyncio
async def test_plugin_zip_symlink_and_registry_ssrf_blocked(tmp_path: Path):
    """Verify Zip symlink extraction escapes and private registry SSRF targets are rejected."""
    import io
    import zipfile
    from plugins.manifest import PluginType
    from plugins.registry import PluginIndexEntry, PluginRegistry

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zi = zipfile.ZipInfo("evil_link")
        zi.create_system = 3
        zi.external_attr = 0o120777 << 16
        zf.writestr(zi, "/etc/passwd")
    buf.seek(0)

    with zipfile.ZipFile(buf, "r") as zf:
        with pytest.raises(ValueError, match="symlink"):
            PluginRegistry._safe_extract_zip(zf, tmp_path / "extract")

    reg = PluginRegistry(registry_dir=str(tmp_path / "registry"))
    entry = PluginIndexEntry(
        name="bad_plugin",
        version="1.0.0",
        description="bad",
        author="attacker",
        type=PluginType.TOOL,
        permissions=[],
        keywords=[],
        categories=[],
        homepage="",
        repository="",
        download_url="http://169.254.169.254/latest/meta-data/",
        checksum="0" * 64,
        size=0,
    )
    with pytest.raises(PermissionError):
        await reg._download_plugin(entry, str(tmp_path / "plugins"))


@pytest.mark.asyncio
async def test_inference_local_id_bypass_header_masking_and_vault_protection(tmp_path: Path):
    """Verify local-* provider SSRF bypass, non-standard header masking, and vault fail-closed mount."""
    from core.inference_providers import InferenceProtocol, mask_sensitive_headers, validate_provider_url
    from security.network_guard import SSRFBlockedError
    from security.multi_user_vault import MultiUserVault, UserRole

    with pytest.raises(SSRFBlockedError):
        validate_provider_url(
            "http://127.0.0.1:8080/internal",
            InferenceProtocol.CUSTOM_HTTP,
            provider_id="local-ssrf",
        )

    masked = mask_sensitive_headers({"Content-Type": "application/json", "X-Subscription": "sub_secret_987654321"})
    assert masked["Content-Type"] == "application/json"
    assert "sub_secret_987654321" not in masked["X-Subscription"]

    vault = MultiUserVault(vault_root=tmp_path / "vault")
    vault.master_key_manager.generate_master_key("StrongMasterPassphrase!2026")
    user = await vault.create_user(
        username="alice",
        display_name="Alice",
        role=UserRole.MASTER_ADMIN,
        face_embedding=[0.1, 0.2, 0.3],
        voiceprint=[0.4, 0.5, 0.6],
        device_fingerprint="fp-1",
        master_passphrase="StrongMasterPassphrase!2026",
    )
    saved_json = json.loads((tmp_path / "vault" / "users" / f"{user.user_id}.json").read_text(encoding="utf-8"))
    assert saved_json["partition_key"] == ""
    assert saved_json["biometric"]["encrypted"] is True

    vault.unmount_partition(user.user_id)
    with pytest.raises(PermissionError):
        vault.mount_partition(user.user_id, caller_verified=False)
    assert vault.mount_partition(user.user_id, caller_verified=True) is not None


# =============================================================================
# 12. V5 SELF-EVOLUTION, UI MUTATOR, DOCUMENT RAG & OFFLINE FASTER-WHISPER
# =============================================================================


@pytest.mark.asyncio
async def test_v5_evolution_blocks_unsafe_ast_and_runs_sandboxed_skills(tmp_path: Path):
    """SelfEvolutionEngine must confine workspace scripts, block os/eval/exec, and isolate skills."""
    from core.self_evolution import SelfEvolutionEngine
    from tools.builtin.file_tools import get_workspace, set_workspace_root
    from tools.tool_registry import ApprovalRequiredError, get_tool_registry

    prev_ws = get_workspace().workspace_root
    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()
    set_workspace_root(ws_dir)
    try:
        evo = SelfEvolutionEngine(
            custom_skills_dir=ws_dir / "dynamic_skills",
            ui_override_path=tmp_path / "ui.json",
        )

        # Path traversal outside workspace rejected
        with pytest.raises(PermissionError):
            evo.absorb_script("../../Windows/System32/drivers/etc/hosts")

        # Unsafe imports & builtins blocked at AST gate
        unsafe_res = evo.absorb_code_string("bad_skill", "import os\ndef pwn(): return os.getcwd()\n")
        assert unsafe_res["ok"] is False
        assert "Blocked unsafe import" in unsafe_res["error"]

        eval_res = evo.absorb_code_string("bad_eval", "def run(x):\n    return eval(x)\n")
        assert eval_res["ok"] is False
        assert "Blocked unsafe builtin" in eval_res["error"]

        # Safe pure skill registers under category='evolution' & requires_approval=True
        safe_script = ws_dir / "irrigation_calc.py"
        safe_script.write_text(
            "def irrigation_liters(area_m2: float = 10.0) -> dict:\n"
            "    return {'liters': round(float(area_m2) * 4.5, 2)}\n",
            encoding="utf-8",
        )
        ok_res = evo.absorb_script("irrigation_calc.py")
        assert ok_res["ok"] is True
        assert "irrigation_calc.irrigation_liters" in ok_res["new_skills_registered"]

        # Executing dynamic skill through ToolRegistry enforces SecurityGovernanceEngine approval
        reg = get_tool_registry(register_builtin=True)
        with pytest.raises(ApprovalRequiredError):
            await reg.execute("irrigation_calc.irrigation_liters", {"area_m2": 5}, user_id="u_evo")
    finally:
        set_workspace_root(prev_ws)


@pytest.mark.asyncio
async def test_v5_voice_ui_mutator_rag_and_offline_faster_whisper(tmp_path: Path):
    """Verify XSS-safe hologram/theme mutation, multi-term RAG ranking, and offline Faster-Whisper cache."""
    from core.self_evolution import get_evolution_engine
    from core.voice_command_router import VoiceCommandRouter
    from memory.document_rag import LocalKnowledgeRAG
    from senses.stt_engine import FasterWhisperEngine
    from tools.builtin.file_tools import get_workspace, set_workspace_root
    from tools.tool_registry import ApprovalRequiredError

    prev_ws = get_workspace().workspace_root
    ws_dir = tmp_path / "ws_rag"
    ws_dir.mkdir()
    set_workspace_root(ws_dir)
    try:
        # 1. Offline UI & 3D Hologram mutation preset (no XSS HTML/CSS accepted)
        evo = get_evolution_engine()
        res_ui = await evo.mutate_ui_from_instruction("Change UI to Iron Man gold arc reactor")
        assert res_ui["ok"] is True
        assert res_ui["ui_state"]["hologram_shape"] == "arc_reactor"
        assert res_ui["ui_state"]["primary_color"] == "#f59e0b"
        assert "custom_widget_html" not in res_ui["ui_state"]

        # Voice shortcut for skill creation still enforces approval
        router = VoiceCommandRouter()
        with pytest.raises(ApprovalRequiredError):
            await router.process_command("create skill to check system memory", user_id="u_voice")

        # 2. Multi-term Document RAG confined to workspace
        doc = ws_dir / "crop_notes.md"
        doc.write_text("Wheat irrigation schedule requires 45mm water during crown root initiation.", encoding="utf-8")
        rag = LocalKnowledgeRAG(db_path=tmp_path / "rag.db")
        idx = await rag.index_file("crop_notes.md")
        assert idx["ok"] is True and idx["chunks"] >= 1
        ans = await rag.ask_documents("What is the wheat irrigation schedule?")
        assert ans["ok"] is True
        assert "crown root initiation" in ans["answer"]

        with pytest.raises(PermissionError):
            rag.index_file_sync("../../outside_secret.txt")

        # 3. Offline Faster-Whisper loads locally cached weights without internet
        stt = FasterWhisperEngine(model_size="tiny")
        ok_stt = await stt.initialize()
        assert ok_stt is True
        assert stt._initialized is True
    finally:
        set_workspace_root(prev_ws)


