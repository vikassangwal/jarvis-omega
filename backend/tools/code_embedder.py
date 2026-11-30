"""
Code Embedder Tool
==================
Extracts code elements using tree-sitter and indexes them in CodeMemory.
"""

import os
import ast
import re
from pathlib import Path
from typing import List, Dict, Any, Optional, Set
from dataclasses import dataclass

try:
    import tree_sitter
    from tree_sitter import Language, Parser
    TREE_SITTER_AVAILABLE = True
except ImportError:
    TREE_SITTER_AVAILABLE = False

from backend.memory.code_memory import CodeMemory, CodeElement, CodeElementType
from backend.tools.base import Tool, ToolResult, register_tool, get_tool_registry


# Language configurations
SUPPORTED_LANGUAGES = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "typescript",
    ".jsx": "javascript",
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
    ".cs": "c_sharp",
    ".rb": "ruby",
    ".php": "php",
}


@dataclass
class ExtractedElement:
    """Extracted code element before embedding"""
    type: CodeElementType
    name: str
    qualified_name: str
    file_path: str
    line_start: int
    line_end: int
    source_code: str
    docstring: Optional[str] = None
    signature: Optional[str] = None
    complexity: int = 0
    dependencies: List[str] = None
    metadata: Dict[str, Any] = None

    def __post_init__(self):
        if self.dependencies is None:
            self.dependencies = []
        if self.metadata is None:
            self.metadata = {}


