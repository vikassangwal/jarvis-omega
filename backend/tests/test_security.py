"""
JARVIS OMEGA - Security Tests
==============================
Comprehensive tests for Anonymizer, BiometricLock, and Plugin Manifest/Sandbox/Loader.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException
from starlette.requests import Request

_BACKEND_DIR = str(Path(__file__).resolve().parents[1])
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from core.inference_providers import (
    InferenceManager,
    InferenceProtocol,
    reset_inference_manager,
)
from plugins import manifest as plugin_manifest_mod
from plugins import plugin_loader as plugin_loader_mod
from plugins import sandbox as plugin_sandbox_mod
from plugins.manifest import PluginManifest, PluginPermission
from plugins.sandbox import PluginSandbox, SandboxImportHook, load_plugin_module
from security import (
    Anonymizer,
    BiometricFactor,
    BiometricLock,
    DeviceFingerprint,
    EntityType,
    FaceEmbedding,
    FaceRecognizer,
    VerificationResult,
    anonymize_dict,
    anonymize_request,
    anonymize_text,
    get_anonymizer,
)
from security.auth import (
    ROLE_PERMISSIONS,
    AuthClaims,
    AuthManager,
    Permission,
    Role,
    has_permission,
    require_permission,
)


@pytest.fixture(autouse=True)
def reset_singletons():
    """Reset security singletons between tests without importing full voice/app stack."""
    import security.anonymizer as anon_mod
    import security.biometric_lock as bio_mod

    anon_mod._default_anonymizer = None
    bio_mod._global_biometric = None
    yield
    anon_mod._default_anonymizer = None
    bio_mod._global_biometric = None


# =============================================================================
# ANONYMIZER TESTS
# =============================================================================


def test_entity_types():
    """Test EntityType enum has expected values."""
    assert EntityType.EMAIL.value == "email"
    assert EntityType.PHONE.value == "phone"
    assert EntityType.API_KEY.value == "api_key"
    assert EntityType.JWT_TOKEN.value == "jwt_token"
    assert EntityType.PASSWORD.value == "password"
    assert EntityType.CREDIT_CARD.value == "credit_card"
    assert EntityType.SSN.value == "ssn"


def test_anonymizer_basic():
    """Test basic anonymization."""
    anonymizer = Anonymizer(deterministic=True)

    text = "Contact me at john.doe@example.com or call 555-123-4567"
    anonymized, meta = anonymizer.anonymize(text)

    assert "john.doe@example.com" not in anonymized
    assert "john" not in anonymized
    assert "example.com" not in anonymized
    assert "555-123-4567" not in anonymized
    assert "[EMAIL:tok_" in anonymized
    assert "[PHONE:tok_" in anonymized
    assert meta["replacements_made"] == 2


def test_anonymizer_zero_raw_substring_leakage():
    """Prove ZERO substrings of emails, secrets, passwords, JWTs, IPs, and URLs leak."""
    anonymizer = Anonymizer(deterministic=True)

    jwt_payload = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJhbGljZV9hZG1pbiIsInJvbGUiOiJzdXBlcnVzZXIifQ.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
    text = (
        "User: alice@example.com | "
        "API key: sk-SuperSecretKey987654321 | "
        "password=UltraSecretPass99 | "
        f"JWT: {jwt_payload} | "
        "IP: 10.42.99.17 | "
        "URL: https://internal.example.com/admin/export?token=topsecret999"
    )
    anonymized, meta = anonymizer.anonymize(text)

    forbidden_substrings = [
        "alice",
        "example.com",
        "sk-SuperSecretKey987654321",
        "SuperSecret",
        "UltraSecretPass99",
        "eyJhbGci",
        "SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c",
        "10.42.99.17",
        "internal.example.com",
        "topsecret999",
        "...",  # Old broken format [{original[:4]}...{token}]
    ]
    for sub in forbidden_substrings:
        assert sub not in anonymized, f"Leaked raw substring {sub!r} in {anonymized!r}"

    assert "[EMAIL:tok_" in anonymized
    assert "[API_KEY:tok_" in anonymized
    assert "[PASSWORD:tok_" in anonymized
    assert "[JWT:tok_" in anonymized
    assert "[IPV4:tok_" in anonymized
    assert "[URL:tok_" in anonymized
    assert meta["replacements_made"] == 6

    # Without explicit hash_map, zero PII is retained so text stays anonymized
    assert anonymizer.deanonymize(anonymized) == anonymized
    # With caller-supplied transient hash_map, round-trip restoration works
    restored = anonymizer.deanonymize(anonymized, hash_map=meta["hash_map"])
    assert restored == text


def test_anonymizer_deterministic():
    """Test deterministic anonymization produces consistent results and hashes cache keys."""
    anonymizer = Anonymizer(deterministic=True)

    text = "API key: sk-1234567890abcdef"
    anon1, _ = anonymizer.anonymize(text)
    anon2, _ = anonymizer.anonymize(text)

    assert anon1 == anon2
    assert "sk-1" not in anon1
    assert len(anonymizer._token_cache) == 1
    for cache_key, cache_val in anonymizer._token_cache.items():
        assert len(cache_key) == 32
        assert "sk-1234567890abcdef" not in cache_key
        assert isinstance(cache_val, tuple) and len(cache_val) == 2
        assert "sk-1234567890abcdef" not in cache_val[0]


def test_anonymizer_non_deterministic():
    """Test non-deterministic anonymization produces distinct opaque tokens."""
    anonymizer = Anonymizer(deterministic=False)

    text = "API key: sk-1234567890abcdef"
    anon1, _ = anonymizer.anonymize(text)
    anon2, _ = anonymizer.anonymize(text)

    assert "[API_KEY:tok_" in anon1
    assert "[API_KEY:tok_" in anon2
    assert "sk-1234567890abcdef" not in anon1
    assert anon1 != anon2


def test_anonymize_email():
    """Test email anonymization."""
    anonymizer = Anonymizer(deterministic=True)
    text = "Email: test.user@domain.com"
    anonymized, meta = anonymizer.anonymize(text, [EntityType.EMAIL])

    assert "test.user" not in anonymized
    assert "domain.com" not in anonymized
    assert "[EMAIL:tok_" in anonymized
    assert meta["replacements_made"] == 1


def test_anonymize_multiple_types():
    """Test anonymizing multiple entity types."""
    anonymizer = Anonymizer(deterministic=True)
    text = "Email: a@b.com, Phone: 555-123-4567, IP: 192.168.1.1"
    anonymized, meta = anonymizer.anonymize(text)

    assert "a@b.com" not in anonymized
    assert "555-123-4567" not in anonymized
    assert "192.168.1.1" not in anonymized
    assert meta["replacements_made"] >= 3


def test_anonymize_dict():
    """Test dictionary anonymization."""
    anonymizer = Anonymizer(deterministic=True)

    data = {
        "username": "john",
        "email": "john@example.com",
        "password": "secret123",
        "nested": {
            "api_key": "sk-abc123",
            "public": "visible",
        },
    }

    anonymized, meta = anonymizer.anonymize_dict(data)

    assert anonymized["username"] == "john"
    assert "[EMAIL:tok_" in anonymized["email"]
    assert "john" not in anonymized["email"]
    assert "[PASSWORD:tok_" in anonymized["password"]
    assert "secret123" not in anonymized["password"]
    assert "[API_KEY:tok_" in anonymized["nested"]["api_key"]
    assert "sk-abc123" not in anonymized["nested"]["api_key"]
    assert anonymized["nested"]["public"] == "visible"
    assert meta["total_replacements"] >= 3


def test_anonymize_request():
    """Test API request anonymization."""
    anonymizer = Anonymizer(deterministic=True)

    request = {
        "username": "user",
        "password": "secret",
        "api_key": "sk-12345",
        "data": "normal data",
    }

    anonymized = anonymizer.anonymize_request(request)

    assert anonymized["username"] == "user"
    assert "[PASSWORD:tok_" in anonymized["password"]
    assert "[API_KEY:tok_" in anonymized["api_key"]
    assert anonymized["data"] == "normal data"


def test_deanonymize():
    """Test deanonymization via explicit hash_map only (zero internal PII retention)."""
    anonymizer = Anonymizer(deterministic=True)

    text = "Email: test@example.com, Key: sk-abc123"
    anonymized, meta = anonymizer.anonymize(text)
    assert anonymizer.deanonymize(anonymized) == anonymized
    assert anonymizer.deanonymize(anonymized, hash_map=None) == anonymized

    restored_from_map = anonymizer.deanonymize(anonymized, hash_map=meta["hash_map"])
    assert restored_from_map == text

    fresh = Anonymizer(deterministic=True)
    assert fresh.deanonymize(anonymized, hash_map=meta["hash_map"]) == text


def test_anonymizer_no_original_data_retention(tmp_path: Path):
    """Prove ZERO original PII is retained in _token_cache, _reverse_cache, or disk."""
    legacy_store = tmp_path / "should_not_exist.enc"
    anonymizer = Anonymizer(
        deterministic=True,
        ttl_seconds=3600,
        persistence_path=legacy_store,
        encryption_key="legacy-ignored",
    )

    assert not hasattr(anonymizer, "_reverse_cache")

    secrets_list = [
        "alice@example.com",
        "123-45-6789",
        "sk-SuperSecretKey999888",
        "UltraSecretPass42",
        "555-867-5309",
    ]
    text = (
        f"Email: {secrets_list[0]} | SSN: {secrets_list[1]} | "
        f"API key: {secrets_list[2]} | password={secrets_list[3]} | "
        f"Phone: {secrets_list[4]}"
    )
    anonymized, meta = anonymizer.anonymize(text)

    assert not legacy_store.exists()
    assert len(anonymizer._token_cache) == 5
    for cache_key, (replacement_token, expiry_ts) in anonymizer._token_cache.items():
        assert isinstance(expiry_ts, float)
        for pii in secrets_list:
            assert pii not in cache_key
            assert pii not in replacement_token
            assert "alice" not in cache_key and "alice" not in replacement_token

    assert anonymizer.deanonymize(anonymized) == anonymized
    assert anonymizer.deanonymize(anonymized, hash_map=meta["hash_map"]) == text


def test_anonymizer_clear_expired():
    """Test TTL expiration cleanup on _token_cache via clear_expired()."""
    active_anon = Anonymizer(deterministic=True, ttl_seconds=600)
    active_anon.anonymize("Contact alice@example.com")
    assert active_anon.clear_expired() == 0
    assert active_anon.get_stats()["cache_size"] == 1

    expired_anon = Anonymizer(deterministic=True, ttl_seconds=0)
    expired_anon.anonymize("Contact bob@example.com and key sk-ExpireTest123")
    assert len(expired_anon._token_cache) == 2
    removed = expired_anon.clear_expired()
    assert removed == 2
    assert expired_anon.get_stats()["cache_size"] == 0


def test_anonymizer_cache():
    """Test anonymizer cache management."""
    anonymizer = Anonymizer(deterministic=True)

    text = "Key: sk-test123"
    anonymizer.anonymize(text)

    stats = anonymizer.get_stats()
    assert stats["cache_size"] > 0
    assert stats["reverse_cache_size"] == 0

    anonymizer.clear_cache()

    stats = anonymizer.get_stats()
    assert stats["cache_size"] == 0
    assert stats["reverse_cache_size"] == 0


def test_custom_pattern():
    """Test adding custom patterns."""
    anonymizer = Anonymizer(deterministic=True)

    anonymizer.add_custom_pattern(
        EntityType.USER_ID,
        r"EMP-\d{6}",
        "[EMPLOYEE_ID:{hash}]",
    )

    text = "Employee: EMP-123456"
    anonymized, _ = anonymizer.anonymize(text)

    assert "EMP-123456" not in anonymized
    assert "[EMPLOYEE_ID:tok_" in anonymized


def test_get_supported_types():
    """Test getting supported entity types."""
    anonymizer = Anonymizer()
    types = anonymizer.get_supported_types()

    assert "email" in types
    assert "phone" in types
    assert "api_key" in types
    assert "jwt_token" in types
    assert len(types) > 30


def test_convenience_functions():
    """Test convenience functions."""
    text = "Contact: test@example.com"
    anonymized, meta = anonymize_text(text)

    assert "[EMAIL:tok_" in anonymized
    assert meta["replacements_made"] == 1

    data = {"email": "a@b.com"}
    anon_dict, _ = anonymize_dict(data)
    assert "[EMAIL:tok_" in anon_dict["email"]

    request = {"password": "secret"}
    anon_req = anonymize_request(request)
    assert "[PASSWORD:tok_" in anon_req["password"]


# =============================================================================
# BIOMETRIC LOCK TESTS
# =============================================================================


async def test_biometric_liveness_never_fakes_pass():
    """FaceRecognizer must NOT return a hardcoded 0.7 passing liveness score without real liveness."""
    recognizer = FaceRecognizer()
    score = await recognizer.detect_liveness([[1, 2], [3, 4]])
    assert score == 0.0
    assert recognizer.last_liveness_verified is False


async def test_biometric_verify_liveness_fails_without_backend(tmp_path: Path):
    """Face verification with require_liveness=True fails when no real liveness signal exists."""
    lock = BiometricLock(config={"template_dir": str(tmp_path)})
    template = await lock.enroll_user("alice", pin="1234")
    template.face_embeddings.append(FaceEmbedding(embedding=[1.0, 0.0, 0.0], quality_score=0.9))
    lock.face_recognizer.extract_embedding = AsyncMock(
        return_value=FaceEmbedding(embedding=[1.0, 0.0, 0.0], quality_score=0.9)
    )

    result, details = await lock.verify(
        "alice",
        face_image=[[1, 2]],
        pin="1234",
        require_liveness=True,
        required_factors=[BiometricFactor.FACE, BiometricFactor.PIN],
    )
    assert result == VerificationResult.LIVENESS_FAILED
    assert details["liveness_verified"] is False


async def test_biometric_missing_required_factor_fails(tmp_path: Path):
    """Missing (None) required factors must fail verification rather than being skipped."""
    lock = BiometricLock(config={"template_dir": str(tmp_path)})
    await lock.enroll_user("alice", pin="1234")

    # PIN required but omitted
    result, details = await lock.verify(
        "alice",
        pin=None,
        required_factors=[BiometricFactor.PIN, BiometricFactor.DEVICE],
    )
    assert result != VerificationResult.SUCCESS
    assert details["factors"]["pin"]["result"] == VerificationResult.MISSING_FACTOR.value

    # DEVICE alone is never permitted
    result_device_only, _ = await lock.verify(
        "alice",
        required_factors=[BiometricFactor.DEVICE],
    )
    assert result_device_only == VerificationResult.FAILED

    # FINGERPRINT without hardware backend returns HARDWARE_UNAVAILABLE
    result_fp, details_fp = await lock.verify(
        "alice",
        pin="1234",
        required_factors=[BiometricFactor.FINGERPRINT, BiometricFactor.PIN],
    )
    assert result_fp == VerificationResult.HARDWARE_UNAVAILABLE
    assert details_fp["factors"]["fingerprint"]["result"] == VerificationResult.HARDWARE_UNAVAILABLE.value


async def test_biometric_device_verification_per_device_no_cross_accumulation(tmp_path: Path):
    """Device similarity must be computed per enrolled device separately (never summed across devices)."""
    lock = BiometricLock(config={"template_dir": str(tmp_path), "device_threshold": 0.75})
    template = await lock.enroll_user("alice", pin="1234")

    # Replace enrolled devices with two distinct devices that each match only 2/4 components
    current = await lock.device_fingerprinter.get_fingerprint()
    fp1 = DeviceFingerprint(
        cpu_id=current.cpu_id,
        motherboard_serial=current.motherboard_serial,
        disk_serial="other-disk-1",
        mac_addresses=["aa:bb:cc:dd:ee:01"],
    )
    fp2 = DeviceFingerprint(
        cpu_id="other-cpu-2",
        motherboard_serial="other-mb-2",
        disk_serial=current.disk_serial,
        mac_addresses=current.mac_addresses,
    )
    template.device_fingerprints = [fp1, fp2]

    res, conf = await lock._verify_device(template)
    assert res == VerificationResult.DEVICE_MISMATCH
    assert conf == pytest.approx(0.5)


async def test_biometric_rate_limit_success_vs_failure(tmp_path: Path):
    """5 legitimate logins must NEVER lock out user; 5 failed logins MUST lock out user."""
    lock = BiometricLock(config={"template_dir": str(tmp_path)})
    await lock.enroll_user("alice", pin="9999")

    # 6 consecutive successful verifications should all succeed
    for _ in range(6):
        res, _ = await lock.verify(
            "alice",
            pin="9999",
            required_factors=[BiometricFactor.PIN, BiometricFactor.DEVICE],
        )
        assert res == VerificationResult.SUCCESS

    # 5 consecutive failures trigger lockout
    for _ in range(5):
        res, _ = await lock.verify(
            "alice",
            pin="0000",
            required_factors=[BiometricFactor.PIN, BiometricFactor.DEVICE],
        )
        assert res == VerificationResult.FAILED

    res_locked, _ = await lock.verify(
        "alice",
        pin="9999",
        required_factors=[BiometricFactor.PIN, BiometricFactor.DEVICE],
    )
    assert res_locked == VerificationResult.RATE_LIMITED


async def test_biometric_path_traversal_rejected_and_encrypted_storage(tmp_path: Path):
    """Path traversal user_id must be rejected and encrypted templates must hide plaintext."""
    key = Fernet.generate_key()
    lock = BiometricLock(config={"template_dir": str(tmp_path), "encryption_key": key})

    with pytest.raises(ValueError):
        await lock.enroll_user("../../etc/passwd", pin="1234")

    with pytest.raises(ValueError):
        lock.delete_user("../outside")

    res, details = await lock.verify("../../etc/passwd", pin="1234", required_factors=[BiometricFactor.PIN])
    assert res == VerificationResult.FAILED
    assert "Invalid user_id" in details["error"]

    # Encrypted storage check
    await lock.enroll_user("bob", pin="4321")
    stored_file = tmp_path / "bob.json"
    assert stored_file.exists()
    raw_content = stored_file.read_text(encoding="utf-8")
    parsed = json.loads(raw_content)
    assert parsed["encrypted"] is True
    assert "pin_hash" not in raw_content

    # Reload with same key succeeds
    lock2 = BiometricLock(config={"template_dir": str(tmp_path), "encryption_key": key})
    res2, _ = await lock2.verify(
        "bob",
        pin="4321",
        required_factors=[BiometricFactor.PIN, BiometricFactor.DEVICE],
    )
    assert res2 == VerificationResult.SUCCESS


# =============================================================================
# PLUGIN MANIFEST, SANDBOX & LOADER TESTS
# =============================================================================


def test_plugin_loader_consolidates_canonical_classes():
    """plugin_loader must reuse canonical PluginManifest and PluginSandbox."""
    assert plugin_loader_mod.PluginManifest is plugin_manifest_mod.PluginManifest
    assert plugin_loader_mod.PluginSandbox is plugin_sandbox_mod.PluginSandbox


def test_manifest_slug_and_path_traversal_validation(tmp_path: Path):
    """PluginManifest rejects invalid slugs, path traversal, and malformed schemas."""
    bad_name = PluginManifest(name="../evil", version="1.0.0", description="x", author="a")
    assert bad_name.validate()

    bad_entry = PluginManifest(
        name="good_plugin",
        version="1.0.0",
        description="x",
        author="a",
        entry_point="../../escape.py",
        hooks_file="/etc/passwd",
    )
    errs = bad_entry.validate()
    assert any("entry_point" in e for e in errs)
    assert any("hooks_file" in e for e in errs)

    manifest_file = tmp_path / "manifest.json"
    manifest_file.write_text(
        json.dumps({
            "name": "valid_plugin",
            "version": "1.0.0",
            "description": "Valid",
            "author": "Author",
            "entry_point": "../evil.py",
        }),
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        PluginManifest.from_file(manifest_file)


def test_manifest_checksum_and_signature_verification(tmp_path: Path):
    """Verify SHA-256 checksum + HMAC-SHA256 and Ed25519 signature verification."""
    plugin_dir = tmp_path / "signed_plugin"
    plugin_dir.mkdir()
    (plugin_dir / "main.py").write_text("VALUE = 42\n", encoding="utf-8")

    manifest = PluginManifest(
        name="signed_plugin",
        version="1.0.0",
        description="Signed test plugin",
        author="Tester",
    )

    # HMAC-SHA256 signing
    secret = b"super-secret-signing-key"
    manifest.sign(plugin_dir, secret)
    assert manifest.verify_checksum(plugin_dir) is True
    assert manifest.verify_integrity(plugin_dir, secret) is True
    assert manifest.verify_integrity(plugin_dir, b"wrong-secret") is False

    # Ed25519 signing
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key()
    manifest.sign(plugin_dir, priv)
    assert manifest.verify_integrity(plugin_dir, pub) is True

    wrong_pub = Ed25519PrivateKey.generate().public_key()
    assert manifest.verify_integrity(plugin_dir, wrong_pub) is False

    # File tampering invalidates checksum and integrity
    (plugin_dir / "main.py").write_text("VALUE = 999\n", encoding="utf-8")
    assert manifest.verify_checksum(plugin_dir) is False
    assert manifest.verify_integrity(plugin_dir, pub) is False


def test_plugin_sandbox_fail_closed_imports(tmp_path: Path):
    """PluginSandbox must fail closed on unapproved stdlib/network/system imports."""
    manifest = PluginManifest(
        name="demo_plugin",
        version="1.0.0",
        description="Demo",
        author="Tester",
        permissions=[],
    )
    sandbox = PluginSandbox(manifest, tmp_path)

    # Safe builtins allowed
    assert sandbox.validate_import("json") is True
    assert sandbox.validate_import("math") is True
    assert sandbox.validate_import("urllib.parse") is True

    # Dangerous / unpermitted modules blocked (fail-closed)
    for blocked in ("sqlite3", "subprocess", "asyncio", "os", "os.path", "sys", "requests", "httpx", "aiohttp", "websockets", "urllib.request"):
        assert sandbox.validate_import(blocked) is False, f"Expected {blocked} to be blocked"

    # Dot-boundary check on plugin module name
    hook = SandboxImportHook(sandbox)
    assert sandbox.validate_import("demo_plugin.helpers") is True
    assert sandbox.validate_import("demo_plugin_evil") is False
    with pytest.raises(ImportError):
        hook.find_spec("demo_plugin_evil", None)

    # Restricted execution blocks dangerous imports at runtime
    with pytest.raises(ImportError):
        sandbox.execute("import sqlite3")
    with pytest.raises(ImportError):
        sandbox.execute("import asyncio")
    with pytest.raises(ImportError):
        sandbox.execute("import requests")

    # NETWORK_ACCESS grants network modules
    net_manifest = PluginManifest(
        name="net_plugin",
        version="1.0.0",
        description="Net",
        author="Tester",
        permissions=[PluginPermission.NETWORK_ACCESS],
    )
    net_sandbox = PluginSandbox(net_manifest, tmp_path)
    for net_mod in ("requests", "httpx", "aiohttp", "websockets"):
        assert net_sandbox.validate_import(net_mod) is True


def test_plugin_sandbox_isolated_globals_and_timeout(tmp_path: Path):
    """PluginSandbox isolates globals per module and enforces execution timeouts."""
    plugin_dir = tmp_path / "iso_plugin"
    plugin_dir.mkdir()
    (plugin_dir / "main.py").write_text("SHARED = 'from_main'\n", encoding="utf-8")
    (plugin_dir / "hooks.py").write_text("HOOK_VAR = 'from_hooks'\n", encoding="utf-8")

    manifest = PluginManifest(
        name="iso_plugin",
        version="1.0.0",
        description="Isolation test",
        author="Tester",
    )
    mod = load_plugin_module(manifest, plugin_dir)
    assert mod.__name__ == "iso_plugin"
    assert mod.__hooks__.__name__ == "iso_plugin.hooks"
    assert not hasattr(mod.__hooks__, "SHARED")
    assert mod.__builtins__ is not mod.__hooks__.__builtins__

    sandbox = PluginSandbox(manifest, plugin_dir)

    def slow_call():
        time.sleep(1.5)
        return "done"

    with pytest.raises(TimeoutError):
        sandbox.execute_with_limits(slow_call, timeout_seconds=0.1)


# =============================================================================
# RBAC & AUTH TESTS
# =============================================================================


def test_rbac_roles_and_permissions_schema():
    """Verify 4 canonical roles, 18+ permissions, and ROLE_PERMISSIONS mappings."""
    assert {r.value for r in Role} == {"admin", "user", "agent", "service"}
    assert len(Permission) >= 18
    expected_perms = {
        "SYSTEM_ADMIN",
        "SYSTEM_READ",
        "AGENT_SPAWN",
        "AGENT_CONTROL",
        "AGENT_READ",
        "MEMORY_READ",
        "MEMORY_WRITE",
        "MEMORY_DELETE",
        "TOOL_EXECUTE",
        "VOICE_CONTROL",
        "VISION_CONTROL",
        "FILE_READ",
        "FILE_WRITE",
        "SCHEDULE_MANAGE",
        "INFERENCE_MANAGE",
        "SECURITY_ADMIN",
        "PLUGIN_MANAGE",
        "TRACE_READ",
        "DEVICE_MANAGE",
    }
    assert expected_perms.issubset(set(Permission.__members__.keys()))
    for role_key in ("admin", "user", "agent", "service", "operator"):
        assert role_key in ROLE_PERMISSIONS
        assert len(ROLE_PERMISSIONS[role_key]) > 0
    assert ROLE_PERMISSIONS["admin"] == set(Permission)
    assert Permission.SYSTEM_ADMIN not in ROLE_PERMISSIONS["user"]
    assert Permission.SECURITY_ADMIN not in ROLE_PERMISSIONS["agent"]
    assert Permission.PLUGIN_MANAGE not in ROLE_PERMISSIONS["service"]


def test_rbac_auth_claims_and_has_permission():
    """Verify AuthManager populates permissions on AuthClaims and checks them cleanly."""
    auth = AuthManager(secret="rbac-test-secret", api_key="rbac-api-key")

    admin_claims = auth.verify_token(auth.issue_token("root", role=Role.ADMIN))
    user_claims = auth.verify_token(auth.issue_token("alice", role=Role.USER))
    agent_claims = auth.verify_token(auth.issue_token("executor", role=Role.AGENT))
    service_claims = auth.verify_token(auth.issue_token("scheduler", role=Role.SERVICE))
    operator_claims = auth.verify_token(auth.issue_token("ops", role="operator"))

    assert has_permission(admin_claims, Permission.SYSTEM_ADMIN) is True
    assert has_permission(admin_claims, Permission.SECURITY_ADMIN) is True
    assert has_permission(user_claims, Permission.MEMORY_READ) is True
    assert has_permission(user_claims, Permission.SYSTEM_ADMIN) is False
    assert has_permission(agent_claims, Permission.TOOL_EXECUTE) is True
    assert has_permission(agent_claims, Permission.MEMORY_DELETE) is False
    assert has_permission(service_claims, Permission.SCHEDULE_MANAGE) is True
    assert has_permission(service_claims, Permission.VOICE_CONTROL) is False
    assert has_permission(operator_claims, Permission.AGENT_CONTROL) is True
    assert has_permission(operator_claims, Permission.SYSTEM_ADMIN) is False
    assert has_permission(None, Permission.SYSTEM_READ) is False


async def test_rbac_require_permission_dependency():
    """Verify require_permission enforces RBAC on both Request and AuthClaims."""
    auth = AuthManager(secret="rbac-dep-secret", api_key="rbac-dep-key")
    user_token = auth.issue_token("alice", role=Role.USER)
    admin_token = auth.issue_token("root", role=Role.ADMIN)

    def _make_request(token: str | None = None) -> Request:
        headers = []
        if token:
            headers.append((b"authorization", f"Bearer {token}".encode("ascii")))
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/admin",
            "headers": headers,
        }
        return Request(scope)

    dep_admin = require_permission(Permission.SYSTEM_ADMIN)
    dep_read = require_permission(Permission.MEMORY_READ)

    with patch("security.auth.get_auth_manager", return_value=auth):
        # User token allowed for MEMORY_READ
        claims_ok = await dep_read(_make_request(user_token))
        assert claims_ok.subject == "alice"

        # User token forbidden for SYSTEM_ADMIN
        with pytest.raises(HTTPException) as exc_forbidden:
            await dep_admin(_make_request(user_token))
        assert exc_forbidden.value.status_code == 403

        # Admin token allowed for SYSTEM_ADMIN
        claims_admin = await dep_admin(_make_request(admin_token))
        assert claims_admin.role == "admin"

        # Direct AuthClaims check
        with pytest.raises(HTTPException) as exc_direct:
            await dep_admin(AuthClaims(subject="bob", role=Role.AGENT))
        assert exc_direct.value.status_code == 403


# =============================================================================
# INFERENCE OUTBOUND ANONYMIZATION TESTS
# =============================================================================


async def test_inference_manager_outbound_anonymization_masks_cloud_requests(tmp_path: Path):
    """External cloud inference requests must never transmit raw PII like alice@example.com."""
    reset_inference_manager()
    mgr = InferenceManager(storage_path=tmp_path / "providers.json")
    mgr.upsert_provider(
        {
            "id": "openai",
            "preset": "openai",
            "api_key": "sk-provider-auth-1234",
            "default_model": "gpt-4o-mini",
        }
    )
    mgr.set_active("openai")

    captured_posts: list[dict] = []
    captured_streams: list[dict] = []

    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"choices": [{"message": {"content": "Sanitized reply"}}]}

    async def _post(url, **kwargs):
        captured_posts.append(kwargs["json"])
        return mock_resp

    async def _aiter_lines():
        yield 'data: {"choices": [{"delta": {"content": "Streamed"}}]}'
        yield "data: [DONE]"

    stream_resp = MagicMock()
    stream_resp.raise_for_status = MagicMock()
    stream_resp.aiter_lines = _aiter_lines
    stream_cm = MagicMock()
    stream_cm.__aenter__ = AsyncMock(return_value=stream_resp)
    stream_cm.__aexit__ = AsyncMock(return_value=False)

    def _stream(method, url, **kwargs):
        captured_streams.append(kwargs["json"])
        return stream_cm

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(side_effect=_post)
    mock_client.stream = MagicMock(side_effect=_stream)

    messages = [
        {"role": "system", "content": "Assist user alice@example.com"},
        {"role": "user", "content": "My key is sk-SecretLeak987654 and email is alice@example.com"},
    ]

    with patch("core.inference_providers.httpx.AsyncClient", return_value=mock_client):
        result = await mgr.complete(messages)
        assert result == "Sanitized reply"

        chunks = [c async for c in mgr.stream(messages)]
        assert "".join(chunks) == "Streamed"

        # Explicit opt-out toggle works without breaking unit mocks
        await mgr.complete(messages, anonymize_outbound=False)

    assert len(captured_posts) == 2
    sent_masked = json.dumps(captured_posts[0])
    assert "alice@example.com" not in sent_masked
    assert "sk-SecretLeak987654" not in sent_masked
    assert "[EMAIL:tok_" in sent_masked
    assert "[API_KEY:tok_" in sent_masked

    sent_stream = json.dumps(captured_streams[0])
    assert "alice@example.com" not in sent_stream
    assert "sk-SecretLeak987654" not in sent_stream
    assert "[EMAIL:tok_" in sent_stream

    # Opt-out call transmitted original content
    assert "alice@example.com" in json.dumps(captured_posts[1])
    # Caller's original messages were not mutated
    assert "alice@example.com" in messages[1]["content"]
    reset_inference_manager()


async def test_inference_manager_local_vs_remote_ollama_anonymization(tmp_path: Path):
    """Pure localhost Ollama skips masking; remote Ollama masks outbound PII."""
    reset_inference_manager()
    mgr = InferenceManager(storage_path=tmp_path / "providers.json")

    local_ollama = mgr.get_provider("ollama")
    assert local_ollama is not None
    assert local_ollama.protocol == InferenceProtocol.OLLAMA

    messages = [{"role": "user", "content": "Reach me at alice@example.com"}]

    local_out = mgr._anonymize_outbound_messages(local_ollama, messages)
    assert local_out[0]["content"] == "Reach me at alice@example.com"

    remote_ollama = mgr.upsert_provider(
        {
            "id": "remote-ollama",
            "name": "Remote Ollama",
            "protocol": "ollama",
            "base_url": "https://ollama.remote.example.com",
            "default_model": "llama3.2:latest",
        }
    )
    remote_out = mgr._anonymize_outbound_messages(remote_ollama, messages)
    assert "alice@example.com" not in remote_out[0]["content"]
    assert "[EMAIL:tok_" in remote_out[0]["content"]
    reset_inference_manager()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
