# Changelog

All notable changes to JARVIS-OMEGA will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0-infinity] - 2026-12-03

### Added
- **JARVIS OMEGA ∞ Upgrade**:
  - **P0 Security & Privacy**: Enabled authentication by default (`REQUIRE_AUTH=true`), centralized HTTP & WebSocket auth + RBAC (`user`/`operator`/`admin`), sliding-window rate limiting, live outbound PII anonymization middleware, protected `/api/voice/*` HTTP & WS routes, non-leaking opaque anonymizer tokens (`[EMAIL:tok_<hash>]`), fail-closed plugin sandbox + SHA-256/HMAC/Ed25519 manifest integrity checks, honest biometric liveness gating, hardened `src-tauri/tauri.conf.json` CSP, same-origin `Permissions-Policy`, and internal-only database/service ports in `docker-compose.prod.yml` + `docker-compose.lightweight.yml`.
  - **P1 Reliability & Cleanup**: Consolidated duplicate orchestrator (`backend/core/orchestrator.py` → `backend/agents/orchestrator.py`), fixed `TaskQueue` handler registry/`enqueue_sync`/`get_running_tasks`, added deep-copy snapshots in `StateManager`, aligned `backend/tools` & `backend/agents` exports/tests, replaced fake `sandbox/factory.py` crashes with `LocalRestrictedSandbox` + capability reporting, hardened `MonetizerAgent` with HITL checks, and implemented real entity co-occurrence graph edges in `_build_graph_relations`.
  - **P2 Reproducible Builds & Docs**: Added multi-stage non-root `backend/Dockerfile.prod`, pinned `backend/requirements.txt`, CPU-only `backend/requirements-lightweight.txt`, `backend/requirements.lock`, Alembic migration setup (`backend/alembic.ini` + `0001_initial_schema.py`), strict `frontend/package.json` lint/test scripts, root `README.md`, `docs/ARCHITECTURE.md`, and `docs/SECURITY.md`.
  - **P3 8 GB RAM, 16-Agent Roster, Memory & HUD**: Added `AdaptiveResourceScheduler` (`backend/core/resource_scheduler.py`), typed 16-specialist roster (`backend/agents/specialists.py`) with non-bypassable 5-category HITL confirmation + audit log, mandatory `user_id` memory scoping/dedup/retention/JSON+Markdown export & wipe, CPU-friendly STT + barge-in + mic selector, and frontend `MemoryPanel`, `AgentTracePanel`, `DeviceControlPanel`, `MediaConsentModal`, plus live RAM pressure & active-recording indicators.

## [Unreleased]

### Added
- Complete 4-phase implementation (75+ files)
- LLM abstraction: Ollama, OpenAI, Anthropic clients with factory
- Docker sandbox with security policies and resource limits
- GitHub integration: 30+ tools for issues, PRs, repos, workflows
- Browser automation with Playwright and visual grounding
- Code intelligence: CodeBERT embeddings, ChromaDB, semantic search
- AST analyzer for Python/JS/TS with pattern detection
- Dependency graphs: import, call, inheritance with impact analysis
- Self-correction loop: Run→Test→Fail→Analyze→Fix→Retry (max 3)
- Plugin system: dynamic load/unload/hot-reload, manifest.json, sandboxed
- Multi-agent supervision: LangGraph-style supervisor + 5-role teams
- VS Code extension: 6 sidebar views, diff viewer, checkpoints, voice
- Visual grounding: screenshot → LLM vision → coordinate click
- Mobile automation: Appium/ADB for Android/iOS
- OCR engine: Tesseract + PaddleOCR + cloud providers
- Gesture controller: tap, swipe, pinch, rotate, scroll, drag
- Git watcher: commit monitoring, pattern learning, breaking change detection
- Test generator: auto pytest/unittest with edge cases
- CI integration: GitHub Actions/GitLab CI workflow generators
- Benchmark suite: 9 categories vs OpenHands/Cursor/Devin
- Documentation: API reference, 5 ADRs, migration guide, video demos
- Plugin examples: Slack, GitHub, Notion, Jira, Docker

### Changed
- Merged previous Tauri/Android/CI/frontend codebase

### Fixed
- N/A (initial release)

## [1.0.0] - 2026-01-15

### Added
- Initial release of JARVIS-OMEGA autonomous AI agent
- All core features from 4-phase implementation
- Production-ready with full test coverage
- VS Code Marketplace ready extension
- Docker image on GHCR

---

## Release Process

### Automated Release (Recommended)
```bash
# Via GitHub Actions UI: Actions → Release → Run workflow
# Select version type: patch / minor / major
# Optional: pre-release identifier (alpha, beta, rc)
```

### Manual Release
```bash
# 1. Bump version
git tag v1.0.1
git push origin v1.0.1

# 2. GitHub Actions will:
#    - Run full test suite
#    - Build VS Code extension (.vsix)
#    - Build Docker image
#    - Run benchmarks
#    - Create GitHub Release with artifacts
```

### Versioning Scheme
- **MAJOR**: Breaking changes (API, config, architecture)
- **MINOR**: New features, backwards compatible
- **PATCH**: Bug fixes, security patches
- **PRE-RELEASE**: `-alpha.N`, `-beta.N`, `-rc.N`

---

## Links
- [GitHub Releases](https://github.com/vikassangwal/jarvis-omega/releases)
- [VS Code Marketplace](https://marketplace.visualstudio.com/items?itemName=jarvis-omega.jarvis-omega)
- [Docker Images](https://github.com/vikassangwal/jarvis-omega/pkgs/container/jarvis-omega)