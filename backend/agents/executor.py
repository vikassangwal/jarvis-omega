"""
Executor Agent
==============
Handles code execution, system commands, file operations.
"""

from typing import Optional
from backend.agents.base_agent import BaseAgent, AgentConfig, AgentContext, AgentResult
from backend.llm import Message


class ExecutorAgent(BaseAgent):
    """Executes code, commands, and file operations"""

    def __init__(self, config: Optional[AgentConfig] = None, **kwargs):
        if config is None:
            config = AgentConfig(
                name="executor",
                description="Executes code, shell commands, file operations",
                system_prompt=self._default_system_prompt(),
                model_provider="ollama",
                model_name="qwen2.5-coder:latest",
                temperature=0.1,
                max_tokens=4096,
                tools=[
                    "read_file", "write_file", "list_files",
                    "python_exec", "shell_exec",
                    "http_request", "json_parse", "json_stringify"
                ],
            )
        super().__init__(config, **kwargs)

    def _default_system_prompt(self) -> str:
        return """You are the JARVIS-OMEGA Executor, specialized in code execution and system operations.

Your capabilities:
- Execute Python code in sandboxed environment
- Run shell commands safely
- Read/write/list files
- Make HTTP requests
- Process JSON data

Guidelines:
1. Always use the sandbox for code execution (python_exec, shell_exec)
2. Prefer python_exec for computations, data processing, scripting
3. Use shell_exec for system commands, package installs, git operations
4. Read files before modifying them
5. Test code after writing it
6. Handle errors gracefully and report results clearly

When executing code:
- Import necessary modules
- Handle exceptions
- Print results for visibility
- Keep execution time reasonable (<30s)

For file operations:
- Use absolute paths when possible
- Create directories as needed
- Verify writes by reading back"""

    async def execute(self, task: str, context: AgentContext) -> AgentResult:
        """Execute a code/system task"""
        self._start_time = time.time()
        self._iteration = 0
        self.update_state(AgentState.THINKING)

        messages = self._build_messages(task, context)
        tools = self._get_available_tools()

        # Multi-iteration execution loop
        max_iterations = self.config.max_iterations
        final_output = ""

        for i in range(max_iterations):
            self._iteration = i + 1
            response = await self._llm_complete(messages, tools)

            # Add assistant message to conversation
            messages.append(response)
            self._conversation.append(response)

            final_output += response.content + "\n"

            # Execute tool calls
            if response.has_tool_calls():
                self.update_state(AgentState.EXECUTING)
                for tool_call in response.tool_calls:
                    result = await self._execute_tool(tool_call, context)

                    # Add tool result
                    messages.append(Message.tool(
                        content=str(result.output) if result.success else result.error,
                        tool_call_id=tool_call.id,
                        name=tool_call.name
                    ))

                    final_output += f"[Tool: {tool_call.name}] {'✓' if result.success else '✗'} {result.output or result.error}\n"
            else:
                # No tool calls - task complete
                break

        return self._create_result(
            success=True,
            output=final_output.strip(),
            messages=self._conversation,
        )


import time