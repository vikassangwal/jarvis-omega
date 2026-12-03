# JARVIS OMEGA ∞ — Security Architecture & Hardening Guide

This document summarizes the authentication, authorization, privacy, sandboxing, and container hardening controls implemented in **JARVIS OMEGA ∞**.

---

## 1. Authentication & Role-Based Access Control (RBAC)

### 1.1 Default-Deny HTTP Middleware (`backend/main.py`, `backend/security/auth.py`)
- Authentication is enforced by `auth_middleware` and `verify_http_auth` whenever `REQUIRE_AUTH=true` (default) and **always** when `ENVIRONMENT=production` (`_is_auth_required()`).
- Only three HTTP endpoints are unauthenticated (`PUBLIC_HTTP_PATHS`):
  - `GET /health/live` (Kubernetes/Docker liveness probe)
  - `POST /api/v1/auth/token`
  - `POST /api/v1/auth/login`
- Clients authenticate via `Authorization: Bearer <JWT>` (HS256 signed by `AuthManager`) or `X-API-Key: <JARVIS_API_KEY>`.
- In `development`/`testing` modes without configured secrets, `ConfigManager` generates ephemeral runtime secrets and logs a warning. In `production`, `AuthManager` raises `RuntimeError` if `JWT_SECRET` is missing.

### 1.2 RBAC Role Hierarchy
Roles are enforced via `require_role(...)` on HTTP routes and `_WS_ROLE_REQUIREMENTS` on WebSocket messages:
- `viewer` (level 0): read-only status, traces, skills, schedules, `ping`, `get_state`, `subscribe`
- `user` / `voice` (level 1): chat, voice, vision analysis, task CRUD, memory search/ingest
- `operator` (level 2): agent execution, tool execution, schedule mutation, system telemetry
- `admin` (level 3): inference provider management, skill reload, schedule deletion, API key issuance

### 1.3 WebSocket Authentication (`/ws`)
- Query-string tokens (`?token=...`) are **rejected in production** (WebSocket close code `1008`) to prevent credential leakage in access logs and browser history.
- Supported production authentication channels:
  1. `Authorization: Bearer <token>` or `X-API-Key` header during handshake
  2. `Sec-WebSocket-Protocol` (`bearer.<token>` or `token.<token>`)
  3. First-frame handshake `{"type": "auth", "token": "<token>"}` within a 5-second timeout

---

## 2. Privacy & Zero-Knowledge Anonymization

- **Cloud PII Stripping (`_anonymize_for_cloud`)**: Before sending prompts from `/api/v1/chat`, `/api/v1/tasks/{id}/run`, or `/ws` `chat` to any non-Ollama provider, `DataAnonymizer` (`backend/security/anonymizer.py`) masks sensitive entities (emails, phones, SSNs, credit cards, passports, API keys, JWTs, passwords, private keys, AWS/GitHub/GitLab/Slack/Discord tokens, database URLs, connection strings).
- **Outbound JSON Response Redaction (`anonymization_middleware`)**: When `AUTO_ANONYMIZE=true`, JSON responses up to 2 MB are recursively redacted for PII/secrets (skipping auth token endpoints and binary media fields `audio_base64`, `image_base64`, `frame_data`, `access_token`).
- **Telemetry Off by Default**: `TELEMETRY_ENABLED=false` and `CLOUD_API_ALLOWED=false` by default in `SecurityFlags`.

---

## 3. HTTP Hardening, Rate Limiting & Audit Trail

- **Security Headers (`security_headers_middleware`)**:
  - `X-Content-Type-Options: nosniff`
  - `X-Frame-Options: DENY`
  - `X-XSS-Protection: 1; mode=block`
  - `Referrer-Policy: strict-origin-when-cross-origin`
  - `Permissions-Policy: camera=(self), microphone=(self), geolocation=()`
  - `X-Permitted-Cross-Domain-Policies: none`
  - Production CSP (`DEBUG=false`): `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; font-src 'self' data:; connect-src 'self' ws: wss:; frame-ancestors 'none';`
- **Docs Disabled in Production**: `/docs`, `/redoc`, and `/openapi.json` are disabled when `DEBUG=false`.
- **Trusted Hosts (`TrustedHostMiddleware`)**: Restricts `Host` headers to `["jarvis.local", "localhost", "127.0.0.1"]` when `DEBUG=false`.
- **Sliding-Window Rate Limiter (`SlidingWindowRateLimiter`)**: Enforces `RATE_LIMIT` requests per `RATE_LIMIT_WINDOW` seconds (default `100` / `60s`) per `(client_ip, path)` with `429 Too Many Requests` and `Retry-After` headers.
- **Audit Logging (`audit_log_middleware`)**: Logs HTTP method, path, status, duration, client IP, and `X-Request-ID`.

---

## 4. Execution Isolation & Vault Encryption

- **Code & Malware Sandboxes (`backend/sandbox/`, `backend/security/malware_sandbox.py`)**:
  - Primary Docker sandbox enforces `network_enabled=False`, read-only root filesystem, bounded `tmpfs`, dropped capabilities, non-root user, CPU/memory/timeout limits (`512m`, `1.0` CPU, `300s`).
  - Supports E2B and Firecracker microVM backends; subprocess fallback is minimal-isolation and intended only for trusted local development.
- **Plugin Sandbox (`backend/plugins/sandbox.py`)**: Restricts unsafe module imports in untrusted plugins.
- **Multi-User Vault (`backend/security/multi_user_vault.py`)**: Partitioned user storage using `cryptography` (`AESGCM`, `PBKDF2HMAC`, `Fernet`, RSA key wrapping) with audit entries.
- **Fortress Shield (`backend/security/fortress_shield.py`)**: Process baseline monitoring and outbound telemetry domain rule classification (`enforce_os_blocking=False` by default unless explicitly enabled).

---

## 5. Production Container Hardening (`backend/Dockerfile.prod`)

- **Multi-stage build**: Compilers (`build-essential`, `cmake`, `gcc`, `g++`) exist only in the `builder` stage and are excluded from the `runtime` image.
- **Non-root execution**: Runs as UID/GID `10001` (`jarvis:jarvis`) with `/usr/sbin/nologin` shell; `/opt/venv` is owned by `root:root`.
- **Test artifacts stripped**: `tests/`, `.venv/`, `.pytest_cache/` are removed from `/app` in the runtime stage.
- **Init & Healthcheck**: Uses `tini` as PID 1 for clean signal forwarding/reaping and probes `http://127.0.0.1:8080/health/live`.

---

## 6. Production Deployment Checklist

1. Set `ENVIRONMENT=production` and `DEBUG=false`.
2. Set strong random values for `JWT_SECRET` (minimum 32 bytes) and `JARVIS_API_KEY`.
3. Never use `?token=` in WebSocket URLs in production; pass tokens via `Sec-WebSocket-Protocol` or the initial `auth` WebSocket frame.
4. Restrict `CORS_ORIGINS` to your exact frontend origins.
5. Keep `CLOUD_API_ALLOWED=false` unless outbound cloud LLM calls are intended, and keep `AUTO_ANONYMIZE=true`.
6. Terminate TLS at the reverse proxy (`nginx`) before exposing ports externally.
