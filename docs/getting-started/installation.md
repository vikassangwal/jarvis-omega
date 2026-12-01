# Installation

## Prerequisites

| Requirement | Version | Purpose |
|-------------|---------|---------|
| **Docker** | 24.0+ | Sandbox execution |
| **Python** | 3.11+ | Core runtime |
| **Node.js** | 20+ | VS Code extension |
| **Ollama** | Latest | Local LLM inference (optional) |
| **Git** | 2.40+ | Version control |

## Quick Install

```bash
# 1. Clone repository
git clone https://github.com/vikassangwal/jarvis-omega
cd jarvis-omega

# 2. Install Python dependencies
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt

# 3. Install Node dependencies (for VS Code extension)
cd frontend/vscode-extension
npm install
cd ../..

# 4. Configure
cp config.example.yaml config.yaml
# Edit config.yaml with your settings
```

## Docker Setup

The sandbox requires Docker. Verify it's working:

```bash
docker run --rm hello-world
```

For rootless Docker (recommended):
```bash
dockerd-rootless-setuptool.sh install
```

## Ollama Setup (Local LLMs)

```bash
# Install Ollama
curl -fsSL https://ollama.ai/install.sh | sh

# Start service
ollama serve

# Pull models
ollama pull llama3.1          # General purpose
ollama pull codellama         # Code generation
ollama pull nomic-embed-text  # Embeddings
```

## Configuration

Edit `config.yaml`:

```yaml
llm:
  provider: "ollama"  # ollama, openai, anthropic
  ollama:
    base_url: "http://localhost:11434"
    default_model: "llama3.1"
    code_model: "codellama"
  openai:
    api_key: "${OPENAI_API_KEY}"
    default_model: "gpt-4o"
  anthropic:
    api_key: "${ANTHROPIC_API_KEY}"
    default_model: "claude-3-5-sonnet"

sandbox:
  type: "docker"
  docker:
    host: "unix:///var/run/docker.sock"
    memory_limit: "2g"
    cpu_limit: 2
    network_mode: "none"
    timeout: 300

github:
  token: "${GITHUB_TOKEN}"
  webhook_secret: "${GITHUB_WEBHOOK_SECRET}"

memory:
  chromadb:
    host: "localhost"
    port: 8000
  embeddings:
    model: "nomic-embed-text"
    provider: "ollama"

browser:
  headless: true
  viewport:
    width: 1920
    height: 1080

plugins:
  enabled: true
  marketplace_url: "https://marketplace.jarvis-omega.dev"
  auto_update: false

voice:
  enabled: true
  wake_word: "hey jarvis"
  stt_model: "whisper-base"
  tts_model: "piper"
```

## Environment Variables

Create `.env` file:

```bash
# LLM Providers (choose one)
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...

# GitHub
GITHUB_TOKEN=ghp_...
GITHUB_WEBHOOK_SECRET=...

# Optional
CHROMADB_HOST=localhost
CHROMADB_PORT=8000
REDIS_URL=redis://localhost:6379
```

## Verify Installation

```bash
# Test LLM client
python -c "from backend.llm import get_llm_client; c=get_llm_client(); print(c.complete('Hello'))"

# Test sandbox
python -c "from backend.sandbox import get_sandbox; s=get_sandbox(); print(s.execute('python', 'print(1+1)'))"

# Test GitHub client
python -c "from backend.tools.github import get_github_client; c=get_github_client(); print('GitHub client ready')"

# Run tests
pytest backend/tests/ -v
```

## VS Code Extension

### From Source
```bash
cd frontend/vscode-extension
npm install
npm run compile
code --install-extension .
```

### From Marketplace (coming soon)
```bash
code --install-extension jarvis-omega.jarvis-omega
```

## Troubleshooting

### Docker permission denied
```bash
sudo usermod -aG docker $USER
newgrp docker
```

### Ollama connection refused
```bash
ollama serve
# Check: curl http://localhost:11434/api/tags
```

### ChromaDB connection failed
```bash
docker run -d --name chroma -p 8000:8000 chromadb/chroma:0.4.22
```

### Port conflicts
Default ports:
- Ollama: 11434
- ChromaDB: 8000
- Redis: 6379

Change in `config.yaml` if needed.

## Next Steps

- [Quick Start](quickstart.md) — Run your first agent task
- [API Reference](../API_REFERENCE.md) — Detailed API and subsystem reference
- [LLM Abstraction ADR](../ADR/001-llm-abstraction.md) — Architecture overview