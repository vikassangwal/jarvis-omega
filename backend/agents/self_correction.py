"""
JARVIS OMEGA - Self-Correction Loop
Run → Test → Fail → Analyze → Fix → Retry (max 3 iterations)
"""

import asyncio
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, Callable

try:
    from ..tools.test_runner import TestRunner, TestResult, get_test_runner
    from ..tools.error_analyzer import ErrorAnalyzer, ErrorAnalysis, FixSuggestion, get_error_analyzer
    from ..sandbox import get_sandbox, SandboxConfig
    from ..sandbox.models import Language
    from ..llm import get_llm_client, LLMConfig, Message, MessageRole
except ImportError:
    from tools.test_runner import TestRunner, TestResult, get_test_runner
    from tools.error_analyzer import ErrorAnalyzer, ErrorAnalysis, FixSuggestion, get_error_analyzer
    from sandbox import get_sandbox, SandboxConfig
    from sandbox.models import Language
    from llm import get_llm_client, LLMConfig, Message, MessageRole


@dataclass
class CorrectionAttempt:
    """Single correction attempt"""
    iteration: int
    code: str
    test_result: TestResult
    error_analysis: Optional[ErrorAnalysis] = None
    fixes_applied: list[str] = field(default_factory=list)
    timestamp: datetime = field(default_factory=datetime.now)
    success: bool = False


@dataclass
class SelfCorrectionResult:
    """Result of self-correction loop"""
    success: bool
    final_code: str
    attempts: list[CorrectionAttempt]
    total_iterations: int
    total_duration: float
    final_test_result: Optional[TestResult] = None
    error_summary: str = ""

    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "final_code": self.final_code,
            "attempts": [
                {
                    "iteration": a.iteration,
                    "success": a.success,
                    "test_result": a.test_result.to_dict() if a.test_result else None,
                    "fixes_applied": a.fixes_applied,
                    "timestamp": a.timestamp.isoformat(),
                }
                for a in self.attempts
            ],
            "total_iterations": self.total_iterations,
            "total_duration": self.total_duration,
            "final_test_result": self.final_test_result.to_dict() if self.final_test_result else None,
            "error_summary": self.error_summary,
        }


