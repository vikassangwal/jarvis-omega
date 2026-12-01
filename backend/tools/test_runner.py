"""
JARVIS OMEGA - Test Runner
Runs tests (pytest, jest, etc.) and parses results for self-correction
"""

import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


@dataclass
class TestResult:
    """Result of a test run"""
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    errors: int = 0
    duration: float = 0.0
    test_cases: list[dict] = field(default_factory=list)
    output: str = ""
    error_output: str = ""
    exit_code: int = 0

    @property
    def total(self) -> int:
        return self.passed + self.failed + self.skipped + self.errors

    @property
    def success_rate(self) -> float:
        if self.total == 0:
            return 0.0
        return self.passed / self.total

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "failed": self.failed,
            "skipped": self.skipped,
            "errors": self.errors,
            "duration": self.duration,
            "total": self.total,
            "success_rate": self.success_rate,
            "test_cases": self.test_cases,
            "exit_code": self.exit_code,
        }


@dataclass
class TestFailure:
    """Individual test failure"""
    name: str
    file: str
    line: int
    error_type: str
    message: str
    traceback: str
    code_context: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "file": self.file,
            "line": self.line,
            "error_type": self.error_type,
            "message": self.message,
            "traceback": self.traceback,
            "code_context": self.code_context,
        }


class TestRunner:
    """
    Multi-language test runner with result parsing.
    Supports pytest, jest, go test, cargo test, etc.
    """

    def __init__(self, working_dir: str = "."):
        self.working_dir = Path(working_dir).resolve()

    async def run_pytest(
        self,
        path: Optional[str] = None,
        args: list[str] = None,
        timeout: int = 120,
    ) -> TestResult:
        """Run pytest and parse results"""
        cmd = [sys.executable, "-m", "pytest"]

        report_path = Path(tempfile.gettempdir()) / f"pytest_report_{os.getpid()}.json"
        if args:
            cmd.extend(args)
        else:
            cmd.extend(["-v", "--tb=short", "--json-report", f"--json-report-file={report_path}"])

        if path:
            cmd.append(path)

        # Run pytest
        start = asyncio.get_event_loop().time()
        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=self.working_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            return TestResult(
                passed=0, failed=0, errors=1, duration=timeout,
                error_output=f"Test timeout after {timeout}s", exit_code=-1
            )
        except Exception as e:
            return TestResult(
                passed=0, failed=0, errors=1, duration=0,
                error_output=str(e), exit_code=-1
            )

        duration = asyncio.get_event_loop().time() - start
        output = stdout.decode("utf-8", errors="replace")
        error_output = stderr.decode("utf-8", errors="replace")

        # Try to parse JSON report
        test_cases = []
        passed = failed = skipped = errors = 0

        if report_path.exists():
            try:
                with open(report_path) as f:
                    report = json.load(f)

                for test in report.get("tests", []):
                    outcome = test.get("outcome", "unknown")
                    test_case = {
                        "name": test.get("nodeid", ""),
                        "file": test.get("file", ""),
                        "line": test.get("line", 0),
                        "outcome": outcome,
                        "duration": test.get("duration", 0),
                    }

                    if outcome == "passed":
                        passed += 1
                    elif outcome == "failed":
                        failed += 1
                        test_case["message"] = test.get("call", {}).get("longrepr", "")
                    elif outcome == "skipped":
                        skipped += 1
                    elif outcome == "error":
                        errors += 1

                    test_cases.append(test_case)
            except Exception:
                # Fallback to output parsing
                test_cases = self._parse_pytest_output(output)
                passed, failed, skipped, errors = self._count_outcomes(test_cases)
        else:
            # Parse output directly
            test_cases = self._parse_pytest_output(output)
            passed, failed, skipped, errors = self._count_outcomes(test_cases)

        return TestResult(
            passed=passed,
            failed=failed,
            skipped=skipped,
            errors=errors,
            duration=duration,
            test_cases=test_cases,
            output=output,
            error_output=error_output,
            exit_code=process.returncode if 'process' in locals() else -1,
        )

    def _parse_pytest_output(self, output: str) -> list[dict]:
        """Parse pytest text output"""
        test_cases = []
        lines = output.splitlines()

        for line in lines:
            # Match: test_file.py::test_name PASSED/FAILED/ERROR
            match = re.match(r"(.+?)::(.+?)\s+(PASSED|FAILED|ERROR|SKIPPED)", line)
            if match:
                file_path, test_name, outcome = match.groups()
                test_cases.append({
                    "name": test_name,
                    "file": file_path,
                    "line": 0,
                    "outcome": outcome.lower(),
                })

            # Match: FAILED test_file.py::test_name - error message
            match = re.match(r"FAILED\s+(.+?)::(.+?)\s+-\s+(.+)", line)
            if match:
                file_path, test_name, message = match.groups()
                for tc in test_cases:
                    if tc["name"] == test_name and tc["file"] == file_path:
                        tc["message"] = message
                        break

        return test_cases

    def _count_outcomes(self, test_cases: list[dict]) -> tuple:
        passed = failed = skipped = errors = 0
        for tc in test_cases:
            outcome = tc.get("outcome", "").lower()
            if outcome == "passed":
                passed += 1
            elif outcome == "failed":
                failed += 1
            elif outcome == "skipped":
                skipped += 1
            elif outcome == "error":
                errors += 1
        return passed, failed, skipped, errors

    async def run_jest(
        self,
        path: Optional[str] = None,
        args: list[str] = None,
        timeout: int = 120,
    ) -> TestResult:
        """Run jest and parse results"""
        cmd = ["npx", "jest"]

        report_path = Path(tempfile.gettempdir()) / f"jest_report_{os.getpid()}.json"
        if args:
            cmd.extend(args)
        else:
            cmd.extend(["--json", f"--outputFile={report_path}"])

        if path:
            cmd.append(path)

        start = asyncio.get_event_loop().time()
        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=self.working_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            return TestResult(
                passed=0, failed=0, errors=1, duration=timeout,
                error_output=f"Test timeout after {timeout}s", exit_code=-1
            )

        duration = asyncio.get_event_loop().time() - start
        output = stdout.decode("utf-8", errors="replace")
        error_output = stderr.decode("utf-8", errors="replace")

        # Parse JSON report
        test_cases = []
        passed = failed = skipped = errors = 0

        if report_path.exists():
            try:
                with open(report_path) as f:
                    report = json.load(f)

                for suite in report.get("testResults", []):
                    for test in suite.get("assertionResults", []):
                        outcome = test.get("status", "unknown")
                        test_cases.append({
                            "name": test.get("fullName", ""),
                            "file": suite.get("name", ""),
                            "line": 0,
                            "outcome": outcome,
                            "duration": test.get("duration", 0),
                        })

                        if outcome == "passed":
                            passed += 1
                        elif outcome == "failed":
                            failed += 1
                            test_cases[-1]["message"] = test.get("failureMessages", [""])[0]
                        elif outcome == "skipped":
                            skipped += 1
            except Exception:
                pass

        return TestResult(
            passed=passed,
            failed=failed,
            skipped=skipped,
            errors=errors,
            duration=duration,
            test_cases=test_cases,
            output=output,
            error_output=error_output,
            exit_code=process.returncode,
        )

    async def run_go_test(
        self,
        path: Optional[str] = None,
        args: list[str] = None,
        timeout: int = 120,
    ) -> TestResult:
        """Run go test and parse results"""
        cmd = ["go", "test", "-v", "-json"]

        if args:
            cmd.extend(args)
        if path:
            cmd.append(path)

        start = asyncio.get_event_loop().time()
        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=self.working_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            return TestResult(
                passed=0, failed=0, errors=1, duration=timeout,
                error_output=f"Test timeout after {timeout}s", exit_code=-1
            )

        duration = asyncio.get_event_loop().time() - start
        output = stdout.decode("utf-8", errors="replace")

        # Parse JSON output
        test_cases = []
        passed = failed = skipped = errors = 0

        for line in output.splitlines():
            try:
                event = json.loads(line)
                if event.get("Action") in ("pass", "fail", "skip"):
                    test_cases.append({
                        "name": event.get("Test", ""),
                        "file": event.get("Package", ""),
                        "line": 0,
                        "outcome": event["Action"],
                        "duration": event.get("Elapsed", 0),
                    })
                    if event["Action"] == "pass":
                        passed += 1
                    elif event["Action"] == "fail":
                        failed += 1
                    elif event["Action"] == "skip":
                        skipped += 1
            except json.JSONDecodeError:
                continue

        return TestResult(
            passed=passed,
            failed=failed,
            skipped=skipped,
            errors=errors,
            duration=duration,
            test_cases=test_cases,
            output=output,
            error_output=stderr.decode("utf-8", errors="replace"),
            exit_code=process.returncode,
        )

    async def run_cargo_test(
        self,
        path: Optional[str] = None,
        args: list[str] = None,
        timeout: int = 300,
    ) -> TestResult:
        """Run cargo test and parse results"""
        cmd = ["cargo", "test", "--", "--format=json"]

        if args:
            cmd.extend(args)

        start = asyncio.get_event_loop().time()
        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=self.working_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            return TestResult(
                passed=0, failed=0, errors=1, duration=timeout,
                error_output=f"Test timeout after {timeout}s", exit_code=-1
            )

        duration = asyncio.get_event_loop().time() - start
        output = stdout.decode("utf-8", errors="replace")

        # Parse JSON output
        test_cases = []
        passed = failed = skipped = errors = 0

        for line in output.splitlines():
            try:
                event = json.loads(line)
                if event.get("type") == "test":
                    test_cases.append({
                        "name": event.get("name", ""),
                        "file": "",
                        "line": 0,
                        "outcome": "passed" if event.get("event") == "ok" else "failed",
                        "duration": 0,
                    })
                    if event.get("event") == "ok":
                        passed += 1
                    else:
                        failed += 1
            except json.JSONDecodeError:
                continue

        return TestResult(
            passed=passed,
            failed=failed,
            skipped=skipped,
            errors=errors,
            duration=duration,
            test_cases=test_cases,
            output=output,
            error_output=stderr.decode("utf-8", errors="replace"),
            exit_code=process.returncode,
        )

    async def run_tests(
        self,
        language: str = "python",
        path: Optional[str] = None,
        **kwargs,
    ) -> TestResult:
        """Run tests for specified language"""
        runners = {
            "python": self.run_pytest,
            "javascript": self.run_jest,
            "typescript": self.run_jest,
            "go": self.run_go_test,
            "rust": self.run_cargo_test,
        }

        runner = runners.get(language)
        if not runner:
            return TestResult(
                passed=0, failed=0, errors=1, duration=0,
                error_output=f"No test runner for language: {language}", exit_code=-1
            )

        return await runner(path, **kwargs)

    def extract_failures(self, result: TestResult) -> list[TestFailure]:
        """Extract detailed failure information"""
        failures = []

        for tc in result.test_cases:
            if tc.get("outcome", "").lower() in ("failed", "error"):
                failures.append(TestFailure(
                    name=tc.get("name", ""),
                    file=tc.get("file", ""),
                    line=tc.get("line", 0),
                    error_type=tc.get("outcome", "failed"),
                    message=tc.get("message", ""),
                    traceback=tc.get("traceback", ""),
                ))

        return failures


# Global test runner
_test_runner: Optional[TestRunner] = None


def get_test_runner(working_dir: str = ".") -> TestRunner:
    """Get or create global test runner"""
    global _test_runner
    if _test_runner is None:
        _test_runner = TestRunner(working_dir)
    return _test_runner


async def run_tests(
    language: str = "python",
    path: Optional[str] = None,
    working_dir: str = ".",
    **kwargs,
) -> TestResult:
    """Convenience function to run tests"""
    runner = get_test_runner(working_dir)
    return await runner.run_tests(language, path, **kwargs)


async def run_pytest(
    path: Optional[str] = None,
    working_dir: str = ".",
    **kwargs,
) -> TestResult:
    """Run pytest"""
    runner = get_test_runner(working_dir)
    return await runner.run_pytest(path, **kwargs)


async def run_jest(
    path: Optional[str] = None,
    working_dir: str = ".",
    **kwargs,
) -> TestResult:
    """Run jest"""
    runner = get_test_runner(working_dir)
    return await runner.run_jest(path, **kwargs)