# ADR 002: Sandbox Isolation for Code Execution

## Status
Accepted

## Context
Agents need to execute untrusted code (user-provided, generated) safely. Options: Docker, Firecracker, gVisor, e2b, or native with restrictions.

## Decision
Use Docker as primary sandbox with strict security policies: read-only rootfs, no network, dropped capabilities, resource limits (CPU, memory, PIDs). Support for persistent sessions via long-running containers.

## Consequences
- **Positive**: Strong isolation, mature ecosystem, resource control, language agnostic
- **Negative**: Docker daemon required, startup latency (~500ms), not suitable for untrusted multi-tenant without additional hardening

## Security Policies
- Network: `none` (configurable to `bridge` with allowlist)
- Filesystem: Read-only rootfs, tmpfs for `/tmp`
- Capabilities: Drop `ALL`, add only required
- User: Non-root (`sandbox` user)
- Resources: CPU quota, memory limit, PIDs limit

## Implementation
- `backend/sandbox/base.py` - Abstract interface
- `backend/sandbox/docker_sandbox.py` - Docker implementation
- `backend/sandbox/security.py` - Security policy definitions
- `backend/sandbox/factory.py` - Provider factory