class SelfCorrectionLoop:
    """
    Autonomous self-correction loop:
    1. Execute code
    2. Run tests
    3. If failed: analyze errors
    4. Generate fixes
    5. Apply fixes
    6. Retry (max 3 iterations)
    """

    def __init__(
        self,
        max_iterations: int = 3,
        test_language: str = "python",
        working_dir: str = ".",
        sandbox_config: Optional[SandboxConfig] = None,
        llm_config: Optional[LLMConfig] = None,
    ):
        self.max_iterations = max_iterations
        self.test_language = test_language
        self.working_dir = Path(working_dir).resolve()
        self.sandbox_config = sandbox_config
        self.llm_config = llm_config

        self._test_runner = get_test_runner(str(self.working_dir))
        self._error_analyzer = get_error_analyzer()
        self._sandbox = None
        self._llm_client = None

    async def _get_sandbox(self):
        if self._sandbox is None:
            self._sandbox = get_sandbox(config=self.sandbox_config)
        return self._sandbox

    async def _get_llm(self):
        if self._llm_client is None:
            self._llm_client = get_llm_client(config=self.llm_config)
        return self._llm_client

    async def correct_code(
        self,
        code: str,
        test_path: Optional[str] = None,
        test_args: list[str] = None,
        context_files: dict[str, str] = None,
        custom_test_runner: Optional[Callable] = None,
    ) -> SelfCorrectionResult:
        """
        Run self-correction loop on code.

        Args:
            code: Code to test and fix
            test_path: Path to test file/directory
            test_args: Additional test runner arguments
            context_files: Additional files needed for execution
            custom_test_runner: Custom async function to run tests

        Returns:
            SelfCorrectionResult with final code and attempt history
        """
        start_time = asyncio.get_event_loop().time()
        attempts = []
        current_code = code

        for iteration in range(1, self.max_iterations + 1):
            # Step 1: Execute code in sandbox (if needed)
            if iteration == 1 and context_files:
                # Write context files
                await self._write_context_files(context_files)

            # Step 2: Run tests
            if custom_test_runner:
                test_result = await custom_test_runner(current_code)
            else:
                test_result = await self._test_runner.run_tests(
                    language=self.test_language,
                    path=test_path,
                    args=test_args,
                )

            # Check success
            if test_result.failed == 0 and test_result.errors == 0:
                duration = asyncio.get_event_loop().time() - start_time
                return SelfCorrectionResult(
                    success=True,
                    final_code=current_code,
                    attempts=attempts,
                    total_iterations=iteration,
                    total_duration=duration,
                    final_test_result=test_result,
                    error_summary="All tests passed",
                )

            # Step 3: Analyze failures
            failures = self._test_runner.extract_failures(test_result)
            if not failures:
                # No specific failures but tests failed
                break

            # Analyze first failure (or all)
            error_outputs = []
            for failure in failures[:3]:  # Analyze top 3 failures
                error_outputs.append(f"{failure.error_type}: {failure.message}\n{failure.traceback}")

            combined_error = "\n---\n".join(error_outputs)
            code_context = self._get_code_context(current_code, failures[0].line if failures else 0)

            error_analysis = await asyncio.get_event_loop().run_in_executor(
                None,
                self._error_analyzer.analyze,
                combined_error,
                code_context,
                test_path or "",
            )

            # Step 4: Generate fixes using LLM
            fixes = await self._generate_fixes_with_llm(
                current_code, error_analysis, failures, context_files
            )

            if not fixes:
                # No fixes generated
                break

            # Step 5: Apply fixes
            new_code = await self._apply_fixes(current_code, fixes)
            if new_code == current_code:
                # No changes made
                break

            # Record attempt
            attempts.append(CorrectionAttempt(
                iteration=iteration,
                code=current_code,
                test_result=test_result,
                error_analysis=error_analysis,
                fixes_applied=[f.description for f in fixes],
            ))

            current_code = new_code

        # All iterations exhausted
        duration = asyncio.get_event_loop().time() - start_time
        return SelfCorrectionResult(
            success=False,
            final_code=current_code,
            attempts=attempts,
            total_iterations=len(attempts),
            total_duration=duration,
            final_test_result=test_result,
            error_summary=f"Failed after {len(attempts)} iterations: {error_analysis.root_cause if attempts else 'Unknown error'}",
        )

    async def _write_context_files(self, context_files: dict[str, str]):
        """Write context files to working directory"""
        for file_path, content in context_files.items():
            full_path = self.working_dir / file_path
            full_path.parent.mkdir(parents=True, exist_ok=True)
            full_path.write_text(content)

    def _get_code_context(self, code: str, line_number: int, context_lines: int = 10) -> str:
        """Get code context around line number"""
        lines = code.splitlines()
        if line_number <= 0 or line_number > len(lines):
            return code[:500]  # Return beginning if line not found

        start = max(0, line_number - context_lines - 1)
        end = min(len(lines), line_number + context_lines)
        return "\n".join(lines[start:end])

    async def _generate_fixes_with_llm(
        self,
        code: str,
        error_analysis: ErrorAnalysis,
        failures: list,
        context_files: dict[str, str] = None,
    ) -> list[FixSuggestion]:
        """Use LLM to generate specific code fixes"""
        llm = await self._get_llm()

        # Build prompt
        context = ""
        if context_files:
            for fname, fcontent in context_files.items():
                context += f"\n--- {fname} ---\n{fcontent}\n"

        prompt = f"""You are an expert code fixer. Analyze the error and generate specific fixes.

CODE TO FIX:
```python
{code}
```

ERROR ANALYSIS:
- Type: {error_analysis.error_type}
- Category: {error_analysis.category}
- Root Cause: {error_analysis.root_cause}
- Line: {error_analysis.line_number}

ERROR DETAILS:
{error_analysis.code_context}

FAILURES:
{chr(10).join([f"- {f.name}: {f.message}" for f in failures[:3]])}

CONTEXT FILES:
{context}

Generate specific fixes as a JSON array with:
- description: What the fix does
- file_path: File to modify
- line_start: Start line (1-indexed)
- line_end: End line (1-indexed)
- old_code: Exact code to replace
- new_code: Fixed code
- fix_type: "replace" | "insert" | "delete"
- confidence: 0-1

Return ONLY valid JSON array."""

        try:
            messages = [
                Message.system("You are an expert Python developer who fixes code based on errors."),
                Message.user(prompt),
            ]

            response = await llm.complete(messages, config=LLMConfig(temperature=0.1, max_tokens=2000))

            # Parse JSON response
            import json
            fixes_data = json.loads(response.content)

            suggestions = []
            for fix_data in fixes_data:
                suggestions.append(FixSuggestion(
                    description=fix_data.get("description", ""),
                    file_path=fix_data.get("file_path", ""),
                    line_start=fix_data.get("line_start", 0),
                    line_end=fix_data.get("line_end", 0),
                    old_code=fix_data.get("old_code", ""),
                    new_code=fix_data.get("new_code", ""),
                    fix_type=fix_data.get("fix_type", "replace"),
                    confidence=fix_data.get("confidence", 0.5),
                ))

            return suggestions

        except Exception as e:
            # Fallback to error analyzer suggestions
            return self._error_analyzer.suggest_fix_for_failure(
                {"message": error_analysis.root_cause, "file": "", "traceback": ""},
                error_analysis.code_context,
            )

    async def _apply_fixes(self, code: str, fixes: list[FixSuggestion]) -> str:
        """Apply fixes to code"""
        lines = code.splitlines()

        # Sort fixes by line number (reverse to avoid shifting)
        fixes = sorted(fixes, key=lambda f: f.line_start, reverse=True)

        for fix in fixes:
            if fix.confidence < 0.3:
                continue  # Skip low confidence fixes

            start = fix.line_start - 1  # Convert to 0-indexed
            end = fix.line_end  # Exclusive end

            if fix.fix_type == "replace":
                if 0 <= start < len(lines):
                    # Verify old code matches
                    old_lines = lines[start:end]
                    old_code = "\n".join(old_lines)
                    if fix.old_code.strip() in old_code or not fix.old_code.strip():
                        lines[start:end] = fix.new_code.splitlines()
            elif fix.fix_type == "insert":
                if 0 <= start <= len(lines):
                    lines.insert(start, fix.new_code)
            elif fix.fix_type == "delete":
                if 0 <= start < end <= len(lines):
                    del lines[start:end]

        return "\n".join(lines)

    async def correct_file(
        self,
        file_path: str,
        test_path: Optional[str] = None,
        **kwargs,
    ) -> SelfCorrectionResult:
        """Correct code in a file"""
        full_path = self.working_dir / file_path
        code = full_path.read_text()

        result = await self.correct_code(code, test_path, **kwargs)

        if result.success:
            # Write fixed code back
            full_path.write_text(result.final_code)

        return result


# Convenience functions

async def self_correct(
    code: str,
    test_path: Optional[str] = None,
    max_iterations: int = 3,
    language: str = "python",
    working_dir: str = ".",
    **kwargs,
) -> SelfCorrectionResult:
    """Run self-correction on code"""
    loop = SelfCorrectionLoop(
        max_iterations=max_iterations,
        test_language=language,
        working_dir=working_dir,
    )
    return await loop.correct_code(code, test_path, **kwargs)


async def self_correct_file(
    file_path: str,
    test_path: Optional[str] = None,
    max_iterations: int = 3,
    language: str = "python",
    working_dir: str = ".",
    **kwargs,
) -> SelfCorrectionResult:
    """Run self-correction on a file"""
    loop = SelfCorrectionLoop(
        max_iterations=max_iterations,
        test_language=language,
        working_dir=working_dir,
    )
    return await loop.correct_file(file_path, test_path, **kwargs)