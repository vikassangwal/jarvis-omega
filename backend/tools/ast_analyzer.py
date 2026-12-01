"""
JARVIS OMEGA - AST Analyzer
Deep AST analysis for code understanding and extraction
"""

import ast
import re
from dataclasses import dataclass, field
from typing import Any, Optional
from pathlib import Path
import hashlib


@dataclass
class CodeElement:
    """Extracted code element"""
    type: str  # function, class, method, module, import, variable
    name: str
    code: str
    language: str
    file_path: str
    start_line: int
    end_line: int
    signature: Optional[str] = None
    docstring: Optional[str] = None
    complexity: Optional[float] = None
    dependencies: list[str] = field(default_factory=list)
    decorators: list[str] = field(default_factory=list)
    is_async: bool = False
    is_generator: bool = False
    is_property: bool = False
    is_static: bool = False
    is_classmethod: bool = False
    parent: Optional[str] = None  # Parent class for methods
    tags: list[str] = field(default_factory=list)


@dataclass
class FileAnalysis:
    """Complete file analysis result"""
    file_path: str
    language: str
    elements: list[CodeElement]
    imports: list[dict]
    complexity: float
    lines_of_code: int
    lines_of_comments: int
    functions_count: int
    classes_count: int
    issues: list[dict] = field(default_factory=list)


