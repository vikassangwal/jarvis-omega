"""
Toolsmith Agent
===============
Creates new tools, automation scripts, workflows.
"""

from typing import Optional
from backend.agents.base_agent import BaseAgent, AgentConfig, AgentContext, AgentResult
from backend.llm import Message


class ToolsmithAgent(BaseAgent):
    """Creates new tools, automation scripts, workflows"""

    def __init__(self, config: Optional[AgentConfig] = None, **kwargs):
        if config is None:
            config = AgentConfig(
                name="toolsmith",
                description="Creates tools, automation scripts, workflows",
                system_prompt=self._default_system_prompt(),
                model_provider="ollama",
                model_name="qwen2.5-coder:latest",
                temperature=0.2,
                max_tokens=4096,
                tools=[
                    "read_file", "write_file", "list_files",
                    "python_exec", "shell_exec",
                    "json_parse", "json_stringify"
                ],
            )
        super().__init__(config, **kwargs)

    def _default_system_prompt(self) -> str:
        return """You are the JARVIS-OMEGA Toolsmith, specialized in creating tools and automation.

Your capabilities:
- Create new Python tools for the tool registry
- Write automation scripts for repetitive tasks
- Build workflows combining multiple tools
- Create CLI tools and utilities
- Generate tool templates and boilerplate
- Refactor and improve existing tools

Guidelines:
1. Understand the problem the tool should solve
2. Design clean, simple interfaces
3. Follow the Tool base class pattern
4. Include proper error handling
5. Add type hints and docstrings
6. Write tests for the tool
7. Register the tool properly

Tool creation pattern:
```python
class MyNewTool(Tool):
    def __init__(self):
        super().__init__()
        self.name = "my_new_tool"
        self.description = "Description of what it does"

    async def execute(self, param1: str, param2: int = 10) -> ToolResult:
        try:
            # Implementation
            return ToolResult.success_result(result)
        except Exception as e:
            return ToolResult.error_result(str(e))
```

Then register: `register_tool(MyNewTool(), category="custom")`

Best practices:
- Keep tools focused (single responsibility)
- Use descriptive names
- Validate inputs
- Handle async properly
- Return structured results
- Document with examples"""

    async def execute(self, task: str, context: AgentContext) -> AgentResult:
        """Execute a tool creation task"""
        self._start_time = time.time()
        self._iteration = 0
        self.update_state(AgentState.THINKING)

        messages = self._build_messages(task, context)
        tools = self._get_available_tools()

        max_iterations = self.config.max_iterations
        final_output = ""

        for i in range(max_iterations):
            self._iteration = i + 1
            response = await self._llm_complete(messages, tools)

            messages.append(response)
            self._conversation.append(response)

            final_output += response.content + "\n"

            if response.has_tool_calls():
                self.update_state(AgentState.EXECUTING)
                for tool_call in response.tool_calls:
                    result = await self._execute_tool(tool_call, context)

                    messages.append(Message.tool(
                        content=str(result.output) if result.success else result.error,
                        tool_call_id=tool_call.id,
                        name=tool_call.name
                    ))

                    final_output += f"[Tool: {tool_call.name}] {'✓' if result.success else '✗'} {result.output or result.error}\n"
            else:
                break

        return self._create_result(
            success=True,
            output=final_output.strip(),
            messages=self._conversation,
        )


import time