class CodeEmbedder:
    """Extracts and indexes code elements from files"""

    def __init__(self, code_memory: CodeMemory):
        self.code_memory = code_memory
        self._parsers: Dict[str, Parser] = {}
        self._init_parsers()

    def _init_parsers(self):
        """Initialize tree-sitter parsers for supported languages"""
        if not TREE_SITTER_AVAILABLE:
            print("⚠️ tree-sitter not available, using AST fallback")
            return

        # Note: In production, you'd load pre-built language libraries
        # For now, we use AST-based parsing as fallback
        pass

    def get_parser(self, language: str) -> Optional[Parser]:
        """Get parser for language"""
        if language in self._parsers:
            return self._parsers[language]
        return None

    async def index_file(self, file_path: str) -> int:
        """Index a single file"""
        path = Path(file_path)
        if not path.exists():
            return 0

        # Determine language
        language = SUPPORTED_LANGUAGES.get(path.suffix.lower())
        if not language:
            return 0

        # Read source
        try:
            source = path.read_text(encoding="utf-8")
        except Exception as e:
            print(f"Failed to read {file_path}: {e}")
            return 0

        # Extract elements
        if language == "python":
            elements = self._extract_python(source, str(path))
        else:
            # Generic extraction for other languages
            elements = self._extract_generic(source, str(path), language)

        if not elements:
            return 0

        # Convert to CodeElement and index
        code_elements = []
        for ext in elements:
            code_elements.append(CodeElement(
                id=self.code_memory._generate_id(ext.file_path, ext.qualified_name),
                type=ext.type,
                name=ext.name,
                qualified_name=ext.qualified_name,
                file_path=ext.file_path,
                line_start=ext.line_start,
                line_end=ext.line_end,
                source_code=ext.source_code,
                docstring=ext.docstring,
                signature=ext.signature,
                complexity=ext.complexity,
                dependencies=ext.dependencies,
                metadata=ext.metadata,
            ))

        return await self.code_memory.index_elements(code_elements)

    async def index_directory(
        self,
        dir_path: str,
        pattern: str = "**/*",
        exclude_dirs: Optional[Set[str]] = None,
    ) -> Dict[str, int]:
        """Index all supported files in a directory"""
        if exclude_dirs is None:
            exclude_dirs = {
                ".git", "__pycache__", "node_modules", ".venv", "venv",
                "dist", "build", ".pytest_cache", ".mypy_cache",
                "target", "bin", "obj", ".idea", ".vscode",
            }

        path = Path(dir_path)
        if not path.exists():
            return {"total": 0, "indexed": 0, "failed": 0}

        results = {"total": 0, "indexed": 0, "failed": 0}

        for file_path in path.glob(pattern):
            if not file_path.is_file():
                continue

            # Check if in excluded directory
            if any(excl in file_path.parts for excl in exclude_dirs):
                continue

            # Check if supported language
            if file_path.suffix.lower() not in SUPPORTED_LANGUAGES:
                continue

            results["total"] += 1
            try:
                count = await self.index_file(str(file_path))
                if count > 0:
                    results["indexed"] += count
                else:
                    results["failed"] += 1
            except Exception as e:
                print(f"Failed to index {file_path}: {e}")
                results["failed"] += 1

        return results

    def _extract_python(self, source: str, file_path: str) -> List[ExtractedElement]:
        """Extract Python code elements using AST"""
        elements = []

        try:
            tree = ast.parse(source)
        except SyntaxError:
            return elements

        lines = source.splitlines()
        module_name = Path(file_path).stem

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                elements.append(self._extract_python_function(node, lines, module_name, file_path))
            elif isinstance(node, ast.AsyncFunctionDef):
                elements.append(self._extract_python_function(node, lines, module_name, file_path, is_async=True))
            elif isinstance(node, ast.ClassDef):
                elements.append(self._extract_python_class(node, lines, module_name, file_path))

        return elements

    def _extract_python_function(
        self,
        node: ast.FunctionDef,
        lines: List[str],
        module_name: str,
        file_path: str,
        is_async: bool = False,
    ) -> ExtractedElement:
        """Extract function details"""
        # Get source code
        start = node.lineno - 1
        end = node.end_lineno if hasattr(node, "end_lineno") else start + 1
        source_code = "\n".join(lines[start:end])

        # Get docstring
        docstring = ast.get_docstring(node)

        # Build signature
        args = []
        for arg in node.args.args:
            args.append(arg.arg)
        if node.args.vararg:
            args.append(f"*{node.args.vararg.arg}")
        if node.args.kwarg:
            args.append(f"**{node.args.kwarg.arg}")

        signature = f"{'async ' if is_async else ''}{node.name}({', '.join(args)})"

        # Calculate complexity (simplified)
        complexity = self._calculate_complexity(node)

        # Get dependencies (calls)
        dependencies = self._extract_calls(node)

        return ExtractedElement(
            type=CodeElementType.FUNCTION,
            name=node.name,
            qualified_name=f"{module_name}.{node.name}",
            file_path=file_path,
            line_start=node.lineno,
            line_end=end,
            source_code=source_code,
            docstring=docstring,
            signature=signature,
            complexity=complexity,
            dependencies=dependencies,
            metadata={"is_async": is_async},
        )

    def _extract_python_class(
        self,
        node: ast.ClassDef,
        lines: List[str],
        module_name: str,
        file_path: str,
    ) -> ExtractedElement:
        """Extract class details"""
        start = node.lineno - 1
        end = node.end_lineno if hasattr(node, "end_lineno") else start + 1
        source_code = "\n".join(lines[start:end])

        docstring = ast.get_docstring(node)

        # Base classes
        bases = [base.id if isinstance(base, ast.Name) else str(base) for base in node.bases]

        signature = f"class {node.name}"
        if bases:
            signature += f"({', '.join(bases)})"

        # Extract methods
        methods = []
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                methods.append(item.name)

        complexity = self._calculate_complexity(node)
        dependencies = self._extract_calls(node) + bases

        return ExtractedElement(
            type=CodeElementType.CLASS,
            name=node.name,
            qualified_name=f"{module_name}.{node.name}",
            file_path=file_path,
            line_start=node.lineno,
            line_end=end,
            source_code=source_code,
            docstring=docstring,
            signature=signature,
            complexity=complexity,
            dependencies=dependencies,
            metadata={"methods": methods, "bases": bases},
        )

    def _calculate_complexity(self, node: ast.AST) -> int:
        """Calculate cyclomatic complexity (simplified)"""
        complexity = 1
        for child in ast.walk(node):
            if isinstance(child, (ast.If, ast.While, ast.For, ast.ExceptHandler)):
                complexity += 1
            elif isinstance(child, ast.BoolOp):
                complexity += len(child.values) - 1
        return complexity

    def _extract_calls(self, node: ast.AST) -> List[str]:
        """Extract function calls from node"""
        calls = []
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                if isinstance(child.func, ast.Name):
                    calls.append(child.func.id)
                elif isinstance(child.func, ast.Attribute):
                    calls.append(child.func.attr)
        return list(set(calls))

    def _extract_generic(
        self,
        source: str,
        file_path: str,
        language: str,
    ) -> List[ExtractedElement]:
        """Generic extraction for non-Python languages (regex-based)"""
        elements = []
        lines = source.splitlines()

        # Simple regex patterns for common constructs
        patterns = {
            "function": [
                r"^\s*(?:async\s+)?function\s+(\w+)\s*\(",
                r"^\s*(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s+)?\([^)]*\)\s*=>",
                r"^\s*(\w+)\s*:\s*(?:async\s+)?function\s*\(",
            ],
            "class": [
                r"^\s*class\s+(\w+)",
                r"^\s*interface\s+(\w+)",
            ],
        }

        for i, line in enumerate(lines):
            # Check functions
            for pattern in patterns.get("function", []):
                match = re.search(pattern, line)
                if match:
                    name = match.group(1)
                    elements.append(ExtractedElement(
                        type=CodeElementType.FUNCTION,
                        name=name,
                        qualified_name=f"{Path(file_path).stem}.{name}",
                        file_path=file_path,
                        line_start=i + 1,
                        line_end=min(i + 50, len(lines)),  # Approximate
                        source_code="\n".join(lines[i:min(i + 50, len(lines))]),
                        signature=line.strip(),
                    ))

            # Check classes
            for pattern in patterns.get("class", []):
                match = re.search(pattern, line)
                if match:
                    name = match.group(1)
                    elements.append(ExtractedElement(
                        type=CodeElementType.CLASS,
                        name=name,
                        qualified_name=f"{Path(file_path).stem}.{name}",
                        file_path=file_path,
                        line_start=i + 1,
                        line_end=min(i + 100, len(lines)),
                        source_code="\n".join(lines[i:min(i + 100, len(lines))]),
                        signature=line.strip(),
                    ))

        return elements


