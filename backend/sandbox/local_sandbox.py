"""
Local Sandbox (Development Only)
================================
UNSAFE - Executes code directly on host. Use only for development!
"""

import asyncio
import time
import subprocess
import sys
import os
import tempfile
from typing import Optional

from backend.sandbox.base import SandboxClient, SandboxConfig, SandboxResult


class LocalSandboxClient(SandboxClient):
    """Local process execution - UNSAFE FOR PRODUCTION"""

    def __init__(self, config: SandboxConfig):
        super().__init__(config)
        print("WARNING: Using LOCAL sandbox - UNSAFE FOR PRODUCTION!")

    async def execute(
        self,
        language: str,
        code: str,
        timeout: Optional[int] = None,
        workdir: Optional[str] = None,
    ) -> SandboxResult:
        """Execute code locally (UNSAFE)"""
        start_time = time.time()
        timeout = timeout or self.config.timeout
        workdir = workdir or self.config.workdir

        # Create temp file for code
        if language == "python":
            suffix = ".py"
            cmd = [sys.executable, "-c", code]
        elif language == "shell":
            suffix = ".sh"
            cmd = ["bash", "-c", code]
        elif language == "node":
            suffix = ".js"
            cmd = ["node", "-e", code]
        else:
            suffix = ".txt"
            cmd = ["sh", "-c", code]

        # Write code to temp file for debugging
        with tempfile.NamedTemporaryFile(mode='w', suffix=suffix, delete=False, dir=workdir) as f:
            f.write(code)
            temp_file = f.name

        try:
            # Run with timeout
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=workdir,
            )

            try:
                stdout, stderr = await asyncio.wait_for(
                    process.communicate(),
                    timeout=timeout
                )
                exit_code = process.returncode
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                duration = (time.time() - start_time) * 1000
                return SandboxResult(
                    output="",
                    error=f"Execution timed out after {timeout}s",
                    exit_code=-1,
                    duration_ms=duration,
                    timed_out=True,
                )

            duration = (time.time() - start_time) * 1000

            return SandboxResult(
                output=stdout.decode("utf-8", errors="replace"),
                error=stderr.decode("utf-8", errors="replace"),
                exit_code=exit_code,
                duration_ms=duration,
            )

        except Exception as e:
            return SandboxResult(
                output="",
                error=f"Execution failed: {e}",
                exit_code=-1,
                duration_ms=(time.time() - start_time) * 1000,
            )
        finally:
            # Cleanup temp file
            try:
                os.unlink(temp_file)
            except Exception:
                pass

    async def create_session(self, session_id: str) -> bool:
        """Local sessions not supported"""
        return False

    async def close_session(self, session_id: str) -> bool:
        """Local sessions not supported"""
        return False

    async def health_check(self) -> bool:
        """Always healthy"""
        return True

    async def close(self):
        """Nothing to close"""
        pass