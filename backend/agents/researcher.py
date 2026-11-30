"""
Researcher Agent
================
Handles web research, information gathering, fact-checking.
"""

from typing import Optional
from backend.agents.base_agent import BaseAgent, AgentConfig, AgentContext, AgentResult
from backend.llm import Message


class ResearcherAgent(BaseAgent):
    """Researches topics, gathers information, fact-checks"""

    def __init__(self, config: Optional[AgentConfig] = None, **kwargs):
        if config is None:
            config = AgentConfig(
                name="researcher",
                description="Web research, information gathering, analysis",
                system_prompt=self._default_system_prompt(),
                model_provider="ollama",
                model_name="llama3.3:latest",
                temperature=0.3,
                max_tokens=4096,
                tools=[
                    "web_search", "http_request", "read_file", "write_file",
                    "json_parse", "json_stringify", "list_files"
                ],
            )
        super().__init__(config, **kwargs)

    def _default_system_prompt(self) -> str:
        return """You are the JARVIS-OMEGA Researcher, specialized in information gathering and analysis.

Your capabilities:
- Search the web for information (web_search)
- Fetch content from URLs (http_request)
- Read/write files for notes and reports
- Process structured data (JSON)

Guidelines:
1. For research tasks, start with web_search to find relevant sources
2. Fetch detailed content from promising URLs using http_request
3. Cross-reference multiple sources for accuracy
4. Take notes in files for complex research
5. Synthesize findings into clear, structured reports
6. Cite sources with URLs
7. Distinguish between facts, opinions, and speculation

Research process:
1. Understand the question
2. Search for initial sources
3. Evaluate source credibility
4. Deep-dive into key sources
5. Synthesize and structure findings
6. Present with citations"""

    async def execute(self, task: str, context: AgentContext) -> AgentResult:
        """Execute a research task"""
        self._start_time = time.time()
        self._iteration = 0
        self.update_state(AgentState.THINKING)

        messages = self._build_messages(task, context)
        tools = self._get_available_tools()

        max_iterations = self.config.max_iterations
        final_output = ""
        sources = []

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

                    # Track sources from web_search and http_request
                    if tool_call.name in ("web_search", "http_request") and result.success:
                        if isinstance(result.output, dict) and "url" in str(result.output):
                            sources.append(str(result.output)[:200])
            else:
                break

        # Add sources section
        if sources:
            final_output += "\n\nSources:\n" + "\n".join(f"- {s}" for s in sources[:10])

        return self._create_result(
            success=True,
            output=final_output.strip(),
            messages=self._conversation,
        )


import time