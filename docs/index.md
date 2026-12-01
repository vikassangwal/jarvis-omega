# JARVIS-OMEGA

**Local-first, autonomous, self-correcting AI agent — fully local, privacy-first, voice-native**

[![CI](https://github.com/vikassangwal/jarvis-omega/workflows/CI/badge.svg)](https://github.com/vikassangwal/jarvis-omega/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/vikassangwal/jarvis-omega)](https://github.com/vikassangwal/jarvis-omega/releases)
[![Docker](https://img.shields.io/badge/docker-ghcr.io-blue)](https://github.com/vikassangwal/jarvis-omega/pkgs/container/jarvis-omega)
[![VS Code](https://img.shields.io/badge/VS_Code-Marketplace-purple)](https://marketplace.visualstudio.com/items?itemName=jarvis-omega.jarvis-omega)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

---

## 🎯 What is JARVIS-OMEGA?

JARVIS-OMEGA is a **production-ready autonomous AI agent** that runs entirely on your machine. No cloud dependencies, no data leaves your computer, and you control everything via voice or text.

Think **Cursor/Devin/OpenHands** — but:
- ✅ **100% Local** (Ollama for LLMs, Docker for sandbox)
- ✅ **Privacy-First** (zero telemetry by default)
- ✅ **Voice-Native** (wake word + STT/TTS built-in)
- ✅ **Self-Correcting** (run→test→fail→fix→retry automatically)
- ✅ **Extensible** (plugin system with marketplace)

---

## ✨ Key Features

| Category | Features |
|----------|----------|
| **🧠 Intelligence** | Multi-LLM (Ollama/OpenAI/Anthropic), code generation, semantic search, refactoring |
| **🔒 Safe Execution** | Docker sandbox, resource limits, network isolation, no host access |
| **🐙 GitHub Native** | 30+ tools: issues, PRs, repos, workflows, webhooks — "Issue #123 fix karo" |
| **🌐 Browser Automation** | Playwright: click, type, scrape, screenshot, visual grounding ("click blue button") |
| **🔍 Code Intelligence** | CodeBERT embeddings, ChromaDB, AST analysis, dependency graphs, impact analysis |
| **🔄 Self-Correction** | Auto fix loop: run → test → fail → analyze → fix → retry (max 3 iterations) |
| **🔌 Plugin System** | Dynamic load/unload/hot-reload, manifest.json, sandboxed, marketplace |
| **👥 Multi-Agent Teams** | Supervisor + 5 roles (researcher, coder, reviewer, tester, documenter) |
| **🖥️ VS Code Extension** | 6 sidebar views, diff viewer, checkpoints, terminal, voice control |
| **👁️ Vision & Mobile** | Visual grounding, Appium/ADB (Android/iOS), OCR, gestures |
| **📊 Production Ready** | Checkpoints, CI/CD, benchmarks, cost tracking, human-in-loop |

---

## 🚀 Quick Start

### Prerequisites
- **Docker** (for sandbox)
- **Python 3.11+**
- **Ollama** (for local LLMs) or OpenAI/Anthropic API keys

### Installation

```bash
# Clone repo
git clone https://github.com/vikassangwal/jarvis-omega
cd jarvis-omega

# Install Python dependencies
pip install -r requirements.txt

# Start Ollama (if using local LLMs)
ollama serve
ollama pull llama3.1
ollama pull codellama

# Configure
cp config.example.yaml config.yaml
# Edit config.yaml with your settings

# Run
python -m backend.main
```

### VS Code Extension
```bash
# From marketplace (coming soon)
code --install-extension jarvis-omega.jarvis-omega

# Or from source
cd frontend/vscode-extension
npm install && npm run compile
code --install-extension .
```

---

## 💬 Example Commands

```bash
# Code generation
"FastAPI auth system banao — JWT, register, login, password reset, OAuth Google/GitHub"

# GitHub workflow
"Issue #42 fix karo — dark mode toggle with localStorage persistence"

# Code search
"Payment module ka Stripe webhook handler dhundho aur explain karo"

# Browser automation
"GitHub jao, login karo, mera repo kholo, README update karo"

# Multi-agent
"Complete user auth system banao — researcher + 3 coders + reviewer + tester + documenter"

# Refactoring
"Ye legacy callback code ko async/await mein convert karo"

# Voice (in VS Code)
"Hey Jarvis, create a REST API for task management with tests"
```

---

## 📚 Documentation

| Section | Description |
|---------|-------------|
| [Getting Started](getting-started/installation.md) | Installation, quick start, configuration |
| [Core Concepts](core-concepts/llm-abstraction.md) | LLM abstraction, sandbox, memory, tools |
| [Agents](agents/overview.md) | Agent types, multi-agent teams, supervisor |
| [Tools](tools/github.md) | GitHub, browser, code intelligence, AST |
| [Plugins](plugins/overview.md) | Plugin system, creating plugins, marketplace |
| [Vision & Mobile](vision/grounding.md) | Visual grounding, mobile, OCR, gestures |
| [VS Code](vscode/installation.md) | Extension features, sidebar, checkpoints, voice |
| [Advanced](advanced/git-watcher.md) | Git watcher, CI/CD, benchmarks, model routing |
| [Reference](reference/api.md) | API reference, config, CLI, env vars |
| [ADRs](adr/index.md) | Architecture decision records |

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      JARVIS OMEGA                           │
├─────────────────────────────────────────────────────────────┤
│  Voice Interface ──► LLM Router ──► Supervisor Agent       │
│       │                    │                    │           │
│       ▼                    ▼                    ▼           │
│  Wake Word           Model Selection      Task Planning   │
│  STT/TTS             (local/cloud)       (5 process types) │
├─────────────────────────────────────────────────────────────┤
│  Agent Team: Researcher │ Coder │ Reviewer │ Tester │ Doc  │
├─────────────────────────────────────────────────────────────┤
│  Tools: Browser │ GitHub │ Sandbox │ Memory │ Vision │ Git │
├─────────────────────────────────────────────────────────────┤
│  Security: Docker Sandbox │ Plugin Sandbox │ Human-in-Loop  │
├─────────────────────────────────────────────────────────────┤
│  Persistence: GraphState Checkpoints │ 7-Tier Memory       │
└─────────────────────────────────────────────────────────────┘
```

---

## 📦 Distribution

| Platform | Link |
|----------|------|
| **GitHub** | [vikassangwal/jarvis-omega](https://github.com/vikassangwal/jarvis-omega) |
| **Docker** | `ghcr.io/vikassangwal/jarvis-omega:latest` |
| **VS Code** | [Marketplace](https://marketplace.visualstudio.com/items?itemName=jarvis-omega.jarvis-omega) |
| **Docs** | [jarvis-omega.vercel.app](https://jarvis-omega.vercel.app) |

---

## 🤝 Contributing

See [Contributing Guidelines](contributing/guidelines.md) for:
- Development setup
- Code style (Ruff + MyPy)
- Testing requirements
- PR process

---

## 📄 License

MIT License — see [LICENSE](license.md) for details.

---

## 🙏 Acknowledgments

- [Ollama](https://ollama.ai) for local LLM inference
- [Playwright](https://playwright.dev) for browser automation
- [ChromaDB](https://www.trychroma.com) for vector search
- [Tree-sitter](https://tree-sitter.github.io) for AST parsing
- [LangGraph](https://langchain-ai.github.io/langgraph) for multi-agent patterns