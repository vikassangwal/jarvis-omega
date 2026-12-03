# JARVIS OMEGA ∞ — Technical Architecture

This document describes the runtime architecture, subsystems, data flows, and deployment profiles of **JARVIS OMEGA ∞**.

---

## 1. High-Level System Overview

```text
+-------------------------------------------------------------------------+
|                           Client Interfaces                             |
|  Web / 3D HUD (React + R3F)  |  Desktop (Tauri)  |  Android  |  CLI     |
+------------------------------+-------------------+-----------+----------+
                               | HTTP/REST + WebSocket (/ws)
                               v
+-------------------------------------------------------------------------+
|                    FastAPI Gateway (backend/main.py)                    |
|  CORSMiddleware -> TrustedHost -> AuditLog -> SecurityHeaders ->        |
|  Metrics -> RateLimiter -> AuthMiddleware -> GZip -> Anonymizer         |
+-------------------------------------------------------------------------+
       |                        |                         |
       v                        v                         v
+--------------+     +--------------------+     +-------------------------+
| Orchestrator |     | Universal Inference|     |   Senses & Automation   |
| & 6 Agents   |---->| Router (5 proto)   |     | Voice (STT/TTS)         |
| Executor     |     | Ollama / OpenAI /  |     | Vision (Pillow/YOLO)    |
| Researcher   |     | Anthropic / Gemini |     | Scheduler & Skills      |
| Creative     |     | / Custom HTTP      |     | Browser & Sandbox       |
| Guardian     |     +--------------------+     +-------------------------+
| Planner      |                |
| Toolsmith    |                v
+--------------+     +--------------------+
       |             | Circuit Breakers   |
       v             +--------------------+
+-------------------------------------------------------------------------+
|                        Memory & Persistence Layer                       |
|  SQLite / Postgres (Alembic) | 7-Tier Memory (RAM, Mem0, Chroma, Neo4j) |
|  Redis Cache                 | Encrypted Multi-User Vault               |
+-------------------------------------------------------------------------+
```

---

## 2. Backend Core Subsystems (`backend/`)

### 2.1 Configuration & Hardware Detection (`backend/config.py`)
`ConfigManager` (singleton) builds `JarvisConfig` from environment variables and `.env`:
- **Hardware detection**: uses `psutil` and optional `GPUtil` (`HardwareInfo`) to inspect CPU cores, memory, disk, and GPU availability, falling back safely if optional packages are absent.
- **Subsystem toggles**: `STT_ENABLED=false` and `VISION_ENABLED=false` by default to keep baseline RAM usage low.
- **Security flags (`SecurityFlags`)**: `zero_knowledge_mode=True`, `sandbox_execution=True`, `malware_shield=True`, `biometric_auth=True`, `encrypted_vault=True`, `air_gap_switch=True`, `panic_shredder=True`, `telemetry_enabled=False`, `cloud_api_allowed=False`, `auto_anonymize=True`.

### 2.2 API & WebSocket Gateway (`backend/main.py`, `backend/api/voice_routes.py`)
- **HTTP REST (`/api/v1/*`, `/api/voice/*`)**:
  - Health probes: `/health/live` (unauthenticated liveness), `/health/ready` (readiness), `/health` (authenticated component diagnostics for DB, Redis, Neo4j, ChromaDB, Ollama).
  - Metrics: `/metrics` (Prometheus exposition via `prometheus_client`).
  - Core endpoints: `/api/v1/auth/token`, `/api/v1/status`, `/api/v1/chat`, `/api/v1/agents`, `/api/v1/tasks`, `/api/v1/schedules`, `/api/v1/skills`, `/api/v1/traces`, `/api/v1/efficiency`, `/api/v1/memory/search`, `/api/v1/memory/ingest`, `/api/v1/tools`, `/api/v1/inference/*`, `/api/v1/notifications`, `/api/v1/system`, `/api/v1/vision/analyze`, `/api/v1/circuit-breakers`.
- **WebSocket (`/ws`)**:
  - Managed by `ConnectionManager` & `WebSocketManager` with room subscriptions (`hud`, `vision`, custom rooms) and per-message-type RBAC (`_WS_ROLE_REQUIREMENTS`).

