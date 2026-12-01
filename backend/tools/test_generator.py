"""
JARVIS OMEGA - Test Generator
Automatically generates pytest/unittest tests from code analysis
Includes mutation testing integration for test quality assessment
"""

import ast
import asyncio
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .ast_analyzer import ASTAnalyzer, CodeElement, get_ast_analyzer


@dataclass
class TestCase:
    """Generated test case"""
    name: str
    function_name: str
    test_type: str  # unit, integration, edge_case, property
    code: str
    imports: list[str] = field(default_factory=list)
    fixtures: list[str] = field(default_factory=list)
    markers: list[str] = field(default_factory=list)
    description: str = ""


@dataclass
class TestSuite:
    """Generated test suite"""
    module_name: str
    file_path: str
    test_cases: list[TestCase]
    imports: list[str] = field(default_factory=list)
    fixtures: list[str] = field(default_factory=list)
    pytest_markers: list[str] = field(default_factory=list)

    def to_pytest(self) -> str:
        """Convert to pytest format"""
        lines = []

        # Imports
        all_imports = set(self.imports)
        for tc in self.test_cases:
            all_imports.update(tc.imports)

        for imp in sorted(all_imports):
            lines.append(imp)

        lines.append("")

        # Fixtures
        for fixture in self.fixtures:
            lines.append(fixture)
            lines.append("")

        # Test cases
        for tc in self.test_cases:
            # Markers
            for marker in tc.markers:
                lines.append(f"@{marker}")

            lines.append(f"def {tc.name}():")
            lines.append(f'    """{tc.description}"""')

            # Indent test code
            for line in tc.code.splitlines():
                lines.append(f"    {line}")

            lines.append("")

        return "\n".join(lines)

    def to_unittest(self) -> str:
        """Convert to unittest format"""
        lines = [
            "import unittest",
            "",
        ]

        # Imports
        all_imports = set(self.imports)
        for tc in self.test_cases:
            all_imports.update(tc.imports)

        for imp in sorted(all_imports):
            if not imp.startswith("import unittest"):
                lines.append(imp)

        lines.append("")

        # Test class
        class_name = f"Test{self.module_name.replace('_', '').title()}"
        lines.append(f"class {class_name}(unittest.TestCase):")

        # SetUp/TearDown from fixtures
        for fixture in self.fixtures:
            if "setUp" in fixture:
                lines.append(f"    def setUp(self):")
                for line in fixture.splitlines()[1:]:
                    lines.append(f"        {line}")
            elif "tearDown" in fixture:
                lines.append(f"    def tearDown(self):")
                for line in fixture.splitlines()[1:]:
                    lines.append(f"        {line}")

        # Test methods
        for tc in self.test_cases:
            method_name = tc.name
            if not method_name.startswith("test_"):
                method_name = f"test_{method_name}"

            lines.append(f"    def {method_name}(self):")
            lines.append(f'        """{tc.description}"""')

            for line in tc.code.splitlines():
                lines.append(f"            {line}")

            lines.append("")

        lines.append("")
        lines.append('if __name__ == "__main__":')
        lines.append("    unittest.main()")

        return "\n".join(lines)


