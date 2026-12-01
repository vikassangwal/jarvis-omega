# JARVIS OMEGA - API Reference

## Overview
JARVIS OMEGA provides a comprehensive Python API for building autonomous AI agents with local-first, privacy-preserving architecture.

**Base URL**: `http://localhost:8080/api/v1`
**WebSocket**: `ws://localhost:8080/ws`

---

## Authentication
```python
# Environment variables
OLLAMA_HOST=http://localhost:11434
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-...
GITHUB_TOKEN=ghp_...
```

---

## Core Modules

### LLM Client (`backend.llm`)
```python
from backend.llm import get_llm_client, LLMProvider, LLMConfig, Message, MessageRole

# Auto-select best available model
client = get_llm_client()

# Or specify provider/model
client = get_llm_client(
    provider=LLMProvider.OLLAMA,
    model="llama3.3:latest",
    temperature=0.7,
    max_tokens=4096,
)

# Simple completion
response = await client.complete([
    Message.system("You are a helpful assistant."),
    Message.user("Hello!"),
])

# Streaming
async for chunk in client.stream_complete(messages):
    print(chunk, end="")

# With tools
tools = [{
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "Get weather for location",
        "parameters": {
            "type": "object",
            "properties": {
                "location": {"type": "string"}
            },
            "required": ["location"]
        }
    }
}]
response = await client.complete(messages, tools=tools, tool_choice="auto")
```

### Sandbox (`backend.sandbox`)
```python
from backend.sandbox import get_sandbox, SandboxProvider, Language

sandbox = get_sandbox()

# Execute code
result = await sandbox.execute(
    code="print(1 + 1)",
    language=Language.PYTHON,
)

# With files
result = await sandbox.execute(
    code="import pandas as pd\ndf = pd.read_csv('data.csv')\nprint(df.head())",
    language=Language.PYTHON,
    files={"data.csv": "col1,col2\n1,2\n3,4"},
)

# Persistent session
session_id = await sandbox.create_session()
for i in range(10):
    result = await sandbox.execute_in_session(session_id, f"x = {i}")
await sandbox.close_session(session_id)
```

### GitHub Integration (`backend.tools.github`)
```python
from backend.tools.github import (
    get_github_client,
    github_repo_get,
    github_issue_create,
    github_pr_create,
    github_issue_to_pr,
)

client = get_github_client()

# Repository
repo = await github_repo_get("owner/repo")

# Issues
issue = await github_issue_create("owner/repo", "Bug: Login fails", "Description...")
issues = await github_issue_list("owner/repo", state="open", labels=["bug"])

# Pull Requests
pr = await github_pr_create("owner/repo", "Fix login", "feature/login-fix", "main")
files = await github_pr_files("owner/repo", 123)
diff = await github_pr_diff("owner/repo", 123)

# Issue → PR Pipeline
pr = await github_issue_to_pr("owner/repo", 123, base_branch="main")
```

### Browser Automation (`backend.browser`)
```python
from backend.browser import (
    initialize_browser,
    browser_goto,
    browser_click,
    browser_type,
    browser_scrape,
    browser_screenshot,
    browser_visual_click,
    get_browser_client,
)

# Initialize
session = await initialize_browser()

# Navigate
await browser_goto("https://github.com", wait_until="networkidle")

# Interact
await browser_click(selector="button.submit")
await browser_type(selector="input[name='email']", text="user@example.com")

# Scrape
data = await browser_scrape()
print(data.title, data.text, data.links)

# Visual grounding - "click the blue button"
await browser_visual_click(x=500, y=300)

# Screenshot
screenshot = await browser_screenshot(full_page=True)
screenshot.save("page.png")
```

### Code Memory (`backend.memory.code_memory`)
```python
from backend.memory import search_code, find_similar_function, index_repository

# Search code
results = await search_code("payment processing", n_results=10, language="python")

# Find similar functions
similar = await find_similar_function("process_payment", n_results=5)

# Index repository
count = await index_repository("/path/to/repo", repo_name="my-project", commit="abc123")
```

### Self-Correction Loop (`backend.agents.self_correction`)
```python
from backend.agents import self_correct, self_correct_file

# Correct code string
result = await self_correct(
    code="def buggy():\n    return 1/0",
    test_path="tests/test_buggy.py",
    max_iterations=3,
)

# Correct file
result = await self_correct_file(
    file_path="src/buggy.py",
    test_path="tests/",
    max_iterations=3,
)

if result.success:
    print("Fixed!")
    print(result.final_code)
```

### Plugin System (`backend.plugins`)
```python
from backend.plugins import (
    get_plugin_manager,
    initialize_plugins,
    install_plugin,
    search_plugins,
)

# Initialize
manager = await initialize_plugins("./plugins")

# Install plugin
result = await install_plugin("my_plugin")

# Search marketplace
plugins = await search_plugins(query="github", category="integration")
```

### Multi-Agent Supervision (`backend.agents.supervisor`, `backend.agents.team`)
```python
from backend.agents import (
    create_supervisor,
    create_development_team,
    SupervisorConfig,
    ProcessType,
)

# Supervisor
supervisor = await create_supervisor(
    config=SupervisorConfig(process_type=ProcessType.SEQUENTIAL),
)
result = await supervisor.run("Build a REST API for user management")

# Team
team = create_development_team("my_team")
result = await team.execute("Refactor authentication module")
```

---

## WebSocket Events

### Client → Server
```json
{
  "type": "chat_message",
  "data": {"message": "Hello", "thread_id": "abc123"}
}
{
  "type": "run_agent",
  "data": {"agent": "coder", "task": "Fix bug", "context": {}}
}
{
  "type": "execute_tool",
  "data": {"tool": "browser_goto", "input": {"url": "https://example.com"}, "call_id": "call_123"}
}
{
  "type": "voice_command",
  "data": {"command": "Run tests", "confidence": 0.95}
}
```

### Server → Client
```json
{
  "type": "agent_status",
  "data": {"name": "coder", "status": "running", "current_task": "Fix bug", "progress": 50}
}
{
  "type": "tool_call",
  "data": {"call_id": "call_123", "tool": "browser_goto", "status": "completed", "output": {"url": "..."}, "endTime": 1234567890}
}
{
  "type": "chat_message",
  "data": {"id": "msg_123", "role": "assistant", "content": "Fixed!", "timestamp": 1234567890}
}
{
  "type": "token_usage",
  "data": {"input": 100, "output": 50, "total": 150, "cost": 0.001}
}
{
  "type": "checkpoint_created",
  "data": {"id": "cp_123", "description": "Auto-checkpoint", "files": ["src/main.py"], "tokenUsage": {"total": 150}}
}
```

---

## Error Handling
All async functions raise exceptions on failure. Common patterns:
```python
try:
    result = await some_operation()
except ValueError as e:
    # Invalid input
except RuntimeError as e:
    # Execution error
except ConnectionError as e:
    # Backend unavailable
```

---

## Rate Limits
- **LLM**: Depends on provider (Ollama: unlimited local, OpenAI/Anthropic: per API tier)
- **GitHub**: 5000 req/hr (authenticated)
- **Browser**: Limited by Playwright instance
- **Sandbox**: Configurable via resource limits

---

## Versioning
API version in response headers: `X-API-Version: 1.0.0`

---
*Generated from JARVIS OMEGA source code*