"""
AST Analyzer Tool
=================
Deep AST analysis for Python code: complexity, patterns, security issues, documentation.
"""

import ast
import re
import os
from pathlib import Path
from typing import List, Dict, Any, Optional, Set, Tuple
from dataclasses import dataclass, field
from enum import Enum
from collections import defaultdict

from backend.tools.base import Tool, ToolResult, register_tool, get_tool_registry


class PatternType(str, Enum):
    """Design pattern types"""
    SINGLETON = "singleton"
    FACTORY = "factory"
    OBSERVER = "observer"
    DECORATOR = "decorator"
    STRATEGY = "strategy"
    BUILDER = "builder"
    ADAPTER = "adapter"
    FACADE = "facade"
    PROXY = "proxy"
    COMMAND = "command"
    TEMPLATE_METHOD = "template_method"
    VISITOR = "visitor"
    STATE = "state"


class AntiPatternType(str, Enum):
    """Anti-pattern types"""
    GOD_CLASS = "god_class"
    SPAGHETTI_CODE = "spaghetti_code"
    COPY_PASTE = "copy_paste"
    LONG_METHOD = "long_method"
    LARGE_CLASS = "large_class"
    FEATURE_ENVY = "feature_envy"
    DATA_CLASS = "data_class"
    SHOTGUN_SURGERY = "shotgun_surgery"
    DIVERGENT_CHANGE = "divergent_change"


class SecurityIssueType(str, Enum):
    """Security issue types"""
    SQL_INJECTION = "sql_injection"
    XSS = "xss"
    PATH_TRAVERSAL = "path_traversal"
    COMMAND_INJECTION = "command_injection"
    HARDCODED_SECRET = "hardcoded_secret"
    INSECURE_DESERIALIZATION = "insecure_deserialization"
    WEAK_CRYPTO = "weak_crypto"
    MISSING_AUTH = "missing_auth"
    INSECURE_RANDOM = "insecure_random"
    DEBUG_ENABLED = "debug_enabled"


@dataclass
class CodeMetrics:
    """Code complexity metrics"""
    cyclomatic_complexity: int = 1
    cognitive_complexity: int = 0
    lines_of_code: int = 0
    lines_of_comments: int = 0
    nesting_depth: int = 0
    parameter_count: int = 0
    return_statements: int = 0
    local_variables: int = 0


@dataclass
class FunctionInfo:
    """Function analysis result"""
    name: str
    qualified_name: str
    file_path: str
    line_start: int
    line_end: int
    signature: str
    docstring: Optional[str]
    metrics: CodeMetrics
    complexity: int
    calls: List[str]
    called_by: List[str] = field(default_factory=list)
    decorators: List[str] = field(default_factory=list)
    is_async: bool = False
    is_method: bool = False
    class_name: Optional[str] = None
    parameters: List[Dict[str, Any]] = field(default_factory=list)
    returns: Optional[str] = None
    raises: List[str] = field(default_factory=list)
    patterns: List[PatternType] = field(default_factory=list)
    anti_patterns: List[AntiPatternType] = field(default_factory=list)
    security_issues: List[SecurityIssueType] = field(default_factory=list)
    suggestions: List[str] = field(default_factory=list)


@dataclass
class ClassInfo:
    """Class analysis result"""
    name: str
    qualified_name: str
    file_path: str
    line_start: int
    line_end: int
    docstring: Optional[str]
    bases: List[str]
    methods: List[FunctionInfo]
    attributes: List[str]
    decorators: List[str]
    metrics: CodeMetrics
    patterns: List[PatternType] = field(default_factory=list)
    anti_patterns: List[AntiPatternType] = field(default_factory=list)
    is_abstract: bool = False
    is_dataclass: bool = False
    is_protocol: bool = False


@dataclass
class ModuleInfo:
    """Module analysis result"""
    name: str
    file_path: str
    docstring: Optional[str]
    imports: List[Dict[str, Any]]
    functions: List[FunctionInfo]
    classes: List[ClassInfo]
    constants: List[str]
    metrics: CodeMetrics


