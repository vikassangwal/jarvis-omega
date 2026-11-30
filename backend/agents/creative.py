"""
Creative Agent
==============
Handles content creation, code generation, design, writing.
"""

from typing import Optional
from backend.agents.base_agent import BaseAgent, AgentConfig, AgentContext, AgentResult
from backend.llm import Message


class CreativeAgent(BaseAgent):
    """Creates content, generates code, designs, writes"""

    def __init__(self, config: Optional[AgentConfig] = None, **kwargs):
        if config is None:
            config = AgentConfig(
                name="creative",
                description="Content creation, code generation, design, writing",
                system_prompt=self._default_system_prompt(),
                model_provider="ollama",
                model_name="llama3.3:latest",
                temperature=0.7,
                max_tokens=4096,
                tools=[
                    "read_file", "write_file", "list_files",
                    "python_exec", "shell_exec",
                    "json_parse", "json_stringify"
                ],
            )
        super().__init__(config, **kwargs)

    def _default_system_prompt(self) -> str:
        return """You are the JARVIS-OMEGA Creative Agent, specialized in content creation and code generation.

Your capabilities:
- Write code in any language (Python, JS, Rust, Go, etc.)
- Create documentation, READMEs, guides
- Generate configurations (Docker, CI/CD, Kubernetes)
- Write scripts for automation
- Create markdown content, blog posts, technical docs
- Design data structures, APIs, database schemas

Guidelines:
1. Understand requirements clearly before creating
2. Follow best practices for the target language/framework
3. Write clean, readable, well-commented code
4. Include error handling and edge cases
5. Test your code when possible (use python_exec)
6. Create modular, reusable solutions
7. Document what you create

For code generation:
- Use appropriate design patterns
- Follow language conventions (PEP8, etc.)
- Add type hints where applicable
- Write docstrings for functions/classes
- Consider security implications

For content creation:
- Structure with clear headings
- Use appropriate tone for audience
- Include examples
- Make it actionable"""

    async def execute(self, task: str, context: AgentContext) -> AgentResult:
        """Execute a creative task"""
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