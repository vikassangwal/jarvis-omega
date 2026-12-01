# JARVIS OMEGA - Migration Guide v1 → v2

## Overview
This guide helps migrate from JARVIS v1 (legacy) to JARVIS OMEGA v2 (current).

## Breaking Changes

### 1. LLM Client Interface
**v1**: Direct Ollama/OpenAI calls
```python
# v1
import ollama
response = ollama.chat(model='llama3', messages=[...])
```

**v2**: Unified abstraction
```python
# v2
from backend.llm import get_llm_client, Message, MessageRole
client = get_llm_client()
response = await client.complete([
    Message.system("..."),
    Message.user("..."),
])
```

**Migration**: Replace direct provider calls with `get_llm_client()`.

### 2. Tool Registration
**v1**: Manual function registration
```python
# v1
TOOLS = {"my_tool": my_function}
```

**v2**: Decorator-based with ToolRegistry
```python
# v2
from backend.tools import tool_registry

@tool_registry.tool("my_tool", "Description")
async def my_tool(param: str) -> dict:
    return {"result": param}
```

### 3. Agent Base Class
**v1**: Simple class with `run()` method
```python
# v1
class MyAgent:
    def run(self, task):
        return result
```

**v2**: BaseAgent with LLM integration
```python
# v2
from backend.agents import BaseAgent, AgentTask
from backend.core.graph_state import GraphState

class MyAgent(BaseAgent):
    async def execute(self, task: AgentTask, state: GraphState) -> Any:
        return result
```

### 4. Configuration
**v1**: `config.yaml` with flat structure
```yaml
# v1
ollama_host: localhost:11434
model: llama3
```

**v2**: Structured config with environments
```yaml
# v2 (config.yaml)
llm:
  provider: ollama
  model: llama3.3:latest
  temperature: 0.7
sandbox:
  provider: docker
  memory_limit: "512m"
  timeout: 30
github:
  token: ${GITHUB_TOKEN}
```

### 5. Memory System
**v1**: Simple key-value store
```python
# v1
memory.set("key", "value")
value = memory.get("key")
```

**v2**: 7-tier memory with semantic search
```python
# v2
from backend.memory import search_code, get_code_memory

# Semantic code search
results = await search_code("payment processing")

# Or direct memory access
memory = await get_code_memory()
await memory.add_code_element(...)
```

## New Features in v2

### 1. Sandbox Execution
```python
from backend.sandbox import get_sandbox, Language

sandbox = get_sandbox()
result = await sandbox.execute(
    code="print(1+1)",
    language=Language.PYTHON,
    files={"data.csv": "col1,col2\n1,2"}
)
```

### 2. Browser Automation
```python
from backend.browser import initialize_browser, browser_goto, browser_click

await initialize_browser()
await browser_goto("https://github.com")
await browser_click(selector="button.submit")
```

### 3. GitHub Integration
```python
from backend.tools.github import github_issue_create, github_pr_create

issue = await github_issue_create("owner/repo", "Bug", "Description")
pr = await github_pr_create("owner/repo", "Fix", "branch", "main")
```

### 4. Self-Correction Loop
```python
from backend.agents import self_correct

result = await self_correct(
    code="def buggy(): return 1/0",
    test_path="tests/",
    max_iterations=3
)
```

### 5. Plugin System
```python
from backend.plugins import install_plugin, search_plugins

await install_plugin("github-integration")
plugins = await search_plugins(query="slack", category="notification")
```

### 6. Multi-Agent Teams
```python
from backend.agents import create_development_team

team = create_development_team("my-team")
result = await team.execute("Build user authentication API")
```

## Migration Checklist

- [ ] Update LLM client calls to use `get_llm_client()`
- [ ] Migrate tools to `@tool_registry.tool` decorator
- [ ] Update agents to inherit from `BaseAgent`
- [ ] Convert config to new structured format
- [ ] Replace memory calls with new 7-tier API
- [ ] Add sandbox execution for code-running tools
- [ ] Update browser automation to new Playwright API
- [ ] Migrate GitHub tools to new client
- [ ] Add self-correction to code generation workflows
- [ ] Package custom tools/agents as plugins
- [ ] Update CI/CD to use new workflow generators
- [ ] Test all workflows end-to-end

## Compatibility Layer

For gradual migration, a compatibility module is available:

```python
# Temporary compatibility imports
from backend.compat.v1 import (
    ollama_chat as legacy_ollama_chat,
    openai_chat as legacy_openai_chat,
    Memory as LegacyMemory,
    ToolRegistry as LegacyToolRegistry,
)
```

**Note**: Compatibility layer will be removed in v3.0.

## Support

- Documentation: https://github.com/vikassangwal/jarvis-omega/docs
- Issues: https://github.com/vikassangwal/jarvis-omega/issues
- Discussions: https://github.com/vikassangwal/jarvis-omega/discussions