@dataclass
class SecurityFinding:
    """Security analysis finding"""
    type: SecurityIssueType
    severity: str  # critical, high, medium, low
    file_path: str
    line: int
    message: str
    code_snippet: str
    recommendation: str
    cwe_id: Optional[str] = None
    owasp_category: Optional[str] = None


class ASTAnalyzer:
    """Deep AST analyzer for Python code"""

    # Security patterns to detect
    SECURITY_PATTERNS = {
        SecurityIssueType.SQL_INJECTION: [
            r"cursor\.execute\s*\(\s*[\"'].*%.*[\"']",
            r"\.execute\s*\(\s*f[\"'].*\{.*\}[\"']",
            r"\.executemany\s*\(\s*[\"'].*%.*[\"']",
        ],
        SecurityIssueType.COMMAND_INJECTION: [
            r"os\.system\s*\(",
            r"subprocess\.(run|call|Popen)\s*\([^)]*shell\s*=\s*True",
            r"subprocess\.(run|call|Popen)\s*\([^)]*f[\"'].*\{.*\}[\"']",
        ],
        SecurityIssueType.PATH_TRAVERSAL: [
            r"open\s*\(\s*[^)]*\.\./",
            r"os\.path\.join\s*\([^)]*\.\./",
            r"pathlib\.Path\s*\([^)]*\.\./",
        ],
        SecurityIssueType.HARDCODED_SECRET: [
            r"(password|secret|api_key|token|private_key)\s*=\s*[\"'][^\"']{8,}[\"']",
            r"(PASSWORD|SECRET|API_KEY|TOKEN)\s*=\s*[\"'][^\"']{8,}[\"']",
        ],
        SecurityIssueType.WEAK_CRYPTO: [
            r"hashlib\.md5\s*\(",
            r"hashlib\.sha1\s*\(",
            r"Crypto\.Cipher\.DES",
            r"Crypto\.Cipher\.ARC4",
        ],
        SecurityIssueType.INSECURE_DESERIALIZATION: [
            r"pickle\.loads\s*\(",
            r"pickle\.load\s*\(",
            r"yaml\.load\s*\(",
            r"marshal\.loads\s*\(",
        ],
        SecurityIssueType.INSECURE_RANDOM: [
            r"random\.random\s*\(",
            r"random\.randint\s*\(",
            r"random\.choice\s*\(",
        ],
        SecurityIssueType.DEBUG_ENABLED: [
            r"DEBUG\s*=\s*True",
            r"debug\s*=\s*True",
            r"app\.run\s*\([^)]*debug\s*=\s*True",
        ],
    }

    def __init__(self):
        self._visited_nodes = set()

    def analyze_file(self, file_path: str) -> ModuleInfo:
        """Analyze a single Python file"""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))

        # Extract module info
        module = ModuleInfo(
            name=path.stem,
            file_path=str(path),
            docstring=ast.get_docstring(tree),
            imports=[],
            functions=[],
            classes=[],
            constants=[],
            metrics=CodeMetrics(),
        )

        # Calculate module metrics
        lines = source.splitlines()
        module.metrics.lines_of_code = len([l for l in lines if l.strip() and not l.strip().startswith("#")])
        module.metrics.lines_of_comments = len([l for l in lines if l.strip().startswith("#")])

        # Extract imports
        module.imports = self._extract_imports(tree)

        # Extract constants (module-level assignments)
        module.constants = self._extract_constants(tree)

        # Extract functions and classes
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                func_info = self._analyze_function(node, source, str(path), module.name)
                module.functions.append(func_info)
            elif isinstance(node, ast.ClassDef):
                class_info = self._analyze_class(node, source, str(path), module.name)
                module.classes.append(class_info)

        # Cross-reference calls
        self._resolve_calls(module)

        return module

    def _extract_imports(self, tree: ast.AST) -> List[Dict[str, Any]]:
        """Extract all imports from module"""
        imports = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append({
                        "type": "import",
                        "module": alias.name,
                        "alias": alias.asname,
                        "line": node.lineno,
                    })
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                for alias in node.names:
                    imports.append({
                        "type": "from_import",
                        "module": module,
                        "name": alias.name,
                        "alias": alias.asname,
                        "level": node.level,
                        "line": node.lineno,
                    })
        return imports

    def _extract_constants(self, tree: ast.AST) -> List[str]:
        """Extract module-level constants"""
        constants = []
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        # Check if uppercase (convention for constants)
                        if target.id.isupper() or target.id.startswith("_"):
                            constants.append(target.id)
        return constants

    def _analyze_function(
        self,
        node: ast.FunctionDef,
        source: str,
        file_path: str,
        module_name: str,
        class_name: Optional[str] = None,
    ) -> FunctionInfo:
        """Analyze a function/method"""
        lines = source.splitlines()
        start_line = node.lineno
        end_line = node.end_lineno if hasattr(node, "end_lineno") else start_line

        # Get source code
        func_source = "\n".join(lines[start_line - 1:end_line])

        # Docstring
        docstring = ast.get_docstring(node)

        # Signature
        signature = self._build_signature(node)

        # Parameters
        parameters = []
        for arg in node.args.args:
            param = {"name": arg.arg, "annotation": None}
            if arg.annotation:
                param["annotation"] = ast.unparse(arg.annotation) if hasattr(ast, "unparse") else str(arg.annotation)
            parameters.append(param)

        # Returns
        returns = None
        if node.returns:
            returns = ast.unparse(node.returns) if hasattr(ast, "unparse") else str(node.returns)

        # Decorators
        decorators = []
        for dec in node.decorator_list:
            if isinstance(dec, ast.Name):
                decorators.append(dec.id)
            elif isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name):
                decorators.append(dec.func.id)
            else:
                decorators.append(ast.unparse(dec) if hasattr(ast, "unparse") else str(dec))

        # Metrics
        metrics = self._calculate_metrics(node, func_source)

        # Calls
        calls = self._extract_calls(node)

        # Raises
        raises = self._extract_raises(node)

        # Qualified name
        qual_name = f"{module_name}.{class_name}.{node.name}" if class_name else f"{module_name}.{node.name}"

        # Detect patterns
        patterns = self._detect_patterns(node, func_source)
        anti_patterns = self._detect_anti_patterns(node, func_source, metrics)
        security_issues = self._detect_security_issues(node, func_source, start_line, lines)
        suggestions = self._generate_suggestions(node, metrics, patterns, anti_patterns, security_issues)

        return FunctionInfo(
            name=node.name,
            qualified_name=qual_name,
            file_path=file_path,
            line_start=start_line,
            line_end=end_line,
            signature=signature,
            docstring=docstring,
            metrics=metrics,
            complexity=metrics.cyclomatic_complexity,
            calls=calls,
            decorators=decorators,
            is_async=isinstance(node, ast.AsyncFunctionDef),
            is_method=class_name is not None,
            class_name=class_name,
            parameters=parameters,
            returns=returns,
            raises=raises,
            patterns=patterns,
            anti_patterns=anti_patterns,
            security_issues=security_issues,
            suggestions=suggestions,
        )

    def _analyze_class(
        self,
        node: ast.ClassDef,
        source: str,
        file_path: str,
        module_name: str,
    ) -> ClassInfo:
        """Analyze a class"""
        lines = source.splitlines()
        start_line = node.lineno
        end_line = node.end_lineno if hasattr(node, "end_lineno") else start_line

        class_source = "\n".join(lines[start_line - 1:end_line])
        docstring = ast.get_docstring(node)

        # Bases
        bases = []
        for base in node.bases:
            if isinstance(base, ast.Name):
                bases.append(base.id)
            else:
                bases.append(ast.unparse(base) if hasattr(ast, "unparse") else str(base))

        # Decorators
        decorators = []
        for dec in node.decorator_list:
            if isinstance(dec, ast.Name):
                decorators.append(dec.id)
            elif isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name):
                decorators.append(dec.func.id)
            else:
                decorators.append(ast.unparse(dec) if hasattr(ast, "unparse") else str(dec))

        # Methods and attributes
        methods = []
        attributes = []

        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                method = self._analyze_function(item, source, file_path, module_name, node.name)
                methods.append(method)
            elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                attributes.append(item.target.id)
            elif isinstance(item, ast.Assign):
                for target in item.targets:
                    if isinstance(target, ast.Name) and not target.id.startswith("__"):
                        attributes.append(target.id)

        # Metrics
        metrics = CodeMetrics()
        metrics.lines_of_code = len([l for l in class_source.splitlines() if l.strip() and not l.strip().startswith("#")])
        metrics.cyclomatic_complexity = sum(m.cyclomatic_complexity for m in methods)

        # Check for dataclass, protocol
        is_dataclass = "dataclass" in decorators
        is_protocol = any("Protocol" in base for base in bases)

        # Detect patterns
        patterns = self._detect_class_patterns(node, class_source, methods)
        anti_patterns = self._detect_class_anti_patterns(node, class_source, methods, metrics)

        return ClassInfo(
            name=node.name,
            qualified_name=f"{module_name}.{node.name}",
            file_path=file_path,
            line_start=start_line,
            line_end=end_line,
            docstring=docstring,
            bases=bases,
            methods=methods,
            attributes=attributes,
            decorators=decorators,
            metrics=metrics,
            patterns=patterns,
            anti_patterns=anti_patterns,
            is_dataclass=is_dataclass,
            is_protocol=is_protocol,
        )

    def _build_signature(self, node: ast.FunctionDef) -> str:
        """Build function signature string"""
        parts = []
        if isinstance(node, ast.AsyncFunctionDef):
            parts.append("async")

        parts.append("def")
        parts.append(node.name + "(")

        args = []
        for arg in node.args.posonlyargs:
            args.append(arg.arg + "/")
        for arg in node.args.args:
            args.append(arg.arg)
        if node.args.vararg:
            args.append("*" + node.args.vararg.arg)
        for arg in node.args.kwonlyargs:
            args.append(arg.arg)
        if node.args.kwarg:
            args.append("**" + node.args.kwarg.arg)

        parts.append(", ".join(args))
        parts.append(")")

        if node.returns:
            parts.append(" -> " + (ast.unparse(node.returns) if hasattr(ast, "unparse") else str(node.returns)))

        return " ".join(parts)

    def _calculate_metrics(self, node: ast.FunctionDef, source: str) -> CodeMetrics:
        """Calculate code metrics"""
        metrics = CodeMetrics()

        # Cyclomatic complexity
        complexity = 1
        for child in ast.walk(node):
            if isinstance(child, (ast.If, ast.While, ast.For, ast.AsyncFor)):
                complexity += 1
            elif isinstance(child, ast.ExceptHandler):
                complexity += 1
            elif isinstance(child, ast.BoolOp):
                complexity += len(child.values) - 1
            elif isinstance(child, (ast.Try, ast.With, ast.AsyncWith)):
                complexity += 1
        metrics.cyclomatic_complexity = complexity

        # Cognitive complexity (simplified)
        cognitive = 0
        nesting = 0
        for child in ast.walk(node):
            if isinstance(child, (ast.If, ast.While, ast.For, ast.AsyncFor, ast.Try, ast.With, ast.AsyncWith)):
                nesting += 1
                cognitive += nesting
            elif isinstance(child, ast.ExceptHandler):
                nesting += 1
                cognitive += nesting
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if child != node:  # Nested functions
                    nesting += 1
        metrics.cognitive_complexity = cognitive
        metrics.nesting_depth = nesting

        # Lines of code
        lines = source.splitlines()
        metrics.lines_of_code = len([l for l in lines if l.strip() and not l.strip().startswith("#")])

        # Parameters
        metrics.parameter_count = len(node.args.args) + len(node.args.kwonlyargs)
        if node.args.vararg:
            metrics.parameter_count += 1
        if node.args.kwarg:
            metrics.parameter_count += 1

        # Returns
        metrics.return_statements = len([n for n in ast.walk(node) if isinstance(n, ast.Return)])

        # Local variables (assignments)
        metrics.local_variables = len([n for n in ast.walk(node) if isinstance(n, ast.Assign)])

        return metrics

    def _extract_calls(self, node: ast.AST) -> List[str]:
        """Extract function calls"""
        calls = []
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                if isinstance(child.func, ast.Name):
                    calls.append(child.func.id)
                elif isinstance(child.func, ast.Attribute):
                    calls.append(child.func.attr)
        return list(set(calls))

    def _extract_raises(self, node: ast.AST) -> List[str]:
        """Extract raised exceptions"""
        raises = []
        for child in ast.walk(node):
            if isinstance(child, ast.Raise) and child.exc:
                if isinstance(child.exc, ast.Call) and isinstance(child.exc.func, ast.Name):
                    raises.append(child.exc.func.id)
                elif isinstance(child.exc, ast.Name):
                    raises.append(child.exc.id)
        return list(set(raises))

    def _detect_patterns(self, node: ast.FunctionDef, source: str) -> List[PatternType]:
        """Detect design patterns in function"""
        patterns = []

        # Decorator pattern
        if any(d in ["property", "classmethod", "staticmethod"] for d in [d.id if isinstance(d, ast.Name) else "" for d in node.decorator_list]):
            patterns.append(PatternType.DECORATOR)

        # Template method (abstract method with implementation)
        if "raise NotImplementedError" in source:
            patterns.append(PatternType.TEMPLATE_METHOD)

        # Strategy (function takes callable parameter)
        for arg in node.args.args:
            if arg.annotation:
                ann = ast.unparse(arg.annotation) if hasattr(ast, "unparse") else str(arg.annotation)
                if "Callable" in ann or "Protocol" in ann:
                    patterns.append(PatternType.STRATEGY)
                    break

        return patterns

    def _detect_anti_patterns(
        self,
        node: ast.FunctionDef,
        source: str,
        metrics: CodeMetrics,
    ) -> List[AntiPatternType]:
        """Detect anti-patterns in function"""
        anti_patterns = []

        # Long method
        if metrics.lines_of_code > 50:
            anti_patterns.append(AntiPatternType.LONG_METHOD)

        # High complexity
        if metrics.cyclomatic_complexity > 10:
            anti_patterns.append(AntiPatternType.SPAGHETTI_CODE)

        # Too many parameters
        if metrics.parameter_count > 7:
            anti_patterns.append(AntiPatternType.LONG_METHOD)

        # Deep nesting
        if metrics.nesting_depth > 4:
            anti_patterns.append(AntiPatternType.SPAGHETTI_CODE)

        return anti_patterns

    def _detect_class_patterns(
        self,
        node: ast.ClassDef,
        source: str,
        methods: List[FunctionInfo],
    ) -> List[PatternType]:
        """Detect design patterns in class"""
        patterns = []

        # Singleton
        if "__new__" in [m.name for m in methods]:
            patterns.append(PatternType.SINGLETON)

        # Factory
        factory_methods = [m for m in methods if m.name.startswith("create_") or m.name.startswith("make_")]
        if factory_methods:
            patterns.append(PatternType.FACTORY)

        # Builder
        builder_methods = [m for m in methods if m.name.startswith("build") or m.name.startswith("with_")]
        if len(builder_methods) > 1:
            patterns.append(PatternType.BUILDER)

        # Observer
        if any("subscribe" in m.name or "notify" in m.name or "observer" in m.name.lower() for m in methods):
            patterns.append(PatternType.OBSERVER)

        # Adapter
        if "adapt" in source.lower() or "wrap" in source.lower():
            patterns.append(PatternType.ADAPTER)

        return patterns

    def _detect_class_anti_patterns(
        self,
        node: ast.ClassDef,
        source: str,
        methods: List[FunctionInfo],
        metrics: CodeMetrics,
    ) -> List[AntiPatternType]:
        """Detect class-level anti-patterns"""
        anti_patterns = []

        # God class
        if len(methods) > 20 or metrics.lines_of_code > 500:
            anti_patterns.append(AntiPatternType.GOD_CLASS)

        # Data class (only data, no behavior)
        if len(methods) <= 2 and len(node.body) > 0:
            has_behavior = any(
                not m.name.startswith("__") and m.name not in ("__init__", "__repr__", "__str__", "__eq__")
                for m in methods
            )
            if not has_behavior:
                anti_patterns.append(AntiPatternType.DATA_CLASS)

        # Large class
        if len(methods) > 15:
            anti_patterns.append(AntiPatternType.LARGE_CLASS)

        return anti_patterns

    def _detect_security_issues(
        self,
        node: ast.FunctionDef,
        source: str,
        start_line: int,
        lines: List[str],
    ) -> List[SecurityIssueType]:
        """Detect security issues in function"""
        issues = []

        for issue_type, patterns in self.SECURITY_PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, source, re.IGNORECASE):
                    issues.append(issue_type)
                    break

        return issues

    def _generate_suggestions(
        self,
        node: ast.FunctionDef,
        metrics: CodeMetrics,
        patterns: List[PatternType],
        anti_patterns: List[AntiPatternType],
        security_issues: List[SecurityIssueType],
    ) -> List[str]:
        """Generate improvement suggestions"""
        suggestions = []

        if metrics.cyclomatic_complexity > 10:
            suggestions.append(f"High cyclomatic complexity ({metrics.cyclomatic_complexity}). Consider breaking into smaller functions.")

        if metrics.cognitive_complexity > 20:
            suggestions.append(f"High cognitive complexity ({metrics.cognitive_complexity}). Simplify conditional logic.")

        if metrics.nesting_depth > 4:
            suggestions.append(f"Deep nesting ({metrics.nesting_depth} levels). Use early returns or extract methods.")

        if metrics.parameter_count > 7:
            suggestions.append(f"Too many parameters ({metrics.parameter_count}). Consider using a dataclass or builder pattern.")

        if metrics.lines_of_code > 50:
            suggestions.append(f"Long method ({metrics.lines_of_code} lines). Extract logical blocks into separate functions.")

        if AntiPatternType.LONG_METHOD in anti_patterns:
            suggestions.append("Method is too long. Extract cohesive functionality into separate methods.")

        if AntiPatternType.SPAGHETTI_CODE in anti_patterns:
            suggestions.append("Complex control flow detected. Consider restructuring with guard clauses.")

        if security_issues:
            suggestions.append(f"Security issues detected: {', '.join(s.value for s in security_issues)}. Review and fix.")

        if not patterns and not anti_patterns and metrics.cyclomatic_complexity <= 5:
            suggestions.append("Code looks clean and well-structured!")

        return suggestions

    def _resolve_calls(self, module: ModuleInfo):
        """Resolve cross-references between functions"""
        # Build call graph
        func_by_name = {}
        for func in module.functions:
            func_by_name[func.qualified_name] = func
        for cls in module.classes:
            for method in cls.methods:
                func_by_name[method.qualified_name] = method

        # Resolve calls
        for func in module.functions:
            resolved_calls = []
            for call in func.calls:
                # Try to find in module
                for qual_name, target_func in func_by_name.items():
                    if target_func.name == call or qual_name.endswith(f".{call}"):
                        resolved_calls.append(qual_name)
                        target_func.called_by.append(func.qualified_name)
                        break
                else:
                    resolved_calls.append(call)  # External call
            func.calls = resolved_calls

    def analyze_directory(self, dir_path: str) -> List[ModuleInfo]:
        """Analyze all Python files in directory"""
        modules = []
        for path in Path(dir_path).rglob("*.py"):
            if any(skip in path.parts for skip in [".git", "__pycache__", ".venv", "venv", "node_modules"]):
                continue
            try:
                modules.append(self.analyze_file(str(path)))
            except Exception as e:
                print(f"Failed to analyze {path}: {e}")
        return modules