class ASTAnalyzer:
    """
    Multi-language AST analyzer.
    Supports Python, JavaScript/TypeScript, and generic regex-based extraction.
    """

    def __init__(self):
        self._js_parser = None  # Would use tree-sitter for JS/TS

    def analyze_file(self, content: str, file_path: str) -> list[CodeElement]:
        """Analyze a file and extract code elements"""
        language = self._detect_language(file_path)

        if language == "python":
            return self._analyze_python(content, file_path)
        elif language in ("javascript", "typescript"):
            return self._analyze_javascript(content, file_path, language)
        else:
            return self._analyze_generic(content, file_path, language)

    def _detect_language(self, file_path: str) -> str:
        """Detect language from file extension"""
        ext = Path(file_path).suffix.lower()
        lang_map = {
            ".py": "python",
            ".js": "javascript",
            ".jsx": "javascript",
            ".ts": "typescript",
            ".tsx": "typescript",
            ".java": "java",
            ".go": "go",
            ".rs": "rust",
            ".cpp": "cpp",
            ".cc": "cpp",
            ".cxx": "cpp",
            ".c": "c",
            ".h": "c",
            ".hpp": "cpp",
            ".cs": "csharp",
            ".rb": "ruby",
            ".php": "php",
            ".swift": "swift",
            ".kt": "kotlin",
            ".scala": "scala",
        }
        return lang_map.get(ext, "unknown")

    def _analyze_python(self, content: str, file_path: str) -> list[CodeElement]:
        """Analyze Python file using AST"""
        elements = []

        try:
            tree = ast.parse(content)
        except SyntaxError as e:
            return [{
                "type": "error",
                "name": "syntax_error",
                "code": f"# Syntax error: {e}",
                "language": "python",
                "file_path": file_path,
                "start_line": e.lineno or 0,
                "end_line": e.lineno or 0,
            }]

        # Extract module docstring
        module_docstring = ast.get_docstring(tree)

        # Visit all nodes
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                elements.append(self._extract_function(node, content, file_path))
            elif isinstance(node, ast.AsyncFunctionDef):
                elem = self._extract_function(node, content, file_path)
                elem.is_async = True
                elements.append(elem)
            elif isinstance(node, ast.ClassDef):
                elements.append(self._extract_class(node, content, file_path))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    elements.append(self._extract_import(alias, content, file_path, node.lineno))
            elif isinstance(node, ast.ImportFrom):
                elements.append(self._extract_import_from(node, content, file_path))

        return elements

    def _extract_function(self, node: ast.FunctionDef, content: str, file_path: str) -> CodeElement:
        """Extract function information"""
        lines = content.splitlines()
        code = "\n".join(lines[node.lineno - 1:node.end_lineno])

        # Get signature
        args = []
        for arg in node.args.args:
            arg_str = arg.arg
            if arg.annotation:
                arg_str += f": {ast.unparse(arg.annotation)}"
            args.append(arg_str)

        if node.args.vararg:
            args.append(f"*{node.args.vararg.arg}")
        if node.args.kwarg:
            args.append(f"**{node.args.kwarg.arg}")

        signature = f"def {node.name}({', '.join(args)})"
        if node.returns:
            signature += f" -> {ast.unparse(node.returns)}"

        # Get decorators
        decorators = [ast.unparse(d) for d in node.decorator_list]

        # Check for async, generator, property, etc.
        is_generator = any(isinstance(n, ast.Yield) or isinstance(n, ast.YieldFrom) for n in ast.walk(node))
        is_property = any(d.id == "property" for d in node.decorator_list if isinstance(d, ast.Name))
        is_static = any(d.id == "staticmethod" for d in node.decorator_list if isinstance(d, ast.Name))
        is_classmethod = any(d.id == "classmethod" for d in node.decorator_list if isinstance(d, ast.Name))

        # Get docstring
        docstring = ast.get_docstring(node)

        # Calculate complexity
        complexity = self._calculate_complexity(node)

        # Extract dependencies (function calls)
        dependencies = self._extract_dependencies(node)

        # Determine tags
        tags = []
        if is_async := isinstance(node, ast.AsyncFunctionDef):
            tags.append("async")
        if is_generator:
            tags.append("generator")
        if is_property:
            tags.append("property")
        if is_static:
            tags.append("staticmethod")
        if is_classmethod:
            tags.append("classmethod")
        if node.name.startswith("_"):
            tags.append("private")
        if node.name.startswith("__") and node.name.endswith("__"):
            tags.append("dunder")

        return CodeElement(
            type="function",
            name=node.name,
            code=code,
            language="python",
            file_path=file_path,
            start_line=node.lineno,
            end_line=node.end_lineno,
            signature=signature,
            docstring=docstring,
            complexity=complexity,
            dependencies=dependencies,
            decorators=decorators,
            is_async=is_async,
            is_generator=is_generator,
            is_property=is_property,
            is_static=is_static,
            is_classmethod=is_classmethod,
            tags=tags,
        )

    def _extract_class(self, node: ast.ClassDef, content: str, file_path: str) -> CodeElement:
        """Extract class information"""
        lines = content.splitlines()
        code = "\n".join(lines[node.lineno - 1:node.end_lineno])

        # Get base classes
        bases = [ast.unparse(b) for b in node.bases]

        # Get decorators
        decorators = [ast.unparse(d) for d in node.decorator_list]

        # Get docstring
        docstring = ast.get_docstring(node)

        # Get methods
        methods = []
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                methods.append(item.name)

        signature = f"class {node.name}"
        if bases:
            signature += f"({', '.join(bases)})"

        # Calculate complexity (sum of method complexities)
        complexity = sum(self._calculate_complexity(m) for m in node.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)))

        return CodeElement(
            type="class",
            name=node.name,
            code=code,
            language="python",
            file_path=file_path,
            start_line=node.lineno,
            end_line=node.end_lineno,
            signature=signature,
            docstring=docstring,
            complexity=complexity,
            dependencies=bases,
            decorators=decorators,
            tags=["class"] + [f"method:{m}" for m in methods],
        )

    def _extract_import(self, alias: ast.alias, content: str, file_path: str, lineno: int) -> CodeElement:
        """Extract import statement"""
        name = alias.name
        if alias.asname:
            name += f" as {alias.asname}"

        return CodeElement(
            type="import",
            name=alias.name,
            code=f"import {name}",
            language="python",
            file_path=file_path,
            start_line=lineno,
            end_line=lineno,
            signature=f"import {name}",
            dependencies=[alias.name],
            tags=["import"],
        )

    def _extract_import_from(self, node: ast.ImportFrom, content: str, file_path: str) -> CodeElement:
        """Extract from ... import statement"""
        module = node.module or ""
        names = [f"{alias.name}" + (f" as {alias.asname}" if alias.asname else "") for alias in node.names]

        code = f"from {module} import {', '.join(names)}"

        return CodeElement(
            type="import",
            name=module,
            code=code,
            language="python",
            file_path=file_path,
            start_line=node.lineno,
            end_line=node.end_lineno,
            signature=code,
            dependencies=[module] + [alias.name for alias in node.names],
            tags=["import", "from_import"],
        )

    def _calculate_complexity(self, node: ast.AST) -> float:
        """Calculate cyclomatic complexity"""
        complexity = 1  # Base complexity

        for child in ast.walk(node):
            if isinstance(child, (ast.If, ast.While, ast.For, ast.AsyncFor)):
                complexity += 1
            elif isinstance(child, ast.ExceptHandler):
                complexity += 1
            elif isinstance(child, (ast.And, ast.Or)):
                complexity += 1
            elif isinstance(child, ast.Try):
                complexity += 1
            elif isinstance(child, ast.With):
                complexity += 1
            elif isinstance(child, ast.ListComp):
                complexity += 1
            elif isinstance(child, ast.DictComp):
                complexity += 1
            elif isinstance(child, ast.SetComp):
                complexity += 1
            elif isinstance(child, ast.GeneratorExp):
                complexity += 1

        return complexity

    def _extract_dependencies(self, node: ast.FunctionDef) -> list[str]:
        """Extract function call dependencies"""
        deps = set()

        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                if isinstance(child.func, ast.Name):
                    deps.add(child.func.id)
                elif isinstance(child.func, ast.Attribute):
                    deps.add(child.func.attr)

        return sorted(deps)

    def _analyze_javascript(self, content: str, file_path: str, language: str) -> list[CodeElement]:
        """Analyze JavaScript/TypeScript using regex (fallback)"""
        elements = []
        lines = content.splitlines()

        # Function declarations
        func_pattern = re.compile(r'^(?:export\s+)?(?:async\s+)?function\s+(\w+)\s*\(([^)]*)\)', re.MULTILINE)
        for match in func_pattern.finditer(content):
            name = match.group(1)
            params = match.group(2).strip()
            start_line = content[:match.start()].count('\n') + 1

            # Find end of function (simplified)
            end_line = self._find_function_end(lines, start_line - 1)
            code = "\n".join(lines[start_line - 1:end_line])

            elements.append(CodeElement(
                type="function",
                name=name,
                code=code,
                language=language,
                file_path=file_path,
                start_line=start_line,
                end_line=end_line,
                signature=f"function {name}({params})",
                tags=["function"],
            ))

        # Arrow functions
        arrow_pattern = re.compile(r'^(?:export\s+)?(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s+)?\(([^)]*)\)\s*=>', re.MULTILINE)
        for match in arrow_pattern.finditer(content):
            name = match.group(1)
            params = match.group(2).strip()
            start_line = content[:match.start()].count('\n') + 1
            end_line = self._find_function_end(lines, start_line - 1)
            code = "\n".join(lines[start_line - 1:end_line])

            elements.append(CodeElement(
                type="function",
                name=name,
                code=code,
                language=language,
                file_path=file_path,
                start_line=start_line,
                end_line=end_line,
                signature=f"const {name} = ({params}) =>",
                tags=["function", "arrow"],
            ))

        # Classes
        class_pattern = re.compile(r'^(?:export\s+)?class\s+(\w+)(?:\s+extends\s+(\w+))?', re.MULTILINE)
        for match in class_pattern.finditer(content):
            name = match.group(1)
            extends = match.group(2)
            start_line = content[:match.start()].count('\n') + 1
            end_line = self._find_class_end(lines, start_line - 1)
            code = "\n".join(lines[start_line - 1:end_line])

            signature = f"class {name}"
            if extends:
                signature += f" extends {extends}"

            elements.append(CodeElement(
                type="class",
                name=name,
                code=code,
                language=language,
                file_path=file_path,
                start_line=start_line,
                end_line=end_line,
                signature=signature,
                dependencies=[extends] if extends else [],
                tags=["class"],
            ))

        # Imports
        import_pattern = re.compile(r'^import\s+(?:(?:\w+)|(?:\{[^}]+\}))\s+from\s+[\'"]([^\'"]+)[\'"]', re.MULTILINE)
        for match in import_pattern.finditer(content):
            module = match.group(1)
            start_line = content[:match.start()].count('\n') + 1
            line = lines[start_line - 1] if start_line <= len(lines) else ""

            elements.append(CodeElement(
                type="import",
                name=module,
                code=line.strip(),
                language=language,
                file_path=file_path,
                start_line=start_line,
                end_line=start_line,
                signature=line.strip(),
                dependencies=[module],
                tags=["import"],
            ))

        return elements

    def _find_function_end(self, lines: list[str], start_idx: int) -> int:
        """Find end line of function (simplified brace matching)"""
        brace_count = 0
        in_function = False

        for i in range(start_idx, len(lines)):
            line = lines[i]
            for char in line:
                if char == '{':
                    brace_count += 1
                    in_function = True
                elif char == '}':
                    brace_count -= 1
                    if in_function and brace_count == 0:
                        return i + 1

        return min(start_idx + 50, len(lines))  # Fallback

    def _find_class_end(self, lines: list[str], start_idx: int) -> int:
        """Find end line of class"""
        return self._find_function_end(lines, start_idx)

    def _analyze_generic(self, content: str, file_path: str, language: str) -> list[CodeElement]:
        """Generic regex-based analysis for unsupported languages"""
        elements = []
        lines = content.splitlines()

        # Generic function pattern
        func_patterns = [
            r'^\s*(?:function|func|def|fn|function)\s+(\w+)\s*\(',
            r'^\s*(?:public|private|protected)?\s*(?:static\s+)?\w+\s+(\w+)\s*\(',  # Java/C#
        ]

        for pattern in func_patterns:
            for i, line in enumerate(lines):
                match = re.match(pattern, line)
                if match:
                    name = match.group(1)
                    elements.append(CodeElement(
                        type="function",
                        name=name,
                        code=line,
                        language=language,
                        file_path=file_path,
                        start_line=i + 1,
                        end_line=i + 1,
                        signature=line.strip(),
                        tags=["function", "generic"],
                    ))

        return elements

    def analyze_file_full(self, content: str, file_path: str) -> FileAnalysis:
        """Full file analysis with metrics"""
        elements = self.analyze_file(content, file_path)
        language = self._detect_language(file_path)
        lines = content.splitlines()

        # Count metrics
        loc = len(lines)
        comment_lines = sum(1 for line in lines if line.strip().startswith(('#', '//', '/*', '*')))
        functions = sum(1 for e in elements if e.type == "function")
        classes = sum(1 for e in elements if e.type == "class")

        # Average complexity
        complexities = [e.complexity for e in elements if e.complexity is not None]
        avg_complexity = sum(complexities) / len(complexities) if complexities else 0

        # Extract imports
        imports = [{"module": e.name, "line": e.start_line} for e in elements if e.type == "import"]

        return FileAnalysis(
            file_path=file_path,
            language=language,
            elements=elements,
            imports=imports,
            complexity=avg_complexity,
            lines_of_code=loc,
            lines_of_comments=comment_lines,
            functions_count=functions,
            classes_count=classes,
        )

    def detect_patterns(self, content: str, file_path: str) -> list[dict]:
        """Detect common design patterns"""
        patterns = []
        elements = self.analyze_file(content, file_path)

        # Check for singleton
        for elem in elements:
            if elem.type == "class":
                if "_instance" in elem.code and "get_instance" in elem.code:
                    patterns.append({"pattern": "singleton", "class": elem.name, "confidence": 0.8})

        # Check for factory
        for elem in elements:
            if elem.type == "function" and ("create" in elem.name.lower() or "factory" in elem.name.lower()):
                patterns.append({"pattern": "factory", "function": elem.name, "confidence": 0.7})

        # Check for observer
        if "subscribe" in content and "notify" in content:
            patterns.append({"pattern": "observer", "confidence": 0.6})

        # Check for decorator
        for elem in elements:
            if elem.type == "function" and elem.decorators:
                patterns.append({"pattern": "decorator", "function": elem.name, "confidence": 0.9})

        return patterns

    def find_security_issues(self, content: str, file_path: str) -> list[dict]:
        """Find potential security issues"""
        issues = []
        lines = content.splitlines()

        # SQL injection patterns
        sql_patterns = [
            r'execute\s*\(\s*f["\']',  # f-string in execute
            r'cursor\.execute\s*\(\s*%',  # % formatting
            r'\.execute\s*\(\s*.*\+.*\)',  # string concatenation
        ]

        for i, line in enumerate(lines):
            for pattern in sql_patterns:
                if re.search(pattern, line):
                    issues.append({
                        "type": "sql_injection",
                        "severity": "high",
                        "line": i + 1,
                        "code": line.strip(),
                        "description": "Possible SQL injection via string formatting",
                    })

        # XSS patterns
        xss_patterns = [
            r'innerHTML\s*=',  # Direct innerHTML assignment
            r'dangerouslySetInnerHTML',  # React dangerouslySetInnerHTML
        ]

        for i, line in enumerate(lines):
            for pattern in xss_patterns:
                if re.search(pattern, line):
                    issues.append({
                        "type": "xss",
                        "severity": "high",
                        "line": i + 1,
                        "code": line.strip(),
                        "description": "Possible XSS via direct HTML injection",
                    })

        # Hardcoded secrets
        secret_patterns = [
            (r'(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*["\'][^"\']{8,}', "hardcoded_secret"),
            (r'(?i)(aws[_-]?access[_-]?key|aws[_-]?secret)', "aws_credentials"),
        ]

        for i, line in enumerate(lines):
            for pattern, issue_type in secret_patterns:
                if re.search(pattern, line):
                    issues.append({
                        "type": issue_type,
                        "severity": "critical",
                        "line": i + 1,
                        "code": line.strip()[:50] + "...",
                        "description": f"Possible hardcoded {issue_type.replace('_', ' ')}",
                    })

        return issues

    def generate_docstring(self, element: CodeElement) -> str:
        """Generate docstring for a code element"""
        if element.docstring:
            return element.docstring

        if element.type == "function":
            # Generate from signature
            params = re.findall(r'(\w+)(?:\s*:\s*\w+)?', element.signature or "")
            param_docs = "\n".join([f"    {p}: Description of {p}" for p in params if p not in ('self', 'cls')])

            return f"""{element.name} - Auto-generated docstring

Args:
{param_docs}

Returns:
    Description of return value

Example:
    {element.name}(...)"""

        elif element.type == "class":
            return f"""{element.name} - Auto-generated docstring

Class representing {element.name.lower().replace('_', ' ')}.

Attributes:
    List key attributes here

Example:
    obj = {element.name}()"""

        return f"# {element.name} - No docstring available"

    def get_call_graph(self, elements: list[CodeElement]) -> dict[str, list[str]]:
        """Build call graph from elements"""
        graph = {}

        # Map function names to elements
        func_map = {e.name: e for e in elements if e.type == "function"}

        for elem in elements:
            if elem.type == "function" and elem.dependencies:
                calls = []
                for dep in elem.dependencies:
                    if dep in func_map:
                        calls.append(dep)
                if calls:
                    graph[elem.name] = calls

        return graph


# Global analyzer instance
_analyzer: Optional[ASTAnalyzer] = None


def get_ast_analyzer() -> ASTAnalyzer:
    """Get or create global AST analyzer"""
    global _analyzer
    if _analyzer is None:
        _analyzer = ASTAnalyzer()
    return _analyzer