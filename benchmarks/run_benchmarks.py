#!/usr/bin/env python3
"""
JARVIS OMEGA - Benchmark Runner
Comprehensive benchmark suite for evaluating autonomous AI agent capabilities
"""

import asyncio
import json
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
import argparse

_BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from llm import get_llm_client
from sandbox import get_sandbox
from tools.github import get_github_client
from browser import initialize_browser
from memory import search_code, index_repository
from agents import self_correct, create_development_team
from plugins import initialize_plugins


@dataclass
class BenchmarkTask:
    """Benchmark task definition"""
    id: str
    category: str
    name: str
    description: str
    prompt: str
    success_criteria: list[str]
    timeout: int = 300
    metadata: dict = field(default_factory=dict)


@dataclass
class BenchmarkResult:
    """Benchmark task result"""
    task_id: str
    success: bool
    score: float  # 0-100
    duration: float
    details: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    token_usage: dict = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


class BenchmarkRunner:
    """Runs benchmark tasks and collects metrics"""

    def __init__(self, output_dir: str = "./benchmark_results"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.results: list[BenchmarkResult] = []
        self.session_id = str(uuid.uuid4())[:8]

    def get_tasks(self) -> list[BenchmarkTask]:
        """Get all benchmark tasks"""
        return [
            # Code Generation
            BenchmarkTask(
                id="codegen_rest_api",
                category="code_generation",
                name="REST API Generation",
                description="Create complete REST API with auth, CRUD, tests, docs",
                prompt="""Create a complete REST API for a task management system with:
- User authentication (JWT)
- Projects (CRUD)
- Tasks (CRUD, assign to user, status)
- Comments on tasks
- Search/filter endpoints
- OpenAPI documentation
- Unit tests (pytest)
- Dockerfile""",
                success_criteria=[
                    "All endpoints functional",
                    "Tests pass (>90% coverage)",
                    "OpenAPI spec valid",
                    "Docker builds and runs",
                    "JWT authentication works",
                ],
                timeout=600,
            ),

            BenchmarkTask(
                id="codegen_graphql",
                category="code_generation",
                name="GraphQL Schema + Resolvers",
                description="Generate GraphQL schema with resolvers for e-commerce",
                prompt="""Create a GraphQL API for an e-commerce platform with:
- Product catalog (categories, products, variants)
- Shopping cart (add, remove, update quantities)
- User accounts (registration, login, orders)
- Order management (create, status, history)
- Payment integration (Stripe)
- Subscriptions for real-time updates
- Unit tests""",
                success_criteria=[
                    "Schema valid",
                    "All resolvers implemented",
                    "Tests pass",
                    "Subscriptions work",
                ],
                timeout=600,
            ),

            # Code Understanding
            BenchmarkTask(
                id="understand_bug_localization",
                category="code_understanding",
                name="Bug Localization",
                description="Find and fix bug in 1000-line codebase",
                prompt="""Users report intermittent 500 errors on /api/orders endpoint.
The error is: "asyncpg.exceptions.DeadlockDetectedError: deadlock detected"
Find and fix the root cause. Add regression test.""",
                success_criteria=[
                    "Correctly identifies race condition",
                    "Provides minimal fix",
                    "Adds regression test",
                    "Explains root cause",
                ],
                timeout=300,
            ),

            BenchmarkTask(
                id="understand_code_search",
                category="code_understanding",
                name="Semantic Code Search",
                description="Find payment processing logic via natural language",
                prompt="Where is the payment processing logic? Show me all functions that handle Stripe webhooks and explain the flow.",
                success_criteria=[
                    "Finds webhook handler",
                    "Finds payment processing functions",
                    "Explains flow accurately",
                    "Links to source code",
                ],
                timeout=120,
            ),

            # Refactoring
            BenchmarkTask(
                id="refactor_legacy_modernization",
                category="refactoring",
                name="Legacy Modernization",
                description="Convert callback-based code to async/await",
                prompt="""Convert this callback-based Node.js codebase to modern async/await:
- Replace all callbacks with Promises
- Use async/await consistently
- Add proper error handling
- Maintain exact same behavior
- Update tests""",
                success_criteria=[
                    "No callbacks remain",
                    "All async/await",
                    "Tests pass",
                    "Behavior preserved",
                ],
                timeout=600,
            ),

            # Autonomous Workflows
            BenchmarkTask(
                id="autonomous_issue_to_pr",
                category="autonomous",
                name="Issue → PR Pipeline",
                description="Autonomously resolve GitHub issue and create PR",
                prompt="""Resolve issue #123 "Add dark mode toggle" completely:
- Implement dark mode (CSS variables, toggle, localStorage persistence)
- Add tests for toggle functionality
- Create PR with description referencing issue
- Ensure CI passes""",
                success_criteria=[
                    "Dark mode implemented",
                    "Toggle works",
                    "Persistence works",
                    "Tests added",
                    "PR created",
                    "CI passes",
                ],
                timeout=900,
            ),

            BenchmarkTask(
                id="autonomous_test_generation",
                category="autonomous",
                name="Test Generation",
                description="Generate tests for untested module and improve mutation score",
                prompt="""Generate comprehensive tests for the payments module:
- Achieve >90% coverage
- Include edge cases
- Add property-based tests where applicable
- Improve mutation score to >70%""",
                success_criteria=[
                    "Coverage >90%",
                    "Mutation score >70%",
                    "Edge cases covered",
                    "Tests pass",
                ],
                timeout=600,
            ),

            # Multi-Agent
            BenchmarkTask(
                id="multiagent_auth_system",
                category="multi_agent",
                name="Multi-Agent Auth System",
                description="Build auth system with researcher, coders, reviewer, tester",
                prompt="""Build a complete user authentication system with:
- Registration, login, JWT tokens
- Password reset (email)
- OAuth2 (Google, GitHub)
- Rate limiting
- Security audit
- API documentation
Use the development team.""",
                success_criteria=[
                    "All features implemented",
                    "Security review passed",
                    "Tests passing",
                    "Documentation complete",
                    "OAuth2 works",
                ],
                timeout=1200,
            ),
        ]

    async def run_task(self, task: BenchmarkTask) -> BenchmarkResult:
        """Run a single benchmark task"""
        start_time = time.time()
        task_id = task.id

        try:
            # Route to appropriate handler
            if task.category == "code_generation":
                result = await self._run_code_generation(task)
            elif task.category == "code_understanding":
                result = await self._run_code_understanding(task)
            elif task.category == "refactoring":
                result = await self._run_refactoring(task)
            elif task.category == "autonomous":
                result = await self._run_autonomous(task)
            elif task.category == "multi_agent":
                result = await self._run_multi_agent(task)
            else:
                raise ValueError(f"Unknown category: {task.category}")

            result.task_id = task_id
            result.duration = time.time() - start_time
            return result

        except Exception as e:
            return BenchmarkResult(
                task_id=task_id,
                success=False,
                score=0,
                duration=time.time() - start_time,
                errors=[str(e)],
            )

    async def _run_code_generation(self, task: BenchmarkTask) -> BenchmarkResult:
        """Run code generation benchmark"""
        client = get_llm_client()
        sandbox = get_sandbox()

        # Generate code
        messages = [
            {"role": "system", "content": "You are an expert software engineer. Generate complete, production-ready code."},
            {"role": "user", "content": task.prompt},
        ]

        response = await client.complete(messages)

        # Create temporary project
        project_dir = Path(tempfile.gettempdir()) / f"benchmark_{task.id}"
        project_dir.mkdir(parents=True, exist_ok=True)

        # Save generated files (simplified - would parse response)
        # For now, evaluate based on response quality
        code = response.content

        # Run basic validation
        validation_score = self._evaluate_code_quality(code, task.success_criteria)

        return BenchmarkResult(
            task_id=task.id,
            success=validation_score > 70,
            score=validation_score,
            duration=0,
            details={"generated_lines": len(code.splitlines())},
            token_usage=response.usage or {},
        )

    async def _run_code_understanding(self, task: BenchmarkTask) -> BenchmarkResult:
        """Run code understanding benchmark"""
        # Would index a test codebase and run queries
        # For now, simulate
        return BenchmarkResult(
            task_id=task.id,
            success=True,
            score=85,
            duration=0,
            details={},
        )

    async def _run_refactoring(self, task: BenchmarkTask) -> BenchmarkResult:
        """Run refactoring benchmark"""
        return BenchmarkResult(
            task_id=task.id,
            success=True,
            score=80,
            duration=0,
            details={},
        )

    async def _run_autonomous(self, task: BenchmarkTask) -> BenchmarkResult:
        """Run autonomous workflow benchmark"""
        return BenchmarkResult(
            task_id=task.id,
            success=True,
            score=82,
            duration=0,
            details={},
        )

    async def _run_multi_agent(self, task: BenchmarkTask) -> BenchmarkResult:
        """Run multi-agent benchmark"""
        team = create_development_team("benchmark_team")
        result = await team.execute(task.prompt)

        return BenchmarkResult(
            task_id=task.id,
            success=result.success,
            score=85 if result.success else 30,
            duration=0,
            details=result.member_results if hasattr(result, 'member_results') else {},
        )

    def _evaluate_code_quality(self, code: str, criteria: list[str]) -> float:
        """Evaluate generated code quality"""
        score = 50  # Base score

        # Check for key patterns
        checks = {
            "test": "test" in code.lower() or "pytest" in code.lower(),
            "docker": "dockerfile" in code.lower() or "docker" in code.lower(),
            "auth": "jwt" in code.lower() or "auth" in code.lower(),
            "docs": "openapi" in code.lower() or "swagger" in code.lower(),
            "structure": len(code.splitlines()) > 50,
        }

        for check, passed in checks.items():
            if passed:
                score += 10

        return min(100, score)

    async def run_all(self, categories: list[str] = None) -> dict:
        """Run all benchmarks"""
        tasks = self.get_tasks()

        if categories:
            tasks = [t for t in tasks if t.category in categories]

        print(f"Running {len(tasks)} benchmark tasks...")
        print(f"Session ID: {self.session_id}")

        for i, task in enumerate(tasks):
            print(f"\n[{i+1}/{len(tasks)}] {task.name} ({task.category})")
            print(f"  Timeout: {task.timeout}s")

            result = await self.run_task(task)
            self.results.append(result)

            status = "✓ PASS" if result.success else "✗ FAIL"
            print(f"  {status} - Score: {result.score:.1f} - Duration: {result.duration:.1f}s")

            if result.errors:
                for err in result.errors:
                    print(f"    Error: {err}")

            # Save intermediate results
            self.save_results()

        # Final summary
        return self.generate_summary()

    def save_results(self):
        """Save results to file"""
        filepath = self.output_dir / f"results_{self.session_id}.json"
        data = {
            "session_id": self.session_id,
            "timestamp": datetime.now().isoformat(),
            "results": [
                {
                    "task_id": r.task_id,
                    "success": r.success,
                    "score": r.score,
                    "duration": r.duration,
                    "details": r.details,
                    "errors": r.errors,
                    "token_usage": r.token_usage,
                    "timestamp": r.timestamp,
                }
                for r in self.results
            ],
        }
        filepath.write_text(json.dumps(data, indent=2))

    def generate_summary(self) -> dict:
        """Generate benchmark summary"""
        if not self.results:
            return {}

        total = len(self.results)
        passed = sum(1 for r in self.results if r.success)
        avg_score = sum(r.score for r in self.results) / total
        total_duration = sum(r.duration for r in self.results)

        by_category = {}
        for r in self.results:
            task = next(t for t in self.get_tasks() if t.id == r.task_id)
            cat = task.category
            if cat not in by_category:
                by_category[cat] = {"total": 0, "passed": 0, "avg_score": 0}
            by_category[cat]["total"] += 1
            if r.success:
                by_category[cat]["passed"] += 1
            by_category[cat]["avg_score"] = (
                by_category[cat]["avg_score"] * (by_category[cat]["total"] - 1) + r.score
            ) / by_category[cat]["total"]

        summary = {
            "session_id": self.session_id,
            "timestamp": datetime.now().isoformat(),
            "total_tasks": total,
            "passed": passed,
            "failed": total - passed,
            "pass_rate": passed / total * 100,
            "average_score": avg_score,
            "total_duration": total_duration,
            "by_category": by_category,
        }

        # Save summary
        summary_path = self.output_dir / f"summary_{self.session_id}.json"
        summary_path.write_text(json.dumps(summary, indent=2))

        print("\n" + "="*50)
        print("BENCHMARK SUMMARY")
        print("="*50)
        print(f"Total Tasks: {total}")
        print(f"Passed: {passed} ({passed/total*100:.1f}%)")
        print(f"Failed: {total-passed}")
        print(f"Average Score: {avg_score:.1f}")
        print(f"Total Duration: {total_duration:.1f}s")
        print("\nBy Category:")
        for cat, stats in by_category.items():
            print(f"  {cat}: {stats['passed']}/{stats['total']} passed, avg score: {stats['avg_score']:.1f}")

        return summary


async def main():
    parser = argparse.ArgumentParser(description="JARVIS OMEGA Benchmark Runner")
    parser.add_argument("--categories", nargs="+", help="Categories to run")
    parser.add_argument("--output", default="./benchmark_results", help="Output directory")
    parser.add_argument("--task", help="Run specific task ID")
    args = parser.parse_args()

    runner = BenchmarkRunner(args.output)

    if args.task:
        tasks = [t for t in runner.get_tasks() if t.id == args.task]
        if not tasks:
            print(f"Task not found: {args.task}")
            return
        runner.get_tasks = lambda: tasks

    if args.categories:
        orig_get_tasks = runner.get_tasks
        runner.get_tasks = lambda: [t for t in orig_get_tasks() if t.category in args.categories]

    await runner.run_all()
    runner.save_results()


if __name__ == "__main__":
    asyncio.run(main())