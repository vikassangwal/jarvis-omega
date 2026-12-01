"""
JARVIS OMEGA - Dependency Graph
Import, call, and inheritance graph analysis with impact analysis
"""

import asyncio
import json
import os
import pickle
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import networkx as nx

from .ast_analyzer import ASTAnalyzer, CodeElement, FileAnalysis, get_ast_analyzer


@dataclass
class DependencyNode:
    """Node in dependency graph"""
    id: str
    name: str
    type: str  # module, class, function
    file_path: str
    language: str
    metadata: dict = field(default_factory=dict)


@dataclass
class DependencyEdge:
    """Edge in dependency graph"""
    source: str
    target: str
    type: str  # imports, calls, inherits, uses
    weight: float = 1.0
    metadata: dict = field(default_factory=dict)


@dataclass
class ImpactAnalysisResult:
    """Result of impact analysis"""
    changed_element: str
    directly_affected: list[str]
    transitively_affected: list[str]
    risk_score: float  # 0-1
    affected_files: list[str]
    suggested_tests: list[str]


class DependencyGraph:
    """
    Multi-graph for code dependencies:
    - Import graph (module-level)
    - Call graph (function-level)
    - Inheritance graph (class-level)
    """

    def __init__(self):
        self.import_graph = nx.DiGraph()
        self.call_graph = nx.DiGraph()
        self.inheritance_graph = nx.DiGraph()
        self.file_graph = nx.DiGraph()  # File-level dependencies
        self._analyzer = get_ast_analyzer()
        self._elements: dict[str, CodeElement] = {}
        self._files: dict[str, FileAnalysis] = {}

    def analyze_repository(self, repo_path: str, extensions: list[str] = None) -> dict:
        """Analyze entire repository and build all graphs"""
        if extensions is None:
            extensions = [".py", ".js", ".ts", ".jsx", ".tsx"]

        repo_path = Path(repo_path)
        all_elements = []
        all_files = {}

        for ext in extensions:
            for file_path in repo_path.rglob(f"*{ext}"):
                if any(part.startswith(".") for part in file_path.parts):
                    continue
                if "__pycache__" in str(file_path):
                    continue

                try:
                    content = file_path.read_text(encoding="utf-8")
                    rel_path = str(file_path.relative_to(repo_path))

                    analysis = self._analyzer.analyze_file_full(content, rel_path)
                    all_files[rel_path] = analysis
                    all_elements.extend(analysis.elements)

                except Exception as e:
                    print(f"Failed to analyze {file_path}: {e}")

        # Build graphs
        self._build_graphs(all_elements, all_files)

        return {
            "files_analyzed": len(all_files),
            "elements_found": len(all_elements),
            "import_edges": self.import_graph.number_of_edges(),
            "call_edges": self.call_graph.number_of_edges(),
            "inheritance_edges": self.inheritance_graph.number_of_edges(),
        }

    def _build_graphs(self, elements: list[CodeElement], files: dict[str, FileAnalysis]):
        """Build all dependency graphs"""
        self._elements = {f"{e.file_path}:{e.name}": e for e in elements}
        self._files = files

        # Build import graph
        self._build_import_graph(elements)

        # Build call graph
        self._build_call_graph(elements)

        # Build inheritance graph
        self._build_inheritance_graph(elements)

        # Build file graph
        self._build_file_graph(elements, files)

    def _build_import_graph(self, elements: list[CodeElement]):
        """Build module import graph"""
        imports_by_file = defaultdict(set)

        for elem in elements:
            if elem.type == "import":
                imports_by_file[elem.file_path].add(elem.name)

        for file_path, imports in imports_by_file.items():
            for imp in imports:
                # Find which file provides this import
                provider = self._find_import_provider(imp, self._files)
                if provider and provider != file_path:
                    self.import_graph.add_edge(file_path, provider, type="imports")

    def _find_import_provider(self, import_name: str, files: dict) -> Optional[str]:
        """Find which file provides an import"""
        # For local imports
        for file_path in files:
            module_name = file_path.replace("/", ".").replace(".py", "")
            if module_name.endswith(import_name) or import_name.endswith(module_name):
                return file_path

        # Check if it's a local module
        for file_path in files:
            if import_name in file_path:
                return file_path

        return None

    def _build_call_graph(self, elements: list[CodeElement]):
        """Build function call graph"""
        funcs_by_name: dict[str, list[str]] = defaultdict(list)
        for e in elements:
            if e.type == "function":
                funcs_by_name[e.name].append(f"{e.file_path}:{e.name}")

        for elem in elements:
            if elem.type == "function" and elem.dependencies:
                source_id = f"{elem.file_path}:{elem.name}"
                for dep in elem.dependencies:
                    for target_id in funcs_by_name.get(dep, []):
                        if source_id != target_id:
                            self.call_graph.add_edge(source_id, target_id, type="calls")

    def _build_inheritance_graph(self, elements: list[CodeElement]):
        """Build class inheritance graph"""
        class_map = {f"{e.file_path}:{e.name}": e for e in elements if e.type == "class"}

        for elem in elements:
            if elem.type == "class" and elem.dependencies:
                source_id = f"{elem.file_path}:{elem.name}"
                for dep in elem.dependencies:
                    # Check if dependency is a local class
                    for target_id, target_elem in class_map.items():
                        if target_elem.name == dep:
                            self.inheritance_graph.add_edge(source_id, target_id, type="inherits")
                            break

    def _build_file_graph(self, elements: list[CodeElement], files: dict):
        """Build file-level dependency graph"""
        for file_path in files:
            self.file_graph.add_node(file_path, type="file")

        # Add edges from imports
        for u, v, data in self.import_graph.edges(data=True):
            self.file_graph.add_edge(u, v, **data)

        # Add edges from calls across files
        for u, v, data in self.call_graph.edges(data=True):
            u_file = u.split(":")[0]
            v_file = v.split(":")[0]
            if u_file != v_file:
                self.file_graph.add_edge(u_file, v_file, type="calls")

    # Query methods

    def get_imports(self, file_path: str) -> list[str]:
        """Get files imported by this file"""
        return list(self.import_graph.successors(file_path))

    def get_imported_by(self, file_path: str) -> list[str]:
        """Get files that import this file"""
        return list(self.import_graph.predecessors(file_path))

    def get_calls(self, function_id: str) -> list[str]:
        """Get functions called by this function"""
        return list(self.call_graph.successors(function_id))

    def get_called_by(self, function_id: str) -> list[str]:
        """Get functions that call this function"""
        return list(self.call_graph.predecessors(function_id))

    def get_inherits(self, class_id: str) -> list[str]:
        """Get parent classes"""
        return list(self.inheritance_graph.successors(class_id))

    def get_subclasses(self, class_id: str) -> list[str]:
        """Get child classes"""
        return list(self.inheritance_graph.predecessors(class_id))

    def get_file_dependencies(self, file_path: str) -> list[str]:
        """Get all files this file depends on"""
        return list(self.file_graph.successors(file_path))

    def get_file_dependents(self, file_path: str) -> list[str]:
        """Get all files that depend on this file"""
        return list(self.file_graph.predecessors(file_path))

    def find_circular_imports(self) -> list[list[str]]:
        """Find circular import dependencies"""
        try:
            cycles = list(nx.simple_cycles(self.import_graph))
            return [list(cycle) for cycle in cycles]
        except Exception:
            return []

    def find_circular_calls(self) -> list[list[str]]:
        """Find circular function calls"""
        try:
            cycles = list(nx.simple_cycles(self.call_graph))
            return [list(cycle) for cycle in cycles]
        except Exception:
            return []

    def get_dead_code(self, entry_points: list[str] = None) -> list[str]:
        """Find unreachable code (functions not called from entry points)"""
        if entry_points is None:
            # Default entry points
            entry_points = [
                f"{f}:{e.name}" for f, e in self._elements.items()
                if e.type == "function" and e.name in ("main", "__main__", "handler", "run", "start")
            ]

        if not entry_points:
            return []

        # Find all reachable functions
        reachable = set()
        for ep in entry_points:
            if ep in self.call_graph:
                reachable.update(nx.descendants(self.call_graph, ep))
                reachable.add(ep)

        # Find unreachable
        all_funcs = {f"{e.file_path}:{e.name}" for e in self._elements.values() if e.type == "function"}
        unreachable = all_funcs - reachable

        return list(unreachable)

    def get_complexity_hotspots(self, threshold: float = 10.0) -> list[dict]:
        """Get functions with high complexity"""
        hotspots = []
        for elem in self._elements.values():
            if elem.type == "function" and elem.complexity and elem.complexity > threshold:
                hotspots.append({
                    "function": elem.name,
                    "file": elem.file_path,
                    "complexity": elem.complexity,
                    "lines": elem.end_line - elem.start_line + 1,
                })
        return sorted(hotspots, key=lambda x: x["complexity"], reverse=True)

    # Impact Analysis

    def analyze_impact(
        self,
        changed_element: str,
        max_depth: int = 3,
    ) -> ImpactAnalysisResult:
        """
        Analyze impact of changing an element.

        Args:
            changed_element: Element ID (file:function or file:class)
            max_depth: Maximum transitive depth to analyze

        Returns:
            ImpactAnalysisResult with affected elements
        """
        directly_affected = set()
        transitively_affected = set()

        # Direct impacts from call graph
        if changed_element in self.call_graph:
            directly_affected.update(self.call_graph.predecessors(changed_element))

        # Direct impacts from inheritance
        if changed_element in self.inheritance_graph:
            directly_affected.update(self.inheritance_graph.predecessors(changed_element))

        # Direct impacts from imports (if file-level)
        if ":" not in changed_element:
            # File-level change
            directly_affected.update(self.file_graph.predecessors(changed_element))

        # Transitive impacts
        current_level = set(directly_affected)
        for depth in range(max_depth):
            next_level = set()
            for elem in current_level:
                # Call graph transitive
                if elem in self.call_graph:
                    next_level.update(self.call_graph.predecessors(elem))
                # Inheritance transitive
                if elem in self.inheritance_graph:
                    next_level.update(self.inheritance_graph.predecessors(elem))
                # File graph transitive
                if ":" not in elem:
                    next_level.update(self.file_graph.predecessors(elem))

            next_level -= directly_affected
            next_level -= transitively_affected
            transitively_affected.update(next_level)
            current_level = next_level

            if not current_level:
                break

        # Calculate risk score
        total_affected = len(directly_affected) + len(transitively_affected)
        risk_score = min(1.0, total_affected / 50.0)  # Normalize

        # Affected files
        affected_files = set()
        for elem in directly_affected | transitively_affected:
            if ":" in elem:
                affected_files.add(elem.split(":")[0])
            else:
                affected_files.add(elem)

        # Suggest tests (simplified)
        suggested_tests = []
        for elem in directly_affected:
            if ":" in elem:
                file_path, func_name = elem.split(":", 1)
                suggested_tests.append(f"test_{func_name} in {file_path}")

        return ImpactAnalysisResult(
            changed_element=changed_element,
            directly_affected=list(directly_affected),
            transitively_affected=list(transitively_affected),
            risk_score=risk_score,
            affected_files=list(affected_files),
            suggested_tests=suggested_tests,
        )

    def analyze_change_set(self, changed_files: list[str]) -> dict:
        """Analyze impact of multiple file changes"""
        all_direct = set()
        all_transitive = set()
        all_files = set()

        for file_path in changed_files:
            # Get all elements in file
            file_elements = [e for e in self._elements.values() if e.file_path == file_path]
            for elem in file_elements:
                elem_id = f"{elem.file_path}:{elem.name}"
                impact = self.analyze_impact(elem_id)
                all_direct.update(impact.directly_affected)
                all_transitive.update(impact.transitively_affected)
                all_files.update(impact.affected_files)

        return {
            "changed_files": changed_files,
            "directly_affected": list(all_direct),
            "transitively_affected": list(all_transitive),
            "affected_files": list(all_files),
            "risk_score": min(1.0, (len(all_direct) + len(all_transitive)) / 100.0),
        }

    # Export/Visualization

    def to_dict(self) -> dict:
        """Export graphs as dictionary"""
        return {
            "imports": nx.node_link_data(self.import_graph),
            "calls": nx.node_link_data(self.call_graph),
            "inheritance": nx.node_link_data(self.inheritance_graph),
            "files": nx.node_link_data(self.file_graph),
        }

    def to_mermaid(self, graph_type: str = "imports") -> str:
        """Export graph as Mermaid diagram"""
        graphs = {
            "imports": self.import_graph,
            "calls": self.call_graph,
            "inheritance": self.inheritance_graph,
            "files": self.file_graph,
        }

        graph = graphs.get(graph_type, self.import_graph)
        lines = ["graph TD"]

        for node in graph.nodes():
            label = node.split(":")[-1] if ":" in node else node
            lines.append(f'    {node.replace("/", "_").replace(".", "_")}["{label}"]')

        for u, v, data in graph.edges(data=True):
            u_id = u.replace("/", "_").replace(".", "_")
            v_id = v.replace("/", "_").replace(".", "_")
            edge_type = data.get("type", "")
            lines.append(f"    {u_id} -->|{edge_type}| {v_id}")

        return "\n".join(lines)

    def save_graphs(self, path: str):
        """Save graphs to disk"""
        Path(path).mkdir(parents=True, exist_ok=True)

        for name, graph in [
            ("imports", self.import_graph),
            ("calls", self.call_graph),
            ("inheritance", self.inheritance_graph),
            ("files", self.file_graph),
        ]:
            nx.write_graphml(graph, f"{path}/{name}.graphml")
            with open(f"{path}/{name}.gpickle", "wb") as f:
                pickle.dump(graph, f)

    def load_graphs(self, path: str):
        """Load graphs from disk"""
        for name in ["imports", "calls", "inheritance", "files"]:
            try:
                graph = nx.read_graphml(f"{path}/{name}.graphml")
                setattr(self, f"{name}_graph", graph)
            except Exception:
                pass