### 2.3 Universal Inference Router (`backend/core/inference_providers.py`)
Supports runtime provider switching without restart across 5 transport protocols:
1. `ollama` — Local or remote Ollama (`/api/chat`, `/api/tags`)
2. `openai_compatible` — OpenAI, OpenRouter, Groq, DeepSeek, Mistral, xAI, Together, LM Studio
3. `anthropic` — Anthropic Messages API
4. `gemini` — Google Gemini REST API
5. `custom_http` — Arbitrary JSON endpoint with dot-notation response extraction

All external dependencies are wrapped with `CircuitBreaker` (`backend/core/circuit_breaker.py`) for Ollama, Database, Redis, Neo4j, and ChromaDB.

### 2.4 Multi-Agent Swarm (`backend/agents/`)
`Orchestrator` coordinates six specialist agents initialized during lifespan startup:
- `ExecutorAgent` — code/tool/command execution
- `ResearcherAgent` — web & codebase research
- `CreativeAgent` — content, code & design generation
- `GuardianAgent` — baseline anomaly & security monitoring
- `PlannerAgent` — task decomposition and planning
- `ToolsmithAgent` — dynamic tool generation

Supporting modules include `self_correction.py` (run/test/analyze/fix loop), `supervisor.py`, `team.py`, and `git_watcher.py`.

### 2.5 Skills, Execution Traces & Scheduler (`backend/core/`)
- `SkillRegistry` (`core/skills_and_traces.py`): loads built-in skills (`morning-digest`, `code-assistant`, `research-brief`, `system-doctor`), Markdown `SKILL.md` files, and `custom_skills.json`.
- `EfficiencyTracker` (`core/skills_and_traces.py`): records latency (`ms`), estimated tokens/sec, provider, model, and success/error traces.
- `Scheduler` (`core/scheduler.py`): interval/preset background routines (`morning_digest`, `monitor_operative`, `trace_digest`).

### 2.6 7-Tier Memory System (`backend/memory/memory_manager.py`)
Memory is partitioned into seven tiers with configurable TTL and consolidation policies:
1. `SHORT_TERM` — immediate conversation/context window (RAM)
2. `WORKING` — active task memory
3. `EPISODIC` — personal interaction history (Mem0 / local fallback)
4. `SEMANTIC` — vector embeddings & semantic search (ChromaDB)
5. `GRAPH` — entity/relationship knowledge graph (Neo4j)
6. `PROCEDURAL` — reusable skills & workflows
7. `REFLECTIVE` — self-improvement logs

### 2.7 Relational Database & Migrations (`backend/alembic/`)
- Default URL: `sqlite+aiosqlite:///./data/jarvis.db` (configurable via `DATABASE_URL` for PostgreSQL `postgresql+asyncpg://...`).
- Managed by **Alembic** (`backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/versions/0001_initial_schema.py`), defining tables: `users`, `sessions`, `tasks`, `schedules`, `execution_traces`, `memory_entries`, `notifications`, `audit_logs`, `inference_providers`.

---

## 3. Deployment Profiles

| Profile | Requirements File | Target Hardware | Included Components |
|---|---|---|---|
| **Lightweight (8 GB RAM CPU-Only)** | `backend/requirements-lightweight.txt` | 8 GB RAM laptops/VMs, no GPU | FastAPI, SQLite/Alembic, httpx, psutil, Pillow, Edge-TTS, Vosk, security stack; excludes CUDA `torch`, `torchvision`, `ultralytics`, `deepface`, `facenet-pytorch` |
| **Full (GPU / Heavy ML)** | `backend/requirements.txt` | 16–32+ GB RAM, optional NVIDIA GPU | All lightweight deps plus `torch`, `torchvision`, `ultralytics`, `deepface`, `facenet-pytorch`, `faster-whisper`, `chromadb`, `mem0ai`, `neo4j`, `redis`, `asyncpg` |
| **Locked Reproducible** | `backend/requirements.lock` | CI/CD & Production containers | Exact transitive pinset generated via `uv pip compile` |

---

## 4. Related Documents
- [Security Architecture](SECURITY.md)
- [API Reference](API_REFERENCE.md)
- [Architecture Decision Records](ADR/001-llm-abstraction.md)