class TestGenerator:
    """
    Generates tests from code analysis.
    Supports pytest and unittest frameworks.
    """

    def __init__(self):
        self._analyzer = get_ast_analyzer()

    def generate_tests(
        self,
        code: str,
        file_path: str = "",
        framework: str = "pytest",
        include_edge_cases: bool = True,
        include_property_tests: bool = False,
    ) -> TestSuite:
        """Generate tests for code"""
        # Analyze code
        elements = self._analyzer.analyze_file(code, file_path)
        functions = [e for e in elements if e.type == "function"]
        classes = [e for e in elements if e.type == "class"]

        module_name = Path(file_path).stem if file_path else "module"

        # Generate test cases
        test_cases = []
        imports = {"import pytest"} if framework == "pytest" else {"import unittest"}
        fixtures = []

        # Add common imports
        imports.add("from typing import Any")
        imports.add("from unittest.mock import Mock, patch, MagicMock")

        for func in functions:
            # Skip private/dunder methods unless they're special
            if func.name.startswith("_") and not func.name.endswith("_"):
                continue

            # Generate basic unit test
            test_cases.append(self._generate_unit_test(func, framework))

            # Generate edge case tests
            if include_edge_cases:
                edge_tests = self._generate_edge_case_tests(func, framework)
                test_cases.extend(edge_tests)

            # Generate property-based tests
            if include_property_tests:
                prop_tests = self._generate_property_tests(func, framework)
                test_cases.extend(prop_tests)

        # Generate class tests
        for cls in classes:
            test_cases.extend(self._generate_class_tests(cls, framework))

        # Generate integration tests for functions with dependencies
        test_cases.extend(self._generate_integration_tests(functions, framework))

        return TestSuite(
            module_name=module_name,
            file_path=file_path,
            test_cases=test_cases,
            imports=sorted(imports),
            fixtures=fixtures,
        )

    def _generate_unit_test(self, func: CodeElement, framework: str) -> TestCase:
        """Generate basic unit test for function"""
        func_name = func.name
        test_name = f"test_{func_name}"

        # Build function call
        args = self._extract_args(func.signature)
        call_args = self._generate_test_args(args)

        # Generate test code
        if framework == "pytest":
            test_code = f"""# Arrange
{self._generate_arrange(args)}

# Act
result = {func_name}({call_args})

# Assert
assert result is not None  # TODO: Add specific assertions
"""
        else:
            test_code = f"""# Arrange
{self._generate_arrange(args)}

# Act
result = {func_name}({call_args})

# Assert
self.assertIsNotNone(result)  # TODO: Add specific assertions
"""

        return TestCase(
            name=test_name,
            function_name=func_name,
            test_type="unit",
            code=test_code,
            description=f"Test {func_name} basic functionality",
            markers=["pytest.mark.unit"] if framework == "pytest" else [],
        )

    def _generate_edge_case_tests(self, func: CodeElement, framework: str) -> list[TestCase]:
        """Generate edge case tests"""
        tests = []
        args = self._extract_args(func.signature)
        func_name = func.name

        # None/empty tests
        if args:
            test_code = f"""# Test with None/empty inputs
with pytest.raises((TypeError, ValueError)):
    {func_name}({self._generate_none_args(args)})
"""
            tests.append(TestCase(
                name=f"test_{func_name}_with_none",
                function_name=func_name,
                test_type="edge_case",
                code=test_code,
                description=f"Test {func_name} handles None/empty inputs",
                markers=["pytest.mark.edge_case"],
            ))

        # Empty string/list tests
        if any(arg.get("type_hint") in ("str", "list", "dict", "set") for arg in args):
            test_code = f"""# Test with empty inputs
result = {func_name}({self._generate_empty_args(args)})
assert result is not None
"""
            tests.append(TestCase(
                name=f"test_{func_name}_with_empty",
                function_name=func_name,
                test_type="edge_case",
                code=test_code,
                description=f"Test {func_name} handles empty inputs",
                markers=["pytest.mark.edge_case"],
            ))

        # Boundary tests for numeric args
        for arg in args:
            if arg.get("type_hint") in ("int", "float"):
                test_code = f"""# Test boundary values
result = {func_name}({self._generate_boundary_args(args, arg['name'])})
assert result is not None
"""
                tests.append(TestCase(
                    name=f"test_{func_name}_boundary_{arg['name']}",
                    function_name=func_name,
                    test_type="edge_case",
                    code=test_code,
                    description=f"Test {func_name} with boundary values for {arg['name']}",
                    markers=["pytest.mark.edge_case", "pytest.mark.boundary"],
                ))

        return tests

    def _generate_property_tests(self, func: CodeElement, framework: str) -> list[TestCase]:
        """Generate property-based tests (requires hypothesis)"""
        tests = []
        args = self._extract_args(func.signature)

        if not args:
            return tests

        # Only generate if hypothesis might be available
        test_code = f"""# Property-based test (requires hypothesis)
# from hypothesis import given, strategies as st

# @given({self._generate_hypothesis_strategies(args)})
# def test_{func.name}_properties({self._generate_hypothesis_args(args)}):
#     result = {func.name}({self._generate_hypothesis_call_args(args)})
#     # Add property assertions here
#     assert result is not None
"""
        tests.append(TestCase(
            name=f"test_{func.name}_properties",
            function_name=func.name,
            test_type="property",
            code=test_code,
            description=f"Property-based tests for {func.name}",
            imports=["from hypothesis import given, strategies as st"],
            markers=["pytest.mark.property", "pytest.mark.slow"],
        ))

        return tests

    def _generate_class_tests(self, cls: CodeElement, framework: str) -> list[TestCase]:
        """Generate tests for class"""
        tests = []
        class_name = cls.name

        # Test instantiation
        test_code = f"""# Test class instantiation
instance = {class_name}()
assert instance is not None
assert isinstance(instance, {class_name})
"""
        tests.append(TestCase(
            name=f"test_{class_name.lower()}_instantiation",
            function_name=class_name,
            test_type="unit",
            code=test_code,
            description=f"Test {class_name} can be instantiated",
            markers=["pytest.mark.unit"],
        ))

        # Test methods
        # We'd need to analyze class methods - simplified for now
        return tests

    def _generate_integration_tests(self, functions: list[CodeElement], framework: str) -> list[TestCase]:
        """Generate integration tests for functions that work together"""
        tests = []

        # Group functions by file
        by_file = {}
        for func in functions:
            by_file.setdefault(func.file_path, []).append(func)

        for file_path, funcs in by_file.items():
            if len(funcs) > 1:
                # Generate integration test for functions in same file
                test_code = f"""# Integration test for {file_path}
# Test functions work together
"""
                for func in funcs[:3]:  # Limit to first 3
                    args = self._extract_args(func.signature)
                    test_code += f"    {func.name}({self._generate_test_args(args)})\n"

                tests.append(TestCase(
                    name=f"test_integration_{Path(file_path).stem}",
                    function_name="integration",
                    test_type="integration",
                    code=test_code,
                    description=f"Integration test for {file_path}",
                    markers=["pytest.mark.integration"],
                ))

        return tests

    def _extract_args(self, signature: Optional[str]) -> list[dict]:
        """Extract argument info from signature"""
        if not signature:
            return []

        # Simple regex extraction
        match = re.search(r'\((.*)\)', signature)
        if not match:
            return []

        args_str = match.group(1)
        args = []

        for arg in args_str.split(","):
            arg = arg.strip()
            if not arg or arg in ("self", "cls"):
                continue

            # Parse: name: type = default
            parts = arg.split(":")
            name = parts[0].strip()
            type_hint = ""
            default = None

            if len(parts) > 1:
                rest = parts[1].strip()
                if "=" in rest:
                    type_hint, default = rest.split("=", 1)
                    type_hint = type_hint.strip()
                    default = default.strip()
                else:
                    type_hint = rest

            args.append({
                "name": name,
                "type_hint": type_hint,
                "default": default,
            })

        return args

    def _generate_test_args(self, args: list[dict]) -> str:
        """Generate test argument values"""
        values = []
        for arg in args:
            if arg["default"]:
                values.append(arg["default"])
            else:
                values.append(self._generate_default_value(arg["type_hint"]))
        return ", ".join(values)

    def _generate_arrange(self, args: list[dict]) -> str:
        """Generate arrange section"""
        lines = []
        for arg in args:
            if not arg["default"]:
                value = self._generate_default_value(arg["type_hint"])
                lines.append(f"{arg['name']} = {value}")
        return "\n".join(lines) if lines else "# No setup needed"

    def _generate_none_args(self, args: list[dict]) -> str:
        """Generate args with None values"""
        return ", ".join(["None"] * len(args))

    def _generate_empty_args(self, args: list[dict]) -> str:
        """Generate args with empty values"""
        values = []
        for arg in args:
            type_hint = arg.get("type_hint", "").lower()
            if type_hint == "str":
                values.append('""')
            elif type_hint in ("list", "list[]"):
                values.append("[]")
            elif type_hint in ("dict", "dict[]"):
                values.append("{}")
            elif type_hint in ("set", "set[]"):
                values.append("set()")
            else:
                values.append("None")
        return ", ".join(values)

    def _generate_boundary_args(self, args: list[dict], target_arg: str) -> str:
        """Generate args with boundary values for target"""
        values = []
        for arg in args:
            if arg["name"] == target_arg:
                type_hint = arg.get("type_hint", "").lower()
                if type_hint == "int":
                    values.append("0")  # boundary
                elif type_hint == "float":
                    values.append("0.0")
                else:
                    values.append(self._generate_default_value(type_hint))
            else:
                values.append(self._generate_default_value(arg.get("type_hint", "")))
        return ", ".join(values)

    def _generate_hypothesis_strategies(self, args: list[dict]) -> str:
        """Generate hypothesis strategies"""
        strategies = []
        for arg in args:
            type_hint = arg.get("type_hint", "").lower()
            if type_hint == "int":
                strategies.append(f"{arg['name']}=st.integers()")
            elif type_hint == "float":
                strategies.append(f"{arg['name']}=st.floats()")
            elif type_hint == "str":
                strategies.append(f"{arg['name']}=st.text()")
            elif type_hint in ("list", "list[]"):
                strategies.append(f"{arg['name']}=st.lists(st.integers())")
            elif type_hint == "bool":
                strategies.append(f"{arg['name']}=st.booleans()")
            else:
                strategies.append(f"{arg['name']}=st.none()")
        return ", ".join(strategies)

    def _generate_hypothesis_args(self, args: list[dict]) -> str:
        """Generate hypothesis test arguments"""
        return ", ".join([arg["name"] for arg in args])

    def _generate_hypothesis_call_args(self, args: list[dict]) -> str:
        """Generate hypothesis call arguments"""
        return ", ".join([arg["name"] for arg in args])

    def _generate_default_value(self, type_hint: str) -> str:
        """Generate default test value for type"""
        type_hint = type_hint.lower().strip()

        if "int" in type_hint:
            return "42"
        elif "float" in type_hint:
            return "3.14"
        elif "str" in type_hint:
            return '"test_string"'
        elif "bool" in type_hint:
            return "True"
        elif "list" in type_hint:
            return "[1, 2, 3]"
        elif "dict" in type_hint:
            return '{"key": "value"}'
        elif "set" in type_hint:
            return "{1, 2, 3}"
        elif "tuple" in type_hint:
            return "(1, 2)"
        elif "bytes" in type_hint:
            return 'b"test"'
        else:
            return "None"

    def generate_test_file(
        self,
        source_file: str,
        output_dir: str = "tests",
        framework: str = "pytest",
    ) -> str:
        """Generate test file for source file"""
        source_path = Path(source_file)
        code = source_path.read_text()

        suite = self.generate_tests(code, str(source_path), framework)
        test_code = suite.to_pytest() if framework == "pytest" else suite.to_unittest()

        # Determine output path
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        test_file = output_path / f"test_{source_path.name}"
        test_file.write_text(test_code)

        return str(test_file)


