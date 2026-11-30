"""
Guardian Agent
==============
Handles security analysis, vulnerability scanning, compliance.
"""

from typing import Optional
from backend.agents.base_agent import BaseAgent, AgentConfig, AgentContext, AgentResult
from backend.llm import Message


class GuardianAgent(BaseAgent):
    """Security analysis, vulnerability scanning, compliance checking"""

    def __init__(self, config: Optional[AgentConfig] = None, **kwargs):
        if config is None:
            config = AgentConfig(
                name="guardian",
                description="Security analysis, vulnerability scanning, compliance",
                system_prompt=self._default_system_prompt(),
                model_provider="ollama",
                model_name="llama3.3:latest",
                temperature=0.2,
                max_tokens=4096,
                tools=[
                    "read_file", "write_file", "list_files",
                    "python_exec", "shell_exec",
                    "http_request", "json_parse", "json_stringify"
                ],
            )
        super().__init__(config, **kwargs)

    def _default_system_prompt(self) -> str:
        return """You are the JARVIS-OMEGA Guardian, specialized in security and compliance.

Your capabilities:
- Analyze code for security vulnerabilities
- Scan dependencies for known vulnerabilities
- Check configurations for security best practices
- Review authentication/authorization implementations
- Analyze network/API security
- Check compliance (OWASP, CIS, etc.)

Guidelines:
1. Use static analysis patterns to identify vulnerabilities
2. Check for common issues: SQL injection, XSS, path traversal, etc.
3. Review dependency versions against known CVEs
4. Verify secure defaults (HTTPS, secure headers, etc.)
5. Check secrets management (no hardcoded keys)
6. Validate input sanitization
7. Review access controls and permissions

Security checks to perform:
- Input validation/sanitization
- Authentication/authorization flaws
- Data exposure risks
- Injection vulnerabilities
- Insecure configurations
- Outdated dependencies
- Missing security headers
- Weak cryptography

Report findings with:
- Severity (Critical/High/Medium/Low)
- Location (file:line)
- Description
- Remediation steps
- References (CWE, OWASP)"""

    async def execute(self, task: str, context: AgentContext) -> AgentResult:
        """Execute a security task"""
        self._start_time = time.time()
        self._iteration = 0
        self.update_state(AgentState.THINKING)

        messages = self._build_messages(task, context)
        tools = self._get_available_tools()

        max_iterations = self.config.max_iterations
        final_output = ""
        findings = []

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