class CodeEmbedderTool(Tool):
    """Tool for indexing code into semantic memory"""

    def __init__(self, code_memory: CodeMemory):
        super().__init__()
        self.name = "code_index"
        self.description = "Index code files for semantic search"
        self.embedder = CodeEmbedder(code_memory)

    async def execute(
        self,
        path: str,
        recursive: bool = True,
        pattern: str = "**/*",
        _context: Any = None
    ) -> ToolResult:
        """Index a file or directory"""
        try:
            path_obj = Path(path)
            if not path_obj.exists():
                return ToolResult.error_result(f"Path not found: {path}")

            if path_obj.is_file():
                count = await self.embedder.index_file(str(path_obj))
                return ToolResult.success_result(
                    f"Indexed {count} elements from {path}",
                    {"file": path, "elements": count}
                )
            elif path_obj.is_dir() and recursive:
                results = await self.embedder.index_directory(
                    str(path_obj),
                    pattern=pattern,
                )
                return ToolResult.success_result(
                    f"Indexed {results['indexed']} elements from {results['total']} files",
                    results
                )
            else:
                return ToolResult.error_result(f"Path is not a file or directory: {path}")

        except Exception as e:
            return ToolResult.error_result(f"Indexing failed: {e}")


class CodeSearchTool(Tool):
    """Tool for semantic code search"""

    def __init__(self, code_memory: CodeMemory):
        super().__init__()
        self.name = "code_search"
        self.description = "Search code semantically using embeddings"
        self.code_memory = code_memory

    async def execute(
        self,
        query: str,
        n_results: int = 10,
        element_types: Optional[List[str]] = None,
        file_pattern: Optional[str] = None,
        _context: Any = None
    ) -> ToolResult:
        """Search code semantically"""
        try:
            # Parse element types
            types = None
            if element_types:
                types = [CodeElementType(t) for t in element_types]

            results = await self.code_memory.search(
                query=query,
                n_results=n_results,
                element_types=types,
                file_pattern=file_pattern,
            )

            return ToolResult.success_result(
                f"Found {len(results)} results for: {query}",
                {
                    "query": query,
                    "results": [
                        {
                            "name": r.element.name,
                            "type": r.element.type.value,
                            "file": r.element.file_path,
                            "lines": f"{r.element.line_start}-{r.element.line_end}",
                            "signature": r.element.signature,
                            "docstring": r.element.docstring[:200] if r.element.docstring else None,
                            "score": r.score,
                        }
                        for r in results
                    ]
                }
            )

        except Exception as e:
            return ToolResult.error_result(f"Search failed: {e}")


class CodeSimilarTool(Tool):
    """Tool for finding similar code"""

    def __init__(self, code_memory: CodeMemory):
        super().__init__()
        self.name = "code_similar"
        self.description = "Find code similar to a given element"
        self.code_memory = code_memory

    async def execute(
        self,
        element_id: str,
        n_results: int = 10,
        _context: Any = None
    ) -> ToolResult:
        """Find similar code elements"""
        try:
            results = await self.code_memory.find_similar(element_id, n_results)

            return ToolResult.success_result(
                f"Found {len(results)} similar elements",
                {
                    "element_id": element_id,
                    "results": [
                        {
                            "name": r.element.name,
                            "type": r.element.type.value,
                            "file": r.element.file_path,
                            "score": r.score,
                        }
                        for r in results
                    ]
                }
            )

        except Exception as e:
            return ToolResult.error_result(f"Similar search failed: {e}")


def register_code_memory_tools(code_memory: CodeMemory):
    """Register code memory tools"""
    registry = get_tool_registry()

    tools = [
        CodeEmbedderTool(code_memory),
        CodeSearchTool(code_memory),
        CodeSimilarTool(code_memory),
    ]

    for tool in tools:
        registry.register(tool, category="code_memory")