# Global test generator
_test_generator: Optional[TestGenerator] = None


def get_test_generator() -> TestGenerator:
    """Get or create global test generator"""
    global _test_generator
    if _test_generator is None:
        _test_generator = TestGenerator()
    return _test_generator


async def generate_tests(
    code: str,
    file_path: str = "",
    framework: str = "pytest",
    **kwargs,
) -> TestSuite:
    """Generate tests for code"""
    generator = get_test_generator()
    return await asyncio.get_event_loop().run_in_executor(
        None, generator.generate_tests, code, file_path, framework, **kwargs
    )


async def generate_test_file(
    source_file: str,
    output_dir: str = "tests",
    framework: str = "pytest",
) -> str:
    """Generate test file for source file"""
    generator = get_test_generator()
    return await asyncio.get_event_loop().run_in_executor(
        None, generator.generate_test_file, source_file, output_dir, framework
    )


# Mutation Testing Integration

@dataclass
class MutationResult:
    """Mutation testing result"""
    mutant_id: str
    file_path: str
    line_number: int
    original_code: str
    mutated_code: str
    mutator: str
    killed: bool
    test_duration: float
    test_output: str = ""


@dataclass
class MutationScore:
    """Mutation testing score summary"""
    total_mutants: int
    killed_mutants: int
    survived_mutants: int
    timeout_mutants: int
    error_mutants: int
    score: float  # killed / (total - timeout - error)
    duration: float


