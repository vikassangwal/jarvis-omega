"""
JARVIS OMEGA - Error Analyzer
Analyzes test failures and runtime errors to suggest fixes
"""

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


@dataclass
class ErrorAnalysis:
    """Analysis of an error/failure"""
    error_type: str  # syntax, runtime, logic, test, import, assertion
    category: str    # specific category
    root_cause: str  # human-readable root cause
    suggested_fixes: list[str]  # list of fix suggestions
    confidence: float  # 0-1 confidence in analysis
    relevant_files: list[str]  # files likely needing changes
    code_context: str = ""  # relevant code snippet
    line_number: int = 0
    column: int = 0


@dataclass
class FixSuggestion:
    """Specific fix suggestion"""
    description: str
    file_path: str
    line_start: int
    line_end: int
    old_code: str
    new_code: str
    fix_type: str  # replace, insert, delete, modify
    confidence: float


class ErrorAnalyzer:
    """
    Analyzes errors and suggests fixes.
    Categorizes errors and provides actionable fix suggestions.
    """

    # Error patterns for categorization
    SYNTAX_PATTERNS = [
        (r"SyntaxError", "syntax"),
        (r"IndentationError", "indentation"),
        (r"TabError", "indentation"),
        (r"invalid syntax", "syntax"),
        (r"unexpected EOF", "syntax"),
        (r"unmatched", "syntax"),
    ]

    RUNTIME_PATTERNS = [
        (r"TypeError", "type_error"),
        (r"ValueError", "value_error"),
        (r"KeyError", "key_error"),
        (r"IndexError", "index_error"),
        (r"AttributeError", "attribute_error"),
        (r"NameError", "name_error"),
        (r"ZeroDivisionError", "zero_division"),
        (r"FileNotFoundError", "file_not_found"),
        (r"PermissionError", "permission_error"),
        (r"ConnectionError", "connection_error"),
        (r"TimeoutError", "timeout"),
        (r"MemoryError", "memory"),
        (r"RecursionError", "recursion"),
    ]

    IMPORT_PATTERNS = [
        (r"ImportError", "import_error"),
        (r"ModuleNotFoundError", "module_not_found"),
        (r"No module named", "module_not_found"),
        (r"cannot import name", "import_error"),
        (r"circular import", "circular_import"),
    ]

    ASSERTION_PATTERNS = [
        (r"AssertionError", "assertion"),
        (r"assert\s+", "assertion"),
        (r"Expected.*but got", "assertion"),
    ]

    TEST_PATTERNS = [
        (r"FAILED", "test_failure"),
        (r"pytest", "test_framework"),
        (r"unittest", "test_framework"),
    ]

    def __init__(self):
        self._cache: dict[str, ErrorAnalysis] = {}

    def analyze(self, error_output: str, code_context: str = "", file_path: str = "") -> ErrorAnalysis:
        """Analyze error and return analysis"""
        # Create cache key
        cache_key = hashlib.md5((error_output + code_context + file_path).encode()).hexdigest()
        if cache_key in self._cache:
            return self._cache[cache_key]

        # Categorize error
        error_type, category = self._categorize_error(error_output)

        # Extract line/column info
        line_number, column = self._extract_location(error_output)

        # Analyze root cause
        root_cause = self._analyze_root_cause(error_output, error_type, category, code_context)

        # Generate fix suggestions
        suggested_fixes = self._generate_fixes(
            error_output, error_type, category, code_context, file_path, line_number
        )

        # Find relevant files
        relevant_files = self._find_relevant_files(error_output, file_path)

        # Calculate confidence
        confidence = self._calculate_confidence(error_type, category, code_context)

        analysis = ErrorAnalysis(
            error_type=error_type,
            category=category,
            root_cause=root_cause,
            suggested_fixes=suggested_fixes,
            confidence=confidence,
            relevant_files=relevant_files,
            code_context=code_context,
            line_number=line_number,
            column=column,
        )

        self._cache[cache_key] = analysis
        return analysis

    def _categorize_error(self, error_output: str) -> tuple[str, str]:
        """Categorize error by type and category"""
        error_lower = error_output.lower()

        # Check syntax patterns
        for pattern, category in self.SYNTAX_PATTERNS:
            if re.search(pattern, error_output, re.IGNORECASE):
                return "syntax", category

        # Check import patterns
        for pattern, category in self.IMPORT_PATTERNS:
            if re.search(pattern, error_output, re.IGNORECASE):
                return "import", category

        # Check runtime patterns
        for pattern, category in self.RUNTIME_PATTERNS:
            if re.search(pattern, error_output, re.IGNORECASE):
                return "runtime", category

        # Check assertion patterns
        for pattern, category in self.ASSERTION_PATTERNS:
            if re.search(pattern, error_output, re.IGNORECASE):
                return "assertion", category

        # Check test patterns
        for pattern, category in self.TEST_PATTERNS:
            if re.search(pattern, error_output, re.IGNORECASE):
                return "test", category

        return "unknown", "unknown"

    def _extract_location(self, error_output: str) -> tuple[int, int]:
        """Extract line number and column from traceback"""
        # Pattern: File "file.py", line 123, in function
        match = re.search(r'File "([^"]+)", line (\d+)', error_output)
        if match:
            return int(match.group(2)), 0

        # Pattern: line 123
        match = re.search(r'line (\d+)', error_output)
        if match:
            return int(match.group(1)), 0

        # Pattern: at line 123:col 45
        match = re.search(r'line (\d+).*col(?:umn)? (\d+)', error_output)
        if match:
            return int(match.group(1)), int(match.group(2))

        return 0, 0

    def _analyze_root_cause(
        self,
        error_output: str,
        error_type: str,
        category: str,
        code_context: str,
    ) -> str:
        """Analyze root cause of error"""
        causes = {
            "syntax": {
                "indentation": "Incorrect indentation - Python uses whitespace for block structure",
                "syntax": "Invalid Python syntax - check for missing brackets, colons, or quotes",
            },
            "import": {
                "module_not_found": "Required module is not installed or not in Python path",
                "import_error": "Module exists but specific name cannot be imported",
                "circular_import": "Two modules import each other creating a cycle",
            },
            "runtime": {
                "type_error": "Operation applied to incorrect type - check variable types",
                "value_error": "Function received correct type but inappropriate value",
                "key_error": "Dictionary key does not exist - check key before access",
                "index_error": "List/sequence index out of range - check bounds",
                "attribute_error": "Object does not have the requested attribute",
                "name_error": "Variable/function name not defined in current scope",
                "zero_division": "Division by zero - add zero check before division",
                "file_not_found": "File path does not exist - verify path and permissions",
                "permission_error": "Insufficient permissions to access resource",
                "connection_error": "Network connection failed - check network/endpoint",
                "timeout": "Operation timed out - consider increasing timeout or optimizing",
                "memory": "Out of memory - optimize memory usage or increase limit",
                "recursion": "Maximum recursion depth exceeded - convert to iterative or increase limit",
            },
            "assertion": {
                "assertion": "Test assertion failed - expected value differs from actual",
            },
            "test": {
                "test_failure": "Test case failed - check test expectations and implementation",
                "test_framework": "Test framework error - check test configuration",
            },
        }

        cause_map = causes.get(error_type, {})
        return cause_map.get(category, f"{error_type}: {category} - check error details")

    def _generate_fixes(
        self,
        error_output: str,
        error_type: str,
        category: str,
        code_context: str,
        file_path: str,
        line_number: int,
    ) -> list[str]:
        """Generate fix suggestions"""
        fixes = []

        if error_type == "syntax":
            if category == "indentation":
                fixes.append("Fix indentation - use consistent 4 spaces per level")
                fixes.append("Check for mixed tabs and spaces")
            else:
                fixes.append("Check for missing colons, brackets, parentheses, or quotes")
                fixes.append("Verify syntax around the reported line number")

        elif error_type == "import":
            if category == "module_not_found":
                fixes.append("Install missing package: pip install <package_name>")
                fixes.append("Check if module name is correct (case-sensitive)")
                fixes.append("Verify virtual environment has the package")
            elif category == "import_error":
                fixes.append("Check if the imported name exists in the module")
                fixes.append("Verify module version compatibility")
            elif category == "circular_import":
                fixes.append("Restructure imports - move imports inside functions")
                fixes.append("Use import aliasing to break cycle")
                fixes.append("Consider dependency injection")

        elif error_type == "runtime":
            if category == "type_error":
                fixes.append("Add type hints and validate input types")
                fixes.append("Check function signatures match calls")
                fixes.append("Use isinstance() checks before operations")
            elif category == "key_error":
                fixes.append("Use dict.get(key, default) instead of dict[key]")
                fixes.append("Check if key exists with 'key in dict' before access")
                fixes.append("Use collections.defaultdict for missing keys")
            elif category == "index_error":
                fixes.append("Check length before indexing: if len(list) > index")
                fixes.append("Use try/except IndexError for safe access")
                fixes.append("Consider using list.get() equivalent for safe access")
            elif category == "attribute_error":
                fixes.append("Check if object has attribute with hasattr()")
                fixes.append("Verify object is not None before accessing attributes")
                fixes.append("Check class definition for correct attribute names")
            elif category == "name_error":
                fixes.append("Define variable before use")
                fixes.append("Check variable scope (local vs global)")
                fixes.append("Verify import statements for missing names")
            elif category == "zero_division":
                fixes.append("Add zero check: if denominator != 0: result = num / denom")
                fixes.append("Use try/except ZeroDivisionError")
                fixes.append("Return default value for zero denominator")
            elif category == "file_not_found":
                fixes.append("Verify file path exists and is accessible")
                fixes.append("Use absolute paths or Path.resolve()")
                fixes.append("Check working directory is correct")
            elif category == "connection_error":
                fixes.append("Check network connectivity and endpoint URL")
                fixes.append("Add retry logic with exponential backoff")
                fixes.append("Verify firewall/proxy settings")
            elif category == "timeout":
                fixes.append("Increase timeout value")
                fixes.append("Optimize slow operation")
                fixes.append("Add async/await for non-blocking operations")

        elif error_type == "assertion":
            fixes.append("Check test expectations match actual implementation")
            fixes.append("Verify test data/setup is correct")
            fixes.append("Update assertion to match current behavior if intentional")

        elif error_type == "test":
            fixes.append("Run test in isolation to debug")
            fixes.append("Check test fixtures and setup/teardown")
            fixes.append("Verify mock/stub behavior matches expectations")

        return fixes

    def _find_relevant_files(self, error_output: str, current_file: str) -> list[str]:
        """Find files likely needing changes"""
        files = set()

        if current_file:
            files.add(current_file)

        # Extract file paths from traceback
        file_matches = re.findall(r'File "([^"]+)"', error_output)
        for f in file_matches:
            files.add(f)

        # Extract import-related files
        import_matches = re.findall(r"from\s+(\S+)\s+import", error_output)
        import_matches += re.findall(r"import\s+(\S+)", error_output)

        return list(files)

    def _calculate_confidence(
        self,
        error_type: str,
        category: str,
        code_context: str,
    ) -> float:
        """Calculate confidence in analysis"""
        base_confidence = {
            "syntax": 0.95,
            "import": 0.9,
            "runtime": 0.8,
            "assertion": 0.85,
            "test": 0.75,
            "unknown": 0.3,
        }.get(error_type, 0.5)

        # Boost if we have code context
        if code_context:
            base_confidence += 0.1

        # Reduce for unknown categories
        if category == "unknown":
            base_confidence *= 0.5

        return min(1.0, base_confidence)

    def analyze_test_failure(self, failure: dict, code_context: str = "") -> ErrorAnalysis:
        """Analyze a specific test failure"""
        error_msg = failure.get("message", "")
        traceback = failure.get("traceback", "")
        full_output = f"{error_msg}\n{traceback}"

        return self.analyze(full_output, code_context, failure.get("file", ""))

    def suggest_fix_for_failure(self, failure: dict, code_context: str = "") -> list[FixSuggestion]:
        """Generate specific fix suggestions with code changes"""
        analysis = self.analyze_test_failure(failure, code_context)
        suggestions = []

        for fix_desc in analysis.suggested_fixes:
            # Create more specific fix based on error type
            fix = self._create_specific_fix(analysis, fix_desc, code_context)
            if fix:
                suggestions.append(fix)

        return suggestions

    def _create_specific_fix(
        self,
        analysis: ErrorAnalysis,
        fix_desc: str,
        code_context: str,
    ) -> Optional[FixSuggestion]:
        """Create specific fix with code changes"""
        # This would use AST to generate precise edits
        # For now, return a template
        return FixSuggestion(
            description=fix_desc,
            file_path=analysis.relevant_files[0] if analysis.relevant_files else "",
            line_start=analysis.line_number,
            line_end=analysis.line_number,
            old_code=code_context[:200] if code_context else "",
            new_code="# TODO: Apply fix based on suggestion",
            fix_type="modify",
            confidence=analysis.confidence,
        )


# Global error analyzer
_error_analyzer: Optional[ErrorAnalyzer] = None


def get_error_analyzer() -> ErrorAnalyzer:
    """Get or create global error analyzer"""
    global _error_analyzer
    if _error_analyzer is None:
        _error_analyzer = ErrorAnalyzer()
    return _error_analyzer


import hashlib


async def analyze_error(
    error_output: str,
    code_context: str = "",
    file_path: str = "",
) -> ErrorAnalysis:
    """Convenience function to analyze error"""
    analyzer = get_error_analyzer()
    return await asyncio.get_event_loop().run_in_executor(
        None, analyzer.analyze, error_output, code_context, file_path
    )


async def analyze_test_failures(
    failures: list[dict],
    code_contexts: dict[str, str] = None,
) -> list[ErrorAnalysis]:
    """Analyze multiple test failures"""
    analyzer = get_error_analyzer()
    results = []

    for failure in failures:
        file_path = failure.get("file", "")
        context = code_contexts.get(file_path, "") if code_contexts else ""
        analysis = await asyncio.get_event_loop().run_in_executor(
            None, analyzer.analyze_test_failure, failure, context
        )
        results.append(analysis)

    return results