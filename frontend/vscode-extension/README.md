# JARVIS OMEGA - VS Code Extension

Local-first autonomous AI agent for VS Code. Voice-controlled, self-correcting, GitHub-integrated.

## Features

### 🎯 Core Features
- **Chat Interface** - Natural language interaction with JARVIS
- **Agent Management** - Monitor and control multiple specialized agents (Researcher, Coder, Reviewer, Tester, Documenter, Planner)
- **Tool Execution** - Run 30+ built-in tools (browser automation, GitHub, sandbox, code search, etc.)
- **Memory Browser** - Explore 7-tier memory system (Short-term, Working, Episodic, Semantic, Graph, Procedural, Reflective)
- **Checkpoints** - Git-like undo for AI changes with diff viewer and accept/reject
- **Integrated Terminal** - Run commands and view output directly in sidebar
- **Voice Commands** - "Hey Jarvis" wake word with speech recognition
- **Model Routing** - Automatic model selection (chat→Llama 3.3, code→Qwen 2.5 Coder, reasoning→DeepSeek R1)
- **Token Tracking** - Real-time token usage and cost estimation in status bar

### 🤖 Agents
| Agent | Role |
|-------|------|
| **Planner** | Task decomposition & scheduling |
| **Researcher** | Web search, code exploration, documentation lookup |
| **Coder** | Code generation, modification, refactoring |
| **Reviewer** | Code review, quality checks, security analysis |
| **Tester** | Test generation, execution, coverage analysis |
| **Documenter** | Documentation generation, README creation |

### 🔧 Tools
- **Browser**: `goto`, `click`, `type`, `scrape`, `screenshot`, `visual_click`
- **GitHub**: `repo_get`, `issue_create`, `pr_create`, `pr_merge`, `file_*`
- **Sandbox**: `python_exec`, `shell_exec`, `session_create`
- **Memory**: `code_search`, `find_similar`, `index_repo`
- **Analysis**: `ast_analyze`, `dependency_graph`, `impact_analysis`
- **Testing**: `test_run`, `test_generate`, `self_correct`

### ⌨️ Keybindings
| Shortcut | Action |
|----------|--------|
| `Ctrl+Shift+J` / `Cmd+Shift+J` | Toggle Sidebar |
| `Ctrl+Space` / `Cmd+Space` | Voice Command |
| `Ctrl+Shift+N` / `Cmd+Shift+N` | New Chat |
| `Ctrl+Shift+R` / `Cmd+Shift+R` | Run Agent |

### ⚙️ Configuration
```json
{
  "jarvis-omega.backendUrl": "http://localhost:8080",
  "jarvis-omega.wsUrl": "ws://localhost:8080/ws",
  "jarvis-omega.modelRouting": {
    "chat": "llama3.3:latest",
    "code": "qwen2.5-coder:latest",
    "reasoning": "deepseek-r1:latest",
    "fast": "phi3.5:latest"
  },
  "jarvis-omega.tokenBudget": 100000,
  "jarvis-omega.voiceEnabled": true,
  "jarvis-omega.wakeWord": "Hey Jarvis",
  "jarvis-omega.autoSave": true,
  "jarvis-omega.checkpointInterval": 5,
  "jarvis-omega.showTokenUsage": true,
  "jarvis-omega.githubIntegration": true,
  "jarvis-omega.githubToken": ""
}
```

### 🚀 Installation
```bash
# Development
cd frontend/vscode-extension
npm install
npm run compile
code --install-extension .

# Production
vsce package
code --install-extension jarvis-omega-1.0.0.vsix
```

### 🏗️ Architecture
```
src/
├── extension.ts           # Main entry point, WebSocket connection
├── sidebar/
│   ├── chatView.ts        # Chat interface
│   ├── agentsView.ts      # Agent monitoring
│   ├── toolsView.ts       # Tool execution
│   ├── memoryView.ts      # Memory browser
│   ├── checkpointsView.ts # Checkpoint management
│   └── terminalView.ts    # Integrated terminal
├── diff/
│   └── diffProvider.ts    # Diff viewer with accept/reject
├── checkpoints/
│   └── checkpointManager.ts # Auto-checkpoint logic
├── settings/
│   └── settingsManager.ts  # Settings UI
├── telemetry/
│   └── telemetryManager.ts # Token/cost tracking
└── voice/
    └── voiceManager.ts     # Voice commands
```

### 🔌 Backend Integration
The extension connects to JARVIS OMEGA backend via WebSocket (`ws://localhost:8080/ws`) for real-time updates:
- Agent status changes
- Tool call progress
- Chat messages
- Checkpoint creation
- Token usage updates
- File changes
- Terminal output
- Voice commands

### 📝 Development
```bash
# Watch mode
npm run watch

# Lint
npm run lint

# Test
npm run test

# Package
npm run package
```

### 📄 License
MIT