class MutationTester:
    """
    Runs mutation testing using mutmut to assess test quality.
    """

    def __init__(self, test_dir: str = "tests", source_dir: str = "."):
        self.test_dir = Path(test_dir)
        self.source_dir = Path(source_dir)

    async def run_mutation_testing(
        self,
        target_file: str = None,
        max_mutants: int = 100,
        timeout: int = 300,
    ) -> MutationScore:
        """Run mutation testing using mutmut"""
        start_time = time.time()

        # Build mutmut command
        cmd = ["mutmut", "run"]

        if target_file:
            cmd.extend(["--paths-to-mutate", target_file])

        cmd.extend([
            "--max-mutants", str(max_mutants),
            "--timeout-factor", "2",
        ])

        # Run mutmut
        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=self.source_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            return MutationScore(
                total_mutants=0,
                killed_mutants=0,
                survived_mutants=0,
                timeout_mutants=0,
                error_mutants=0,
                score=0.0,
                duration=time.time() - start_time,
            )

        # Parse results
        results = await self._get_mutation_results()
        return MutationScore(
            total_mutants=results.get("total", 0),
            killed_mutants=results.get("killed", 0),
            survived_mutants=results.get("survived", 0),
            timeout_mutants=results.get("timeout", 0),
            error_mutants=results.get("error", 0),
            score=results.get("score", 0.0),
            duration=time.time() - start_time,
        )

    async def _get_mutation_results(self) -> dict:
        """Get mutation testing results from mutmut"""
        try:
            process = await asyncio.create_subprocess_exec(
                "mutmut", "results",
                cwd=self.source_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await process.communicate()

            # Parse output
            output = stdout.decode()
            results = {"total": 0, "killed": 0, "survived": 0, "timeout": 0, "error": 0, "score": 0.0}

            for line in output.split("\n"):
                if "killed:" in line:
                    results["killed"] = int(re.search(r"killed:\s*(\d+)", line).group(1))
                elif "survived:" in line:
                    results["survived"] = int(re.search(r"survived:\s*(\d+)", line).group(1))
                elif "timeout:" in line:
                    results["timeout"] = int(re.search(r"timeout:\s*(\d+)", line).group(1))
                elif "error:" in line:
                    results["error"] = int(re.search(r"error:\s*(\d+)", line).group(1))

            results["total"] = results["killed"] + results["survived"] + results["timeout"] + results["error"]
            if results["total"] - results["timeout"] - results["error"] > 0:
                results["score"] = results["killed"] / (results["total"] - results["timeout"] - results["error"])

            return results
        except Exception:
            return {"total": 0, "killed": 0, "survived": 0, "timeout": 0, "error": 0, "score": 0.0}

    async def get_surviving_mutants(self) -> list[MutationResult]:
        """Get list of surviving mutants that need better tests"""
        try:
            process = await asyncio.create_subprocess_exec(
                "mutmut", "results", "--show-surviving",
                cwd=self.source_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await process.communicate()

            mutants = []
            for line in stdout.decode().split("\n"):
                if line.strip() and not line.startswith("Mutant"):
                    # Parse mutant info
                    parts = line.split()
                    if len(parts) >= 4:
                        mutants.append(MutationResult(
                            mutant_id=parts[0],
                            file_path=parts[1],
                            line_number=int(parts[2]) if parts[2].isdigit() else 0,
                            original_code="",
                            mutated_code="",
                            mutator=parts[3] if len(parts) > 3 else "",
                            killed=False,
                            test_duration=0,
                        ))
            return mutants
        except Exception:
            return []

    async def generate_tests_for_survivors(
        self,
        survivors: list[MutationResult],
        framework: str = "pytest",
    ) -> list[str]:
        """Generate targeted tests to kill surviving mutants"""
        generator = get_test_generator()
        new_tests = []

        for mutant in survivors:
            # Read source file
            file_path = Path(mutant.file_path)
            if not file_path.exists():
                continue

            code = file_path.read_text()

            # Generate targeted test
            prompt = f"""Generate a test to kill this surviving mutant:

FILE: {mutant.file_path}:{mutant.line_number}
MUTATOR: {mutant.mutator}
ORIGINAL CODE CONTEXT:
{code}

The mutant survived, meaning current tests don't catch this mutation.
Generate a specific test case that would fail with the mutated code but pass with the original.

Return only the test function code."""

            # This would use LLM to generate targeted test
            # For now, return placeholder
            new_tests.append(f"# TODO: Generate test for mutant {mutant.mutant_id} in {mutant.file_path}")

        return new_tests


# Coverage Analysis

class CoverageAnalyzer:
    """Analyzes test coverage and identifies gaps"""

    def __init__(self, source_dir: str = ".", test_dir: str = "tests"):
        self.source_dir = Path(source_dir)
        self.test_dir = Path(test_dir)

    async def run_coverage(self, target: str = None) -> dict:
        """Run coverage analysis"""
        cmd = ["coverage", "run", "-m", "pytest"]

        if target:
            cmd.append(target)
        else:
            cmd.append(str(self.test_dir))

        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=self.source_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await process.communicate()

            # Generate report
            report_proc = await asyncio.create_subprocess_exec(
                "coverage", "json",
                cwd=self.source_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await report_proc.communicate()

            import json
            return json.loads(stdout.decode())
        except Exception:
            return {}

    async def get_uncovered_lines(self) -> dict[str, list[int]]:
        """Get lines not covered by tests"""
        coverage_data = await self.run_coverage()
        uncovered = {}

        for file_path, data in coverage_data.get("files", {}).items():
            missing = data.get("missing_lines", [])
            if missing:
                uncovered[file_path] = missing

        return uncovered

    async def generate_coverage_tests(self, uncovered: dict = None) -> list[str]:
        """Generate tests for uncovered code"""
        if uncovered is None:
            uncovered = await self.get_uncovered_lines()

        generator = get_test_generator()
        new_tests = []

        for file_path, lines in uncovered.items():
            path = Path(file_path)
            if not path.exists():
                continue

            code = path.read_text()

            # Generate test for uncovered lines
            prompt = f"""Generate tests to cover these uncovered lines in {file_path}:

UNCOVERED LINES: {lines[:20]}...
CODE:
{code}

Generate pytest test cases that would execute these lines."""

            new_tests.append(f"# TODO: Generate coverage tests for {file_path} lines {lines[:10]}")

        return new_tests


# Test Quality Assessment

class TestQualityAssessor:
    """Assesses test quality using multiple metrics"""

    def __init__(self, source_dir: str = ".", test_dir: str = "tests"):
        self.source_dir = Path(source_dir)
        self.test_dir = Path(test_dir)
        self.mutation_tester = MutationTester(str(test_dir), str(source_dir))
        self.coverage_analyzer = CoverageAnalyzer(str(source_dir), str(test_dir))

    async def assess(self, target_file: str = None) -> dict:
        """Comprehensive test quality assessment"""
        # Run coverage
        coverage = await self.coverage_analyzer.run_coverage(target_file)

        # Run mutation testing
        mutation = await self.mutation_tester.run_mutation_testing(target_file)

        # Calculate metrics
        return {
            "coverage": coverage.get("totals", {}),
            "mutation_score": mutation.score,
            "mutation_details": {
                "total": mutation.total_mutants,
                "killed": mutation.killed_mutants,
                "survived": mutation.survived_mutants,
            },
            "quality_score": self._calculate_quality_score(coverage, mutation),
            "recommendations": self._generate_recommendations(coverage, mutation),
        }

    def _calculate_quality_score(self, coverage: dict, mutation: MutationScore) -> float:
        """Calculate overall quality score (0-100)"""
        coverage_pct = coverage.get("totals", {}).get("percent_covered", 0)
        mutation_pct = mutation.score * 100

        # Weighted average
        return (coverage_pct * 0.6) + (mutation_pct * 0.4)

    def _generate_recommendations(self, coverage: dict, mutation: MutationScore) -> list[str]:
        """Generate actionable recommendations"""
        recommendations = []

        coverage_pct = coverage.get("totals", {}).get("percent_covered", 0)
        if coverage_pct < 80:
            recommendations.append(f"Increase test coverage from {coverage_pct:.1f}% to at least 80%")

        if mutation.score < 0.7:
            recommendations.append(f"Improve mutation score from {mutation.score:.1%} to at least 70%")
            recommendations.append("Add tests for edge cases and error conditions")

        if mutation.survived_mutants > 0:
            recommendations.append(f"Write targeted tests for {mutation.survived_mutants} surviving mutants")

        return recommendations


# Convenience functions
import time

async def run_mutation_testing(
    target_file: str = None,
    test_dir: str = "tests",
    source_dir: str = ".",
    **kwargs,
) -> MutationScore:
    """Run mutation testing"""
    tester = MutationTester(test_dir, source_dir)
    return await tester.run_mutation_testing(target_file, **kwargs)


async def assess_test_quality(
    target_file: str = None,
    test_dir: str = "tests",
    source_dir: str = ".",
) -> dict:
    """Assess test quality"""
    assessor = TestQualityAssessor(source_dir, test_dir)
    return await assessor.assess(target_file)


async def generate_coverage_tests(
    source_dir: str = ".",
    test_dir: str = "tests",
) -> list[str]:
    """Generate tests for uncovered code"""
    analyzer = CoverageAnalyzer(source_dir, test_dir)
    uncovered = await analyzer.get_uncovered_lines()
    return await analyzer.generate_coverage_tests(uncovered)