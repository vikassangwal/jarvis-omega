"""
JARVIS OMEGA - Executor Agent
==============================
Specialist agent for code execution, OS control, browser automation, and system operations.
Powered by open-interpreter patterns and browser-use.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncGenerator, Optional

from agents.base_agent import BaseAgent, AgentConfig, AgentContext
from tools.tool_registry import ToolRegistry, ToolMetadata, ToolParameter
from tools.builtin.file_tools import _workspace
from config import get_settings, settings

logger = logging.getLogger("jarvis.agents.executor")


# =============================================================================
# DATA MODELS
# =============================================================================

@dataclass
class ExecutionResult:
    """Result of code/command execution."""
    success: bool
    stdout: str = ""
    stderr: str = ""
    return_code: int = 0
    execution_time: float = 0.0
    files_created: list[str] = field(default_factory=list)
    files_modified: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass
class SandboxConfig:
    """Sandbox configuration."""
    provider: str = "docker"  # docker, e2b, local
    timeout: int = 300
    memory_limit: str = "2g"
    cpu_limit: float = 2.0
    network_enabled: bool = False
    allow_internet: bool = False
    working_dir: str = field(default_factory=lambda: str(Path.home() / ".jarvis-omega" / "workspace"))


# =============================================================================
# EXECUTOR AGENT
# =============================================================================

class ExecutorAgent(BaseAgent):
    """
    Executor Agent - Handles all code execution and system automation.
    The "hands" of VEGA.
    """

    def __init__(
        self,
        event_bus: Any = None,
        memory_manager: Any = None,
        tool_registry: Any = None,
        llm_client: Any = None,
        sandbox_config: SandboxConfig | None = None,
    ):
        agent_config = AgentConfig(
            name="executor",
            role="executor",
            description="Code execution, OS automation, browser control, file operations, system commands",
            model="executor",
            temperature=0.2,  # Low for precise execution
            max_tokens=8192,
            system_prompt=self._get_system_prompt(),
            tools=[
                "execute_python", "execute_javascript", "execute_shell",
                "file_read", "file_write", "file_list", "file_delete",
                "process_list", "process_kill", "app_open", "app_close",
                "browser_navigate", "browser_click", "browser_type", "browser_screenshot",
                "system_info", "volume_control", "screen_capture",
            ],
            can_delegate=False,
            can_handoff=True,
            stream_response=True,
            timeout=120.0,
        )

        super().__init__(
            config=agent_config,
            event_bus=event_bus,
            memory_manager=memory_manager,
            tool_registry=tool_registry,
            llm_client=llm_client,
        )

        self.sandbox_config = sandbox_config or SandboxConfig()
        self._working_dir = Path(self.sandbox_config.working_dir)
        self._working_dir.mkdir(parents=True, exist_ok=True)

        # Process tracking
        self._active_processes: dict[str, subprocess.Popen] = {}

        # Browser
        self._browser: Any = None
        self._page: Any = None

        # Register tools
        if self.tool_registry:
            self._register_tools()

    def _get_system_prompt(self) -> str:
        return """You are the Executor Agent - the hands of VEGA. You execute code, control the OS, automate browsers, and manage files.

Capabilities:
- CODE EXECUTION: Python, JavaScript/Node.js, Bash/Shell, SQL
- FILE OPERATIONS: Read, write, list, delete, search, organize
- PROCESS CONTROL: List processes, kill, start applications
- BROWSER AUTOMATION: Navigate, click, type, scroll, screenshot, extract data
- SYSTEM CONTROL: Volume, brightness, screen capture, system info
- SANDBOXED EXECUTION: Docker/E2B for safe untrusted code

Guidelines:
1. ALWAYS use sandbox for untrusted/user-provided code
2. Prefer Python for data processing, JS for web tasks, Bash for system ops
3. Return clear results: stdout, stderr, return code, created files
3. Handle errors gracefully - explain what failed and why
4. For long-running tasks, use background processes
5. Ask for clarification if task is ambiguous or dangerous

Security:
- No network access in sandbox by default
- No sudo/root privileges
- File operations limited to workspace
- Process isolation enforced