# Global dependency graph instance
_dependency_graph: Optional[DependencyGraph] = None


def get_dependency_graph() -> DependencyGraph:
    """Get or create global dependency graph"""
    global _dependency_graph
    if _dependency_graph is None:
        _dependency_graph = DependencyGraph()
    return _dependency_graph


async def build_dependency_graph(
    repo_path: str,
    extensions: list[str] = None,
) -> dict:
    """Build dependency graph for repository"""
    graph = get_dependency_graph()
    return await asyncio.get_event_loop().run_in_executor(
        None, graph.analyze_repository, repo_path, extensions
    )


async def analyze_impact(
    changed_element: str,
    max_depth: int = 3,
) -> ImpactAnalysisResult:
    """Analyze impact of change"""
    graph = get_dependency_graph()
    return await asyncio.get_event_loop().run_in_executor(
        None, graph.analyze_impact, changed_element, max_depth
    )


async def find_circular_dependencies() -> dict:
    """Find all circular dependencies"""
    graph = get_dependency_graph()
    return {
        "import_cycles": await asyncio.get_event_loop().run_in_executor(None, graph.find_circular_imports),
        "call_cycles": await asyncio.get_event_loop().run_in_executor(None, graph.find_circular_calls),
    }


async def get_dead_code(entry_points: list[str] = None) -> list[str]:
    """Get unreachable code"""
    graph = get_dependency_graph()
    return await asyncio.get_event_loop().run_in_executor(
        None, graph.get_dead_code, entry_points
    )