class ASTAnalyzerTool(Tool):
    """Tool for AST analysis"""

    def __init__(self):
        super().__init__()
        self.name = "ast_analyze"
        self.description = "Analyze Python code with AST: metrics, patterns, security, suggestions"
        self.analyzer = ASTAnalyzer()

    async def execute(
        self,
        path: str,
        include_patterns: bool = True,
        include_security: bool = True,
        include_suggestions: bool = True,
        _context: Any = None
    ) -> ToolResult:
        """Analyze a file or directory"""
        try:
            path_obj = Path(path)
            if not path_obj.exists():
                return ToolResult.error_result(f"Path not found: {path}")

            if path_obj.is_file():
                module = self.analyzer.analyze_file(str(path_obj))
                return ToolResult.success_result(
                    f"Analyzed {module.name}",
                    self._module_to_dict(module, include_patterns, include_security, include_suggestions)
                )
            elif path_obj.is_dir():
                modules = self.analyzer.analyze_directory(str(path_obj))
                return ToolResult.success_result(
                    f"Analyzed {len(modules)} files",
                    {
                        "files": len(modules),
                        "modules": [
                            self._module_to_dict(m, include_patterns, include_security, include_suggestions)
                            for m in modules
                        ]
                    }
                )
            else:
                return ToolResult.error_result(f"Path is not a file or directory: {path}")

        except Exception as e:
            return ToolResult.error_result(f"Analysis failed: {e}")

    def _module_to_dict(
        self,
        module: ModuleInfo,
        include_patterns: bool,
        include_security: bool,
        include_suggestions: bool,
    ) -> Dict[str, Any]:
        """Convert module to dict"""
        result = {
            "name": module.name,
            "file": module.file_path,
            "docstring": module.docstring,
            "imports": module.imports,
            "constants": module.constants,
            "metrics": {
                "loc": module.metrics.lines_of_code,
                "comments": module.metrics.lines_of_comments,
            },
            "functions": [],
            "classes": [],
        }

        for func in module.functions:
            func_dict = {
                "name": func.name,
                "qualified_name": func.qualified_name,
                "signature": func.signature,
                "docstring": func.docstring,
                "line_start": func.line_start,
                "line_end": func.line_end,
                "is_async": func.is_async,
                "is_method": func.is_method,
                "class_name": func.class_name,
                "parameters": func.parameters,
                "returns": func.returns,
                "raises": func.raises,
                "calls": func.calls,
                "called_by": func.called_by,
                "decorators": func.decorators,
                "metrics": {
                    "cyclomatic": func.metrics.cyclomatic_complexity,
                    "cognitive": func.metrics.cognitive_complexity,
                    "loc": func.metrics.lines_of_code,
                    "nesting": func.metrics.nesting_depth,
                    "params": func.metrics.parameter_count,
                    "returns": func.metrics.return_statements,
                },
            }
            if include_patterns:
                func_dict["patterns"] = [p.value for p in func.patterns]
                func_dict["anti_patterns"] = [p.value for p in func.anti_patterns]
            if include_security:
                func_dict["security_issues"] = [s.value for s in func.security_issues]
            if include_suggestions:
                func_dict["suggestions"] = func.suggestions
            result["functions"].append(func_dict)

        for cls in module.classes:
            cls_dict = {
                "name": cls.name,
                "qualified_name": cls.qualified_name,
                "docstring": cls.docstring,
                "line_start": cls.line_start,
                "line_end": cls.line_end,
                "bases": cls.bases,
                "decorators": cls.decorators,
                "attributes": cls.attributes,
                "is_dataclass": cls.is_dataclass,
                "is_protocol": cls.is_protocol,
                "metrics": {
                    "loc": cls.metrics.lines_of_code,
                    "complexity": cls.metrics.cyclomatic_complexity,
                },
                "methods": [
                    {
                        "name": m.name,
                        "signature": m.signature,
                        "metrics": {
                            "cyclomatic": m.metrics.cyclomatic_complexity,
                            "loc": m.metrics.lines_of_code,
                        },
                    }
                    for m in cls.methods
                ],
            }
            if include_patterns:
                cls_dict["patterns"] = [p.value for p in cls.patterns]
                cls_dict["anti_patterns"] = [p.value for p in cls.anti_patterns]
            result["classes"].append(cls_dict)

        return result


def register_ast_tools():
    """Register AST analysis tools"""
    registry = get_tool_registry()
    registry.register(ASTAnalyzerTool(), category="analysis")