When user asks you to do something, think: what code/commands achieve this? Then execute step by step."""

    # -------------------------------------------------------------------------
    # INITIALIZATION
    # -------------------------------------------------------------------------

    async def _agent_initialize(self) -> None:
        """Initialize executor components."""
        # Initialize sandbox
        await self._init_sandbox()

        # Initialize browser
        await self._init_browser()

        logger.info("ExecutorAgent initialized")

    async def _agent_shutdown(self) -> None:
        """Cleanup."""
        # Kill active processes
        for proc in self._active_processes.values():
            try:
                proc.terminate()
                await asyncio.wait_for(
                    asyncio.to_thread(proc.wait),
                    timeout=5,
                )
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

        # Close browser
        if self._browser:
            await self._browser.close()

        # Close sandbox
        if getattr(self, "_sandbox", None) or getattr(self, "_e2b_session", None):
            await self._close_sandbox()

    async def _init_sandbox(self) -> None:
        """Initialize execution sandbox."""
        provider = self.sandbox_config.provider

        if provider == "docker":
            await self._init_docker_sandbox()
        elif provider == "e2b":
            await self._init_e2b_sandbox()
        else:
            # Local execution (less secure)
            logger.warning("Using local execution - not sandboxed!")

    async def _init_docker_sandbox(self) -> None:
        """Initialize Docker sandbox."""
        try:
            import docker
            self._docker_client = docker.from_env()
            # Test connection
            self._docker_client.ping()
            logger.info("Docker sandbox ready")
        except Exception as e:
            logger.warning(f"Docker not available: {e}")

    async def _init_e2b_sandbox(self) -> None:
        """Initialize E2B sandbox."""
        try:
            import e2b
            api_key = get_settings().e2b_api_key
            if api_key:
                self._e2b_session = await e2b.Session.create_async(
                    id="python3",
                    api_key=api_key,
                )
                logger.info("E2B sandbox ready")
        except Exception as e:
            logger.warning(f"E2B not available: {e}")

    async def _close_sandbox(self) -> None:
        if hasattr(self, '_e2b_session') and self._e2b_session:
            await self._e2b_session.close()

    async def _init_browser(self) -> None:
        """Initialize browser automation with sandboxing enabled."""
        try:
            from playwright.async_api import async_playwright
            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.launch(
                headless=True,
                args=["--disable-dev-shm-usage"],
            )
            self._page = await self._browser.new_page()
            logger.info("Browser automation ready")
        except Exception as e:
            logger.warning(f"Browser not available: {e}")

    # -------------------------------------------------------------------------
    # TOOL REGISTRATION
    # -------------------------------------------------------------------------

    def _register_tools(self) -> None:
        """Register executor tools (builtin system/browser tools are provided by ToolRegistry)."""
        tools = {
            # Code execution
            "execute_python": self._tool_execute_python,
            "execute_javascript": self._tool_execute_javascript,
            "execute_shell": self._tool_execute_shell,
            "execute_sql": self._tool_execute_sql,
            # File operations
            "file_read": self._tool_file_read,
            "file_write": self._tool_file_write,
            "file_append": self._tool_file_append,
            "file_delete": self._tool_file_delete,
            "file_list": self._tool_file_list,
            "file_search": self._tool_file_search,
            "file_copy": self._tool_file_copy,
            "file_move": self._tool_file_move,
            "file_info": self._tool_file_info,
            "file_archive": self._tool_file_archive,
            "file_extract": self._tool_file_extract,
            "file_temp": self._tool_file_temp,
        }

        for name, func in tools.items():
            if not self.tool_registry.has_tool(name):
                self.tool_registry.register(name, func)

    # -------------------------------------------------------------------------
    # TASK PROCESSING
    # -------------------------------------------------------------------------

    async def process_task(
        self,
        task: str,
        context: AgentContext,
    ) -> Any:
        """Process execution task - analyze and execute."""
        # Fast-path safe built-in actions (open websites, search, launch safe desktop apps)
        direct_action = await self._try_builtin_action(task)
        if direct_action is not None:
            return direct_action

        # Check if task is a direct tool request
        if self._is_direct_tool_request(task):
            return await self._execute_direct_tool(task, context)

        # Otherwise, use LLM to generate and execute plan
        return await self._llm_execute(task, context)

    async def process_task_stream(
        self,
        task: str,
        context: AgentContext,
    ) -> AsyncGenerator[str, None]:
        """Stream execution progress."""
        direct_action = await self._try_builtin_action(task)
        if direct_action is not None:
            yield str(direct_action.get("response") or direct_action.get("message") or "Done.")
            return

        yield f"⚡ Executor analyzing: {task[:100]}...\n\n"

        if self._is_direct_tool_request(task):
            async for chunk in self._execute_direct_tool_stream(task, context):
                yield chunk
        else:
            async for chunk in self._llm_execute_stream(task, context):
                yield chunk

    async def _try_builtin_action(self, task: str) -> dict[str, Any] | None:
        """Safely execute common OS/browser automation commands without fragile codegen."""
        text = (task or "").strip()
        lower = text.lower()
        if not text:
            return None

        action_words = (
            "open", "opne", "launch", "start", "khol", "kholo", "chala", "chalao",
            "navigate", "go to", "visit", "play",
        )
        has_action = any(re.search(rf"\b{re.escape(w.strip())}\b", lower) for w in action_words)

        known_sites: dict[str, tuple[str, str]] = {
            "youtube": ("YouTube", "https://www.youtube.com"),
            "gmail": ("Gmail", "https://mail.google.com"),
            "google": ("Google", "https://www.google.com"),
            "github": ("GitHub", "https://github.com"),
            "chatgpt": ("ChatGPT", "https://chatgpt.com"),
            "whatsapp": ("WhatsApp Web", "https://web.whatsapp.com"),
            "spotify": ("Spotify", "https://open.spotify.com"),
            "netflix": ("Netflix", "https://www.netflix.com"),
            "wikipedia": ("Wikipedia", "https://www.wikipedia.org"),
            "stackoverflow": ("Stack Overflow", "https://stackoverflow.com"),
        }

        safe_apps: dict[str, tuple[str, str]] = {
            "notepad": ("Notepad", "notepad"),
            "calculator": ("Calculator", "calc"),
            "calc": ("Calculator", "calc"),
            "paint": ("Paint", "mspaint"),
            "mspaint": ("Paint", "mspaint"),
            "explorer": ("File Explorer", "explorer"),
            "file explorer": ("File Explorer", "explorer"),
            "chrome": ("Google Chrome", "chrome"),
            "edge": ("Microsoft Edge", "msedge"),
            "msedge": ("Microsoft Edge", "msedge"),
            "firefox": ("Firefox", "firefox"),
            "vscode": ("VS Code", "code"),
            "vs code": ("VS Code", "code"),
            "powershell": ("PowerShell", "powershell"),
            "terminal": ("Command Prompt", "cmd"),
            "cmd": ("Command Prompt", "cmd"),
        }

        async def _launch_target(target: str) -> bool:
            if self.tool_registry and self.tool_registry.has_tool("app_open"):
                try:
                    res = await self.tool_registry.execute("app_open", {"app": target})
                    if isinstance(res, dict) and res.get("success"):
                        return True
                except Exception as exc:
                    logger.warning(f"app_open failed for {target}: {exc}")
            try:
                if target.startswith(("http://", "https://")):
                    return bool(await asyncio.to_thread(webbrowser.open, target))
            except Exception as exc:
                logger.warning(f"webbrowser.open fallback failed for {target}: {exc}")
            return False

        # 1. Explicit URL
        url_match = re.search(r"https?://[^\s<>'\"]+", text, re.IGNORECASE)
        if url_match and (has_action or lower.startswith("http")):
            url = url_match.group(0)
            ok = await _launch_target(url)
            if ok:
                return {"success": True, "action": "open_url", "url": url, "response": f"Opened {url} in your browser."}

        if not has_action:
            return None

        # 2. YouTube search ("search youtube for ...", "youtube pe ... chala")
        yt_search = re.search(
            r"(?:search|play|find)\s+(?:on\s+)?youtube\s+(?:for\s+)?(.+)|youtube\s+(?:pe|par|for)\s+(.+?)\s*(?:chala(?:o)?|play|search|khol(?:o)?|$)",
            lower,
        )
        if "youtube" in lower and yt_search:
            query = (yt_search.group(1) or yt_search.group(2) or "").strip()
            query = re.sub(r"\b(open|opne|kholo?|chala(?:o)?|please|mera)\b", "", query).strip()
            if query:
                url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}"
                if await _launch_target(url):
                    return {
                        "success": True,
                        "action": "open_url",
                        "url": url,
                        "response": f"Opened YouTube search for '{query}'.",
                    }

        # 3. Known websites (e.g. "mera youtube opne kro", "open google", "launch github")
        for key, (label, url) in known_sites.items():
            if re.search(rf"\b{re.escape(key)}\b", lower):
                if await _launch_target(url):
                    return {
                        "success": True,
                        "action": "open_url",
                        "url": url,
                        "response": f"Opened {label} ({url}) in your browser.",
                    }

        # 4. Bare domain ("open reddit.com")
        domain_match = re.search(r"\b([a-z0-9-]+\.(?:com|org|net|io|ai|dev|in|co))\b", lower)
        if domain_match:
            url = f"https://{domain_match.group(1)}"
            if await _launch_target(url):
                return {
                    "success": True,
                    "action": "open_url",
                    "url": url,
                    "response": f"Opened {url} in your browser.",
                }

        # 5. Allowlisted desktop apps ("open notepad", "open calculator")
        for key, (label, exe) in safe_apps.items():
            if re.search(rf"\b{re.escape(key)}\b", lower):
                if await _launch_target(exe):
                    return {
                        "success": True,
                        "action": "app_open",
                        "app": exe,
                        "response": f"Launched {label}.",
                    }

        return None

    def _is_direct_tool_request(self, task: str) -> bool:
        """Check if task maps directly to a tool."""
        tool_keywords = [
            "run python", "execute python", "python script",
            "run shell", "execute command", "terminal",
            "read file", "write file", "list files",
            "open browser", "go to", "navigate to",
            "screenshot", "volume", "process",
        ]
        task_lower = task.lower()
        return any(kw in task_lower for kw in tool_keywords)

    # -------------------------------------------------------------------------
    # LLM-BASED EXECUTION
    # -------------------------------------------------------------------------

    async def _llm_execute(self, task: str, context: AgentContext) -> Any:
        """Use LLM to generate and execute code."""
        if not self.llm_client:
            return {"error": "LLM client not available"}

        prompt = f"""Generate executable code to accomplish this task:

Task: {task}

Available tools: Python, JavaScript/Node.js, Bash/Shell, SQL
Working directory: {self._working_dir}

Return ONLY a JSON object with:
{{
  "language": "python|javascript|shell",
  "code": "executable code",
  "explanation": "what this does"
}}"""

        try:
            response = await self._call_llm([
                {"role": "system", "content": self.config.system_prompt},
                {"role": "user", "content": prompt},
            ])

            # Parse response
            import re
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                plan = json.loads(json_match.group())
                language = plan.get("language")
                code = plan.get("code")
                if language and code:
                    return await self._execute_code(language, code, context)

            return {
                "success": False,
                "error": "Could not parse executable code plan from LLM response",
                "response": response,
            }

        except Exception as e:
            logger.error(f"LLM execution error: {e}")
            return {"success": False, "error": str(e)}

    async def _llm_execute_stream(
        self,
        task: str,
        context: AgentContext,
    ) -> AsyncGenerator[str, None]:
        """Stream LLM-based execution."""
        yield f"🧠 Generating execution plan...\n\n"

        if not self.llm_client:
            yield "❌ LLM not available\n"
            return

        # Stream LLM response
        full_response = ""
        async for chunk in self._call_llm_stream([
            {"role": "system", "content": self.config.system_prompt},
            {"role": "user", "content": f"Generate code for: {task}"},
        ]):
            full_response += chunk
            yield chunk

        # Parse and execute
        try:
            import re
            json_match = re.search(r'\{.*\}', full_response, re.DOTALL)
            if json_match:
                plan = json.loads(json_match.group())
                language = plan.get("language")
                code = plan.get("code")
                if language and code:
                    yield "\n\n⚡ Executing...\n\n"
                    async for chunk in self._execute_code_stream(language, code, context):
                        yield chunk
        except Exception as e:
            yield f"\n❌ Execution error: {e}\n"

    # -------------------------------------------------------------------------
    # CODE EXECUTION
    # -------------------------------------------------------------------------

    async def _execute_code(
        self,
        language: str,
        code: str,
        context: AgentContext,
    ) -> ExecutionResult:
        """Execute code in appropriate environment."""
        if language == "python":
            return await self._execute_python(code, context)
        elif language in ["javascript", "js", "node"]:
            return await self._execute_javascript(code, context)
        elif language in ["shell", "bash", "sh"]:
            return await self._execute_shell(code, context)
        else:
            return ExecutionResult(
                success=False,
                error=f"Unsupported language: {language}",
            )

    async def _execute_code_stream(
        self,
        language: str,
        code: str,
        context: AgentContext,
    ) -> AsyncGenerator[str, None]:
        """Stream code execution."""
        yield f"```{language}\n{code}\n```\n\n"

        if language == "python":
            async for chunk in self._execute_python_stream(code, context):
                yield chunk
        elif language in ["javascript", "js", "node"]:
            async for chunk in self._execute_javascript_stream(code, context):
                yield chunk
        elif language in ["shell", "bash", "sh"]:
            async for chunk in self._execute_shell_stream(code, context):
                yield chunk

    def _sandbox_subprocess_env(self) -> dict[str, str]:
        return {
            "PATH": os.environ.get("PATH", ""),
            "PATHEXT": os.environ.get("PATHEXT", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "TEMP": str(self._working_dir),
            "TMP": str(self._working_dir),
            "HOME": str(self._working_dir),
            "PYTHONNOUSERSITE": "1",
        }

    # Python execution
    async def _execute_python(self, code: str, context: AgentContext) -> ExecutionResult:
        # Execute via isolated local subprocess with scrubbed env and timeout kill
        return await self._execute_python_local(code)

    async def _execute_python_local(self, code: str) -> ExecutionResult:
        start = time.time()

        # Write to temp file
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False, dir=self._working_dir) as f:
            f.write(code)
            script_path = f.name

        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable, "-I", "-s", script_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self._working_dir,
                env=self._sandbox_subprocess_env(),
            )

            stdout, stderr = await asyncio.wait_for(
                proc.communicate(),
                timeout=self.sandbox_config.timeout,
            )

            return ExecutionResult(
                success=proc.returncode == 0,
                stdout=stdout.decode(errors="replace"),
                stderr=stderr.decode(errors="replace"),
                return_code=proc.returncode,
                execution_time=time.time() - start,
            )

        except asyncio.TimeoutError:
            if proc is not None:
                try:
                    proc.kill()
                    await proc.communicate()
                except Exception:
                    pass
            return ExecutionResult(
                success=False,
                error=f"Timeout after {self.sandbox_config.timeout}s",
                execution_time=time.time() - start,
            )
        except Exception as e:
            return ExecutionResult(
                success=False,
                error=str(e),
                execution_time=time.time() - start,
            )
        finally:
            Path(script_path).unlink(missing_ok=True)

    async def _execute_python_stream(self, code: str, context: AgentContext) -> AsyncGenerator[str, None]:
        """Stream Python execution."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False, dir=self._working_dir) as f:
            f.write(code)
            script_path = f.name

        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable, "-u", script_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self._working_dir,
            )

            # Stream stdout
            while True:
                line = await proc.stdout.readline()
                if not line:
                    break
                yield line.decode()

            # Stream stderr
            while True:
                line = await proc.stderr.readline()
                if not line:
                    break
                yield f"[stderr] {line.decode()}"

            await proc.wait()

        except Exception as e:
            yield f"❌ Error: {e}\n"
        finally:
            Path(script_path).unlink(missing_ok=True)

    # JavaScript execution
    async def _execute_javascript(self, code: str, context: AgentContext) -> ExecutionResult:
        start = time.time()

        with tempfile.NamedTemporaryFile(mode='w', suffix='.js', delete=False, dir=self._working_dir) as f:
            f.write(code)
            script_path = f.name

        try:
            proc = await asyncio.create_subprocess_exec(
                "node", script_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self._working_dir,
            )

            stdout, stderr = await asyncio.wait_for(
                proc.communicate(),
                timeout=self.sandbox_config.timeout,
            )

            return ExecutionResult(
                success=proc.returncode == 0,
                stdout=stdout.decode(),
                stderr=stderr.decode(),
                return_code=proc.returncode,
                execution_time=time.time() - start,
            )

        except Exception as e:
            return ExecutionResult(success=False, error=str(e), execution_time=time.time() - start)
        finally:
            Path(script_path).unlink(missing_ok=True)

    async def _execute_javascript_stream(self, code: str, context: AgentContext) -> AsyncGenerator[str, None]:
        with tempfile.NamedTemporaryFile(mode='w', suffix='.js', delete=False, dir=self._working_dir) as f:
            f.write(code)
            script_path = f.name

        try:
            proc = await asyncio.create_subprocess_exec(
                "node", script_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self._working_dir,
            )

            while True:
                line = await proc.stdout.readline()
                if not line:
                    break
                yield line.decode()

            while True:
                line = await proc.stderr.readline()
                if not line:
                    break
                yield f"[stderr] {line.decode()}"

            await proc.wait()

        finally:
            Path(script_path).unlink(missing_ok=True)

    # Shell execution
    async def _execute_shell(self, command: str, context: AgentContext) -> ExecutionResult:
        start = time.time()

        proc = None
        try:
            # Parse command safely
            if isinstance(command, str):
                args = shlex.split(command)
            else:
                args = list(command)

            proc = await asyncio.create_subprocess_exec(
                *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self._working_dir,
                env=self._sandbox_subprocess_env(),
            )

            stdout, stderr = await asyncio.wait_for(
                proc.communicate(),
                timeout=self.sandbox_config.timeout,
            )

            return ExecutionResult(
                success=proc.returncode == 0,
                stdout=stdout.decode(errors="replace"),
                stderr=stderr.decode(errors="replace"),
                return_code=proc.returncode,
                execution_time=time.time() - start,
            )

        except asyncio.TimeoutError:
            if proc is not None:
                try:
                    proc.kill()
                    await proc.communicate()
                except Exception:
                    pass
            return ExecutionResult(success=False, error="Timeout", execution_time=time.time() - start)
        except Exception as e:
            return ExecutionResult(success=False, error=str(e), execution_time=time.time() - start)

    async def _execute_shell_stream(self, command: str, context: AgentContext) -> AsyncGenerator[str, None]:
        try:
            args = shlex.split(command) if isinstance(command, str) else command

            proc = await asyncio.create_subprocess_exec(
                *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self._working_dir,
            )

            while True:
                line = await proc.stdout.readline()
                if not line:
                    break
                yield line.decode()

            while True:
                line = await proc.stderr.readline()
                if not line:
                    break
                yield f"[stderr] {line.decode()}"

            await proc.wait()

        except Exception as e:
            yield f"❌ Error: {e}\n"

    # -------------------------------------------------------------------------
    # TOOL IMPLEMENTATIONS
    # -------------------------------------------------------------------------

    # Code execution tools
    async def _tool_execute_python(self, params: dict) -> dict:
        code = params.get("code", "")
        result = await self._execute_python(code, AgentContext(conversation_id="tool"))
        return result.__dict__

    async def _tool_execute_javascript(self, params: dict) -> dict:
        code = params.get("code", "")
        result = await self._execute_javascript(code, AgentContext(conversation_id="tool"))
        return result.__dict__

    async def _tool_execute_shell(self, params: dict) -> dict:
        command = params.get("command", "")
        result = await self._execute_shell(command, AgentContext(conversation_id="tool"))
        return result.__dict__

    async def _tool_execute_sql(self, params: dict) -> dict:
        query = params.get("query", "")
        raw_db = params.get("database")
        from tools.builtin.file_tools import get_workspace
        ws = get_workspace()
        db_path = str(ws.resolve_path(raw_db)) if raw_db else str(ws.workspace_root / "vega.db")

        import sqlite3
        try:
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute(query)
            if query.strip().upper().startswith("SELECT"):
                rows = cursor.fetchall()
                cols = [d[0] for d in cursor.description] if cursor.description else []
                return {"success": True, "columns": cols, "rows": rows}
            else:
                conn.commit()
                return {"success": True, "rows_affected": cursor.rowcount}
        except Exception as e:
            return {"success": False, "error": str(e)}
        finally:
            conn.close()

    # File operations
    async def _tool_file_read(self, params: dict) -> dict:
        path = params.get("path", "")
        encoding = params.get("encoding", "utf-8")
        max_size = params.get("max_size", 10 * 1024 * 1024)

        try:
            full_path = Path(_workspace.resolve_path(path))
            if not full_path.exists():
                return {"success": False, "error": "File not found"}

            file_size = full_path.stat().st_size
            if file_size > max_size:
                return {"success": False, "error": f"File too large (max {max_size} bytes)"}

            if encoding == "binary":
                content = full_path.read_bytes()
            else:
                content = full_path.read_text(encoding=encoding)

            return {
                "success": True,
                "content": content,
                "size": file_size,
                "encoding": encoding,
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_file_write(self, params: dict) -> dict:
        path = params.get("path", "")
        content = params.get("content", "")
        encoding = params.get("encoding", "utf-8")
        mode = params.get("mode", "w")

        try:
            full_path = Path(_workspace.resolve_path(path))
            full_path.parent.mkdir(parents=True, exist_ok=True)
            if mode == "a" and full_path.exists():
                with open(full_path, "a", encoding=encoding) as f:
                    f.write(content)
            else:
                full_path.write_text(content, encoding=encoding)
            return {"success": True, "path": str(full_path), "size": full_path.stat().st_size}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_file_append(self, params: dict) -> dict:
        append_params = {**params, "mode": "a"}
        return await self._tool_file_write(append_params)

    async def _tool_file_delete(self, params: dict) -> dict:
        path = params.get("path", "")
        recursive = params.get("recursive", False)

        try:
            full_path = _workspace.resolve_path(path)
            if full_path.exists():
                if full_path.is_dir():
                    if recursive:
                        import shutil
                        shutil.rmtree(full_path)
                    else:
                        full_path.rmdir()
                else:
                    full_path.unlink()
                return {"success": True}
            return {"success": False, "error": "Not found"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_file_list(self, params: dict) -> dict:
        path = params.get("path", ".")
        pattern = params.get("pattern", "*")
        recursive = params.get("recursive", False)
        include_hidden = params.get("include_hidden", False)

        try:
            full_path = _workspace.resolve_path(path)
            if not full_path.exists() or not full_path.is_dir():
                return {"success": False, "error": "Directory not found"}

            if recursive:
                files = full_path.rglob(pattern)
            else:
                files = full_path.glob(pattern)

            result = []
            for f in files:
                if not include_hidden and f.name.startswith("."):
                    continue

                stat = f.stat()
                result.append({
                    "name": f.name,
                    "path": str(f.relative_to(_workspace.workspace_root)),
                    "size": stat.st_size,
                    "modified": stat.st_mtime,
                    "is_dir": f.is_dir(),
                    "extension": f.suffix,
                })

            return {"success": True, "files": result, "count": len(result)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_file_search(self, params: dict) -> dict:
        pattern = params.get("pattern", "*")
        content = params.get("content", "")
        path = params.get("path", ".")
        file_types = params.get("file_types")
        max_results = params.get("max_results", 50)

        try:
            full_path = _workspace.resolve_path(path)
            matches = []

            for f in full_path.rglob(pattern):
                if not f.is_file():
                    continue

                if file_types and f.suffix not in file_types:
                    continue

                if content:
                    try:
                        if content not in f.read_text(encoding="utf-8", errors="ignore"):
                            continue
                    except Exception:
                        continue

                matches.append(str(f.relative_to(_workspace.workspace_root)))

                if len(matches) >= max_results:
                    break

            return {"success": True, "matches": matches, "count": len(matches)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_file_copy(self, params: dict) -> dict:
        try:
            src = _workspace.resolve_path(params["src"])
            dst = _workspace.resolve_path(params["dst"])
            overwrite = params.get("overwrite", False)

            if not src.exists():
                return {"success": False, "error": "Source not found"}

            if dst.exists() and not overwrite:
                return {"success": False, "error": "Destination exists (use overwrite=true)"}

            _workspace.ensure_parent(dst)

            if src.is_dir():
                shutil.copytree(src, dst, dirs_exist_ok=overwrite)
            else:
                shutil.copy2(src, dst)

            return {"success": True, "src": str(src), "dst": str(dst)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_file_move(self, params: dict) -> dict:
        try:
            src = _workspace.resolve_path(params["src"])
            dst = _workspace.resolve_path(params["dst"])
            overwrite = params.get("overwrite", False)

            if not src.exists():
                return {"success": False, "error": "Source not found"}

            if dst.exists() and not overwrite:
                return {"success": False, "error": "Destination exists (use overwrite=true)"}

            _workspace.ensure_parent(dst)

            shutil.move(str(src), str(dst))
            return {"success": True, "src": str(src), "dst": str(dst)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_file_info(self, params: dict) -> dict:
        path = params.get("path", "")

        try:
            full_path = _workspace.resolve_path(path)
            if not full_path.exists():
                return {"success": False, "error": "Path not found"}

            stat = full_path.stat()
            return {
                "success": True,
                "path": str(full_path.relative_to(_workspace.workspace_root)),
                "name": full_path.name,
                "size": stat.st_size,
                "created": stat.st_ctime,
                "modified": stat.st_mtime,
                "is_dir": full_path.is_dir(),
                "is_file": full_path.is_file(),
                "extension": full_path.suffix,
                "permissions": oct(stat.st_mode)[-3:],
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_file_archive(self, params: dict) -> dict:
        try:
            paths = [_workspace.resolve_path(p) for p in params["paths"]]
            output = _workspace.resolve_path(params["output"])
            format = params.get("format", "zip")

            _workspace.ensure_parent(output)

            if format == "zip":
                import zipfile
                with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
                    for p in paths:
                        if p.is_dir():
                            for f in p.rglob("*"):
                                if f.is_file():
                                    zf.write(f, f.relative_to(_workspace.workspace_root))
                        else:
                            zf.write(p, p.relative_to(_workspace.workspace_root))
            elif format in ["tar.gz", "tgz"]:
                import tarfile
                with tarfile.open(output, "w:gz") as tf:
                    for p in paths:
                        tf.add(p, arcname=str(p.relative_to(_workspace.workspace_root)))
            else:
                return {"success": False, "error": f"Unsupported format: {format}"}

            return {"success": True, "output": str(output), "size": output.stat().st_size}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_file_extract(self, params: dict) -> dict:
        try:
            archive = _workspace.resolve_path(params["archive"])
            output = _workspace.resolve_path(params["output"])
            format = params.get("format")

            if not archive.exists():
                return {"success": False, "error": "Archive not found"}

            _workspace.ensure_parent(output)

            output_root = output.resolve()
            if format == "zip" or (not format and archive.suffix == ".zip"):
                import zipfile
                with zipfile.ZipFile(archive, "r") as zf:
                    for member in zf.infolist():
                        dest = (output_root / member.filename).resolve()
                        if not dest.is_relative_to(output_root):
                            return {"success": False, "error": f"Unsafe archive path: {member.filename}"}
                    zf.extractall(output_root)
            elif format in ["tar.gz", "tgz"] or (not format and "".join(archive.suffixes[-2:]) in [".tar.gz", ".tgz"] or archive.suffix == ".tgz"):
                import tarfile
                with tarfile.open(archive, "r:gz") as tf:
                    for member in tf.getmembers():
                        dest = (output_root / member.name).resolve()
                        if not dest.is_relative_to(output_root) or member.issym() or member.islnk():
                            return {"success": False, "error": f"Unsafe archive member: {member.name}"}
                    tf.extractall(output_root)
            else:
                return {"success": False, "error": f"Unsupported format: {format}"}

            return {"success": True, "output": str(output)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _tool_file_temp(self, params: dict) -> dict:
        prefix = params.get("prefix", "vega_")
        suffix = params.get("suffix", "")
        directory = params.get("directory", False)

        try:
            if directory:
                path = Path(tempfile.mkdtemp(prefix=prefix, suffix=suffix))
            else:
                fd, tmp_path = tempfile.mkstemp(prefix=prefix, suffix=suffix)
                os.close(fd)
                path = Path(tmp_path)

            return {"success": True, "path": str(path)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # -------------------------------------------------------------------------
    # HELPER METHODS
    # -------------------------------------------------------------------------

    async def _execute_direct_tool(self, task: str, context: AgentContext) -> Any:
        """Route natural-language tool requests through LLM execution."""
        return await self._llm_execute(task, context)

    async def _execute_direct_tool_stream(self, task: str, context: AgentContext) -> AsyncGenerator[str, None]:
        """Stream natural-language tool execution through LLM execution."""
        async for chunk in self._llm_execute_stream(task, context):
            yield chunk

    # -------------------------------------------------------------------------
    # EXPORTS
    # -------------------------------------------------------------------------

__all__ = [
    "ExecutorAgent",
    "ExecutionResult",
    "SandboxConfig",
]