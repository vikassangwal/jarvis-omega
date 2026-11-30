# JARVIS-OMEGA 🤖

> **Autonomous AI Agent System** — Local-first, privacy-first, voice-native AI assistant that rivals Cursor/Devin/OpenHands but runs entirely on your machine.

[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-green.svg)](https://fastapi.tiangolo.com)
[![Ollama](https://img.shields.io/badge/Ollama-Local%20LLM-orange.svg)](https://ollama.ai)
[![Docker](https://img.shields.io/badge/Docker-Sandbox-blue.svg)](https://docker.com)

---

## 🎯 Mission

Transform JARVIS-OMEGA from architecture → **production-ready autonomous AI agent** that can:
- **Think** via multi-model LLM orchestration (Ollama/OpenAI/Anthropic)
- **Run code safely** in Docker sandboxes
- **Integrate with GitHub** (issues, PRs, files, git operations)
- **Self-correct** via run→test→fix→retry loops
- **Coordinate multiple agents** for complex tasks
- **Extend via plugins** with hot-reload

---

## 🏗️ Architecture

```
JARVIS-OMEGA
├── 🧠 LLM Layer (Multi-provider)
│   ├── Ollama (local, free) ← DEFAULT
│   ├── OpenAI (cloud)
│   └── Anthropic (cloud)
├── 🤖 Agent System (7 specialized agents)
│   ├── Orchestrator (coordinator)
│   ├── Executor (code/system)
│   ├── Researcher (web research)
│   ├── Creative (content/code gen)
│   ├── Guardian (security)
│   ├── Planner (task planning)
│   └── Toolsmith (tool creation)
├── 🔧 Tool Registry (15+ builtin tools)
│   ├── File ops, Python/Shell exec, HTTP, JSON
│   └── GitHub (issues, PRs, files, git)
├── 🐳 Sandbox (Docker/E2B/Firecracker)
│   └── Isolated code execution
├── 🧠 Memory (7-tier)
│   ├── Short-term, Working, Episodic, Semantic, Graph, Procedural, Reflective
└── 🌐 Interfaces
    ├── REST API + WebSocket
    ├── CLI
    └── VS Code Extension (planned)
```

---

## 🚀 Quick Start

### Prerequisites

1. **Python 3.11+**
2. **Docker** (for sandbox)
3. **Ollama** (for local LLMs)

```bash
# Install Ollama
curl -fsSL https://ollama.ai/install.sh | sh

# Start Ollama
ollama serve

# Pull models
ollama pull llama3.3:latest
ollama pull qwen2.5-coder:latest
ollama pull deepseek-r1:latest
ollama pull nomic-embed-text:latest
```

### Installation

```bash
# Clone
git clone https://github.com/yourusername/jarvis-omega
cd jarvis-omega

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Copy environment config
cp .env.example .env
# Edit .env with your settings
```

### Run

**CLI Mode (interactive):**
```bash
python -m backend.main --cli
```

**API Server:**
```bash
python -m backend.main
# Server runs at http://localhost:8080
# WebSocket at ws://localhost:8081
```

**Docker Compose (full stack):**
```bash
docker-compose up -d
```

---

## 💻 Usage

### CLI Commands

```
🎯 Task> help

Commands:
  help     - Show this help
  exit     - Exit CLI
  status   - Show system status
  agents   - List available agents
  tools    - List available tools
```

### Example Tasks

```bash
# Simple question
🎯 Task> What is 2 + 2?

# Code execution
🎯 Task> Write a Python function to calculate fibonacci and test with n=10

# File operations
🎯 Task> Create a file hello.txt with "Hello World"

# Research
🎯 Task> Research Python 3.12 new features

# Creative
🎯 Task> Write a REST API in FastAPI for a TODO app

# Security
🎯 Task> Scan this code for vulnerabilities: [paste code]

# Planning
🎯 Task> Plan a React dashboard project with 5 milestones

# GitHub integration
🎯 Task> Create a GitHub issue in myrepo/myrepo about adding dark mode
🎯 Task> Create a PR with the fix for issue #123
```

### API Endpoints

```bash
# Health check
GET /health

# System status
GET /status

# Execute task
POST /task
{
  "task": "Write a Python hello world",
  "user_id": "user1",
  "session_id": "sess1",
  "context": {}
}

# WebSocket (real-time)
WS /ws/{session_id}
```

---

## 🤖 Agents

| Agent | Model | Purpose |
|-------|-------|---------|
| **Orchestrator** | llama3.3 | Routes tasks to specialists |
| **Executor** | qwen2.5-coder | Code execution, system ops |
| **Researcher** | llama3.3 | Web research, fact-checking |
| **Creative** | llama3.3 | Content/code generation |
| **Guardian** | llama3.3 | Security analysis |
| **Planner** | llama3.3 | Task decomposition |
| **Toolsmith** | qwen2.5-coder | Tool creation |

---

## 🔧 Tools (15+ Builtin)

| Category | Tools |
|----------|-------|
| **Files** | `read_file`, `write_file`, `list_files` |
| **Execution** | `python_exec`, `shell_exec` |
| **Web** | `web_search`, `http_request` |
| **Data** | `json_parse`, `json_stringify` |
| **GitHub** | `github_get_issue`, `github_create_issue`, `github_get_pr`, `github_create_pr`, `github_get_file`, `github_create_file`, `github_get_diff`, `github_list_branches`, `github_create_branch`, `github_get_repo`, `github_list_repos`, `github_commit_and_push`, `github_get_diff_local` |

---

## 🐳 Sandbox

Secure code execution via Docker:

```python
from backend.sandbox import get_sandbox

sandbox = get_sandbox()

# Python
result = await sandbox.execute("python", "print(2**10)")

# Shell
result = await sandbox.execute("shell", "ls -la")

# Result
print(result.output)
print(result.exit_code)
print(result.duration_ms)
```

**Security features:**
- Memory/CPU limits
- No network (configurable)
- Read-only filesystem (with tmpfs for workdir)
- Automatic timeout enforcement
- Container cleanup

---

## 🔌 GitHub Integration

```python
from backend.tools.github import get_github_client

client = get_github_client()

# Issues
issue = client.get_issue("owner/repo", 123)
issues = client.list_issues("owner/repo", state="open")
new_issue = client.create_issue("owner/repo", "Bug", "Description")

# Pull Requests
pr = client.get_pull_request("owner/repo", 456)
new_pr = client.create_pull_request("owner/repo", "Fix", "Body", "feature", "main")

# Files
file = client.get_file("owner/repo", "path/to/file.py")
client.create_file("owner/repo", "new.py", "content", "Add new file")

# Git operations (via sandbox)
await client.git_commit("/path/to/repo", "Fix bug")
await client.git_push("/path/to/repo")
```

---

## ⚙️ Configuration

Key settings in `.env`:

```env
# LLM
LLM_DEFAULT_PROVIDER=ollama          # ollama, openai, anthropic
LLM_DEFAULT_MODEL=llama3.3:latest
OLLAMA_HOST=http://localhost:11434

# API Keys (optional)
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
GITHUB_TOKEN=ghp_...

# Sandbox
SANDBOX_TYPE=docker                  # docker, local (dev only)
SANDBOX_DOCKER_IMAGE=python:3.11-slim
SANDBOX_TIMEOUT=30
```

---

## 🧪 Testing

```bash
# Test LLM client
python test_llm_client.py

# Test sandbox
python test_sandbox.py

# Test full system
python test_orchestrator.py
```

---

## 📦 Project Structure

```
jarvis-omega/
├── backend/
│   ├── llm/                 # LLM clients (Ollama, OpenAI, Anthropic)
│   ├── agents/              # 7 specialized agents
│   ├── tools/               # Tool registry + builtin + GitHub
│   ├── sandbox/             # Docker/E2B/Firecracker sandboxes
│   ├── memory/              # 7-tier memory system (planned)
│   ├── config.py            # Configuration
│   └── main.py              # FastAPI entry point
├── frontend/                # React + Three.js HUD (planned)
├── tests/                   # Test files
├── requirements.txt
├── .env.example
├── docker-compose.yml
└── README.md
```

---

## 🗺️ Roadmap

### Phase 1: Foundation (Weeks 1-3) ✅
- [x] LLM Client (Ollama/OpenAI/Anthropic)
- [x] Docker Sandbox
- [x] GitHub Integration
- [x] 7 Specialized Agents
- [x] Tool Registry

### Phase 2: Intelligence (Weeks 4-7) 🔄
- [ ] Code Memory & Embeddings (CodeBERT + ChromaDB)
- [ ] AST Analysis + Dependency Graphs
- [ ] Browser Automation (Playwright)
- [ ] Self-Correction Loop

### Phase 3: Production (Weeks 8-10) 📋
- [ ] Hot Reload + Plugin System
- [ ] Multi-Agent Supervision (LangGraph-style)
- [ ] VS Code Extension
- [ ] Checkpoint/Resume

### Phase 4: Advanced (Weeks 11-13) 📋
- [ ] Visual Reasoning + Mobile
- [ ] Git Watcher + Auto Test Gen
- [ ] CI Integration
- [ ] Benchmark + Polish

---

## 🤝 Contributing

1. Fork the repository
2. Create feature branch
3. Add tests for new features
4. Ensure all tests pass
5. Submit PR

---

## 📄 License

MIT License — See LICENSE file

---

## 🙏 Acknowledgments

Built by integrating the best from:
- **Ollama** — Local LLM inference
- **FastAPI** — Modern Python web framework
- **Docker** — Secure sandboxing
- **PyGithub** — GitHub API wrapper
- **Playwright** — Browser automation (planned)

---

**JARVIS-OMEGA** — Your Autonomous AI Companion 🤖⚡

*"Sometimes you gotta run before you can walk." — Tony Stark*