"""
Dependency Graph Tool
=====================
Build and analyze import/call/inheritance graphs for codebases.
"""

import ast
import json
import os
from pathlib import Path
from typing import Dict, List, Set, Any, Optional, Tuple
from dataclasses import dataclass, field
from collections import defaultdict
from enum import Enum

try:
    import networkx as nx
    NETWORKX_AVAILABLE = True
except ImportError:
    NETWORKX_AVAILABLE = False

from backend.tools.base import Tool, ToolResult, register_tool, get_tool_registry
from backend.tools.ast_analyzer import ASTAnalyzer, ModuleInfo, FunctionInfo, ClassInfo


class GraphType(str, Enum):
    """Types of dependency graphs"""
    IMPORT = "import"
    CALL = "call"
    INHERITANCE = "inheritance"
    MODULE = "module"
    FULL = "full"  # Combined


@dataclass
class GraphNode:
    """Graph node"""
    id: str
    label: str
    type: str  # module, function, class
    file_path: str
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class GraphEdge:
    """Graph edge"""
    source: str
    target: str
    type: str  # imports, calls, inherits, contains
    weight: float = 1.0
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class DependencyGraph:
    """Dependency graph"""
    nodes: List[GraphNode]
    edges: List[GraphEdge]
    graph_type: GraphType

    def to_dict(self) -> Dict[str, Any]:
        return {
            "nodes": [
                {"id": n.id, "label": n.label, "type": n.type, "file": n.file_path, "metadata": n.metadata}
                for n in self.nodes
            ],
            "edges": [
                {"source": e.source, "target": e.target, "type": e.type, "weight": e.weight, "metadata": e.metadata}
                for e in self.edges
            ],
            "type": self.graph_type.value,
        }

    def to_networkx(self):
        """Convert to NetworkX graph"""
        if not NETWORKX_AVAILABLE:
            raise RuntimeError("networkx not installed")
        G = nx.DiGraph()
        for node in self.nodes:
            G.add_node(node.id, **{"label": node.label, "type": node.type, "file": node.file_path, **node.metadata})
        for edge in self.edges:
            G.add_edge(edge.source, edge.target, type=edge.type, weight=edge.weight, **edge.metadata)
        return G

    def get_node(self, node_id: str) -> Optional[GraphNode]:
        for node in self.nodes:
            if node.id == node_id:
                return node
        return None

    def get_neighbors(self, node_id: str, direction: str = "both") -> List[Tuple[GraphNode, GraphEdge]]:
        """Get neighboring nodes"""
        neighbors = []
        for edge in self.edges:
            if direction in ("both", "out") and edge.source == node_id:
                target = self.get_node(edge.target)
                if target:
                    neighbors.append((target, edge))
            if direction in ("both", "in") and edge.target == node_id:
                source = self.get_node(edge.source)
                if source:
                    neighbors.append((source, edge))
        return neighbors

    def find_cycles(self) -> List[List[str]]:
        """Find circular dependencies"""
        if not NETWORKX_AVAILABLE:
            return self._find_cycles_simple()

        G = self.to_networkx()
        try:
            cycles = list(nx.simple_cycles(G))
            return [list(cycle) for cycle in cycles]
        except Exception:
            return []

    def _find_cycles_simple(self) -> List[List[str]]:
        """Simple cycle detection without networkx"""
        # Build adjacency list
        adj = defaultdict(list)
        for edge in self.edges:
            adj[edge.source].append(edge.target)

        visited = set()
        rec_stack = set()
        cycles = []

        def dfs(node, path):
            visited.add(node)
            rec_stack.add(node)
            path.append(node)

            for neighbor in adj[node]:
                if neighbor not in visited:
                    dfs(neighbor, path.copy())
                elif neighbor in rec_stack:
                    # Found cycle
                    idx = path.index(neighbor)
                    cycle = path[idx:] + [neighbor]
                    if cycle not in cycles:
                        cycles.append(cycle)

            rec_stack.remove(node)

        for node in adj:
            if node not in visited:
                dfs(node, [])

        return cycles

    def impact_analysis(self, changed_node: str, max_depth: int = 3) -> Dict[str, Any]:
        """Analyze impact of changing a node"""
        if not self.get_node(changed_node):
            return {"error": f"Node not found: {changed_node}"}

        affected = set()
        queue = [(changed_node, 0)]

        while queue:
            node_id, depth = queue.pop(0)
            if depth > max_depth or node_id in affected:
                continue
            affected.add(node_id)

            # Find nodes that depend on this (reverse edges)
            for edge in self.edges:
                if edge.target == node_id:
                    queue.append((edge.source, depth + 1))

        affected.discard(changed_node)
        return {
            "changed_node": changed_node,
            "affected_count": len(affected),
            "affected_nodes": list(affected),
            "max_depth": max_depth,
        }

    def get_metrics(self) -> Dict[str, Any]:
        """Get graph metrics"""
        if not self.nodes:
            return {}

        node_types = defaultdict(int)
        edge_types = defaultdict(int)

        for node in self.nodes:
            node_types[node.type] += 1
        for edge in self.edges:
            edge_types[edge.type] += 1

        return {
            "total_nodes": len(self.nodes),
            "total_edges": len(self.edges),
            "node_types": dict(node_types),
            "edge_types": dict(edge_types),
            "density": len(self.edges) / max(1, len(self.nodes) * (len(self.nodes) - 1)),
            "cycles": len(self.find_cycles()),
        }


class DependencyGraphBuilder:
    """Builds dependency graphs from analyzed modules"""

    def __init__(self):
        self.analyzer = ASTAnalyzer()

    def build_import_graph(self, modules: List[ModuleInfo]) -> DependencyGraph:
        """Build import dependency graph"""
        nodes = []
        edges = []
        node_ids = set()

        # Add module nodes
        for module in modules:
            node_id = f"module:{module.name}"
            if node_id not in node_ids:
                nodes.append(GraphNode(
                    id=node_id,
                    label=module.name,
                    type="module",
                    file_path=module.file_path,
                    metadata={"loc": module.metrics.lines_of_code}
                ))
                node_ids.add(node_id)

        # Add import edges
        for module in modules:
            source_id = f"module:{module.name}"
            for imp in module.imports:
                if imp["type"] == "import":
                    target_name = imp["module"].split(".")[0]
                else:
                    target_name = imp["module"].split(".")[0] if imp["module"] else ""

                if target_name:
                    target_id = f"module:{target_name}"
                    # Add target node if not exists
                    if target_id not in node_ids:
                        nodes.append(GraphNode(
                            id=target_id,
                            label=target_name,
                            type="external_module",
                            file_path="",
                        ))
                        node_ids.add(target_id)

                    edges.append(GraphEdge(
                        source=source_id,
                        target=target_id,
                        type="imports",
                        metadata={"import_type": imp["type"], "line": imp["line"]}
                    ))

        return DependencyGraph(nodes=nodes, edges=edges, graph_type=GraphType.IMPORT)

    def build_call_graph(self, modules: List[ModuleInfo]) -> DependencyGraph:
        """Build function call graph"""
        nodes = []
        edges = []
        node_ids = set()

        # Add function/class nodes
        for module in modules:
            for func in module.functions:
                node_id = f"func:{func.qualified_name}"
                if node_id not in node_ids:
                    nodes.append(GraphNode(
                        id=node_id,
                        label=func.name,
                        type="function" if not func.is_method else "method",
                        file_path=func.file_path,
                        metadata={
                            "class": func.class_name,
                            "async": func.is_async,
                            "complexity": func.metrics.cyclomatic_complexity,
                            "loc": func.metrics.lines_of_code,
                        }
                    ))
                    node_ids.add(node_id)

            for cls in module.classes:
                node_id = f"class:{cls.qualified_name}"
                if node_id not in node_ids:
                    nodes.append(GraphNode(
                        id=node_id,
                        label=cls.name,
                        type="class",
                        file_path=cls.file_path,
                        metadata={"methods": len(cls.methods), "bases": cls.bases}
                    ))
                    node_ids.add(node_id)

        # Add call edges
        for module in modules:
            for func in module.functions:
                source_id = f"func:{func.qualified_name}"
                for call in func.calls:
                    # Try to find target
                    target_id = None
                    for m in modules:
                        for f in m.functions:
                            if f.qualified_name.endswith(f".{call}") or f.name == call:
                                target_id = f"func:{f.qualified_name}"
                                break
                        if target_id:
                            break

                    if target_id and target_id in node_ids:
                        edges.append(GraphEdge(
                            source=source_id,
                            target=target_id,
                            type="calls",
                            weight=1.0
                        ))

        return DependencyGraph(nodes=nodes, edges=edges, graph_type=GraphType.CALL)

    def build_inheritance_graph(self, modules: List[ModuleInfo]) -> DependencyGraph:
        """Build class inheritance graph"""
        nodes = []
        edges = []
        node_ids = set()

        # Add class nodes
        for module in modules:
            for cls in module.classes:
                node_id = f"class:{cls.qualified_name}"
                if node_id not in node_ids:
                    nodes.append(GraphNode(
                        id=node_id,
                        label=cls.name,
                        type="class",
                        file_path=cls.file_path,
                        metadata={"bases": cls.bases, "methods": len(cls.methods)}
                    ))
                    node_ids.add(node_id)

        # Add inheritance edges
        for module in modules:
            for cls in module.classes:
                source_id = f"class:{cls.qualified_name}"
                for base in cls.bases:
                    target_id = f"class:{base}"
                    # Check if base class is in our modules
                    if target_id in node_ids:
                        edges.append(GraphEdge(
                            source=source_id,
                            target=target_id,
                            type="inherits",
                        ))
                    else:
                        # External base class
                        if target_id not in node_ids:
                            nodes.append(GraphNode(
                                id=target_id,
                                label=base,
                                type="external_class",
                                file_path="",
                            ))
                            node_ids.add(target_id)
                        edges.append(GraphEdge(
                            source=source_id,
                            target=target_id,
                            type="inherits",
                            metadata={"external": True}
                        ))

        return DependencyGraph(nodes=nodes, edges=edges, graph_type=GraphType.INHERITANCE)

    def build_module_graph(self, modules: List[ModuleInfo]) -> DependencyGraph:
        """Build module containment graph (modules -> classes/functions)"""
        nodes = []
        edges = []
        node_ids = set()

        for module in modules:
            module_id = f"module:{module.name}"
            if module_id not in node_ids:
                nodes.append(GraphNode(
                    id=module_id,
                    label=module.name,
                    type="module",
                    file_path=module.file_path,
                    metadata={"loc": module.metrics.lines_of_code}
                ))
                node_ids.add(module_id)

            # Classes
            for cls in module.classes:
                cls_id = f"class:{cls.qualified_name}"
                if cls_id not in node_ids:
                    nodes.append(GraphNode(
                        id=cls_id,
                        label=cls.name,
                        type="class",
                        file_path=cls.file_path,
                    ))
                    node_ids.add(cls_id)
                edges.append(GraphEdge(
                    source=module_id,
                    target=cls_id,
                    type="contains",
                ))

            # Functions
            for func in module.functions:
                if not func.is_method:
                    func_id = f"func:{func.qualified_name}"
                    if func_id not in node_ids:
                        nodes.append(GraphNode(
                            id=func_id,
                            label=func.name,
                            type="function",
                            file_path=func.file_path,
                        ))
                        node_ids.add(func_id)
                    edges.append(GraphEdge(
                        source=module_id,
                        target=func_id,
                        type="contains",
                    ))

        return DependencyGraph(nodes=nodes, edges=edges, graph_type=GraphType.MODULE)

    def build_full_graph(self, modules: List[ModuleInfo]) -> DependencyGraph:
        """Build combined graph with all edge types"""
        # Build all subgraphs
        import_graph = self.build_import_graph(modules)
        call_graph = self.build_call_graph(modules)
        inheritance_graph = self.build_inheritance_graph(modules)
        module_graph = self.build_module_graph(modules)

        # Merge nodes (deduplicate by ID)
        all_nodes = {}
        for graph in [import_graph, call_graph, inheritance_graph, module_graph]:
            for node in graph.nodes:
                if node.id not in all_nodes:
                    all_nodes[node.id] = node

        # Merge edges
        all_edges = []
        edge_set = set()
        for graph in [import_graph, call_graph, inheritance_graph, module_graph]:
            for edge in graph.edges:
                key = (edge.source, edge.target, edge.type)
                if key not in edge_set:
                    all_edges.append(edge)
                    edge_set.add(key)

        return DependencyGraph(
            nodes=list(all_nodes.values()),
            edges=all_edges,
            graph_type=GraphType.FULL
        )


class DependencyGraphTool(Tool):
    """Tool for building and analyzing dependency graphs"""

    def __init__(self):
        super().__init__()
        self.name = "dependency_graph"
        self.description = "Build and analyze code dependency graphs (imports, calls, inheritance)"
        self.builder = DependencyGraphBuilder()
        self._cached_graph: Optional[DependencyGraph] = None
        self._cached_modules: Optional[List[ModuleInfo]] = None

    async def execute(
        self,
        path: str,
        graph_type: str = "full",
        analyze: bool = False,
        find_cycles: bool = False,
        impact_node: Optional[str] = None,
        _context: Any = None
    ) -> ToolResult:
        """Build dependency graph"""
        try:
            path_obj = Path(path)
            if not path_obj.exists():
                return ToolResult.error_result(f"Path not found: {path}")

            # Analyze modules
            if path_obj.is_file():
                modules = [self.builder.analyzer.analyze_file(str(path_obj))]
            else:
                modules = self.builder.analyzer.analyze_directory(str(path_obj))

            if not modules:
                return ToolResult.error_result("No Python files found to analyze")

            self._cached_modules = modules

            # Build graph
            graph_type_enum = GraphType(graph_type)
            if graph_type_enum == GraphType.IMPORT:
                graph = self.builder.build_import_graph(modules)
            elif graph_type_enum == GraphType.CALL:
                graph = self.builder.build_call_graph(modules)
            elif graph_type_enum == GraphType.INHERITANCE:
                graph = self.builder.build_inheritance_graph(modules)
            elif graph_type_enum == GraphType.MODULE:
                graph = self.builder.build_module_graph(modules)
            else:  # FULL
                graph = self.builder.build_full_graph(modules)

            self._cached_graph = graph

            result = {
                "graph": graph.to_dict(),
                "metrics": graph.get_metrics(),
            }

            if find_cycles:
                cycles = graph.find_cycles()
                result["cycles"] = cycles
                result["cycle_count"] = len(cycles)

            if impact_node:
                impact = graph.impact_analysis(impact_node)
                result["impact_analysis"] = impact

            if analyze:
                result["analysis"] = self._analyze_graph(graph)

            return ToolResult.success_result(
                f"Built {graph_type} graph: {len(graph.nodes)} nodes, {len(graph.edges)} edges",
                result
            )

        except Exception as e:
            return ToolResult.error_result(f"Graph building failed: {e}")

    def _analyze_graph(self, graph: DependencyGraph) -> Dict[str, Any]:
        """Analyze graph for insights"""
        analysis = {
            "metrics": graph.get_metrics(),
            "highly_connected": [],
            "entry_points": [],
            "leaf_nodes": [],
        }

        # Calculate degrees
        in_degree = defaultdict(int)
        out_degree = defaultdict(int)

        for edge in graph.edges:
            out_degree[edge.source] += 1
            in_degree[edge.target] += 1

        # Find highly connected nodes
        for node in graph.nodes:
            total_deg = in_degree[node.id] + out_degree[node.id]
            if total_deg > 5:
                analysis["highly_connected"].append({
                    "node": node.id,
                    "label": node.label,
                    "in_degree": in_degree[node.id],
                    "out_degree": out_degree[node.id],
                    "total": total_deg,
                })

        # Entry points (no incoming edges)
        for node in graph.nodes:
            if in_degree[node.id] == 0 and out_degree[node.id] > 0:
                analysis["entry_points"].append({
                    "node": node.id,
                    "label": node.label,
                })

        # Leaf nodes (no outgoing edges)
        for node in graph.nodes:
            if out_degree[node.id] == 0 and in_degree[node.id] > 0:
                analysis["leaf_nodes"].append({
                    "node": node.id,
                    "label": node.label,
                })

        # Sort
        analysis["highly_connected"].sort(key=lambda x: -x["total"])
        analysis["highly_connected"] = analysis["highly_connected"][:10]

        return analysis

    def export_graph(self, format: str = "json") -> str:
        """Export cached graph"""
        if not self._cached_graph:
            return ""

        if format == "json":
            return json.dumps(self._cached_graph.to_dict(), indent=2)
        elif format == "dot":
            return self._to_dot(self._cached_graph)
        elif format == "gexf" and NETWORKX_AVAILABLE:
            G = self._cached_graph.to_networkx()
            import io
            buf = io.StringIO()
            nx.write_gexf(G, buf)
            return buf.getvalue()
        return ""

    def _to_dot(self, graph: DependencyGraph) -> str:
        """Convert to DOT format"""
        lines = ["digraph G {"]
        lines.append("  rankdir=LR;")
        lines.append("  node [shape=box];")

        # Nodes
        for node in graph.nodes:
            shape = "ellipse" if node.type == "module" else "box"
            if node.type == "class":
                shape = "diamond"
            elif node.type in ("function", "method"):
                shape = "box"
            lines.append(f'  "{node.id}" [label="{node.label}", shape={shape}];')

        # Edges
        for edge in graph.edges:
            color = "black"
            if edge.type == "imports":
                color = "blue"
            elif edge.type == "calls":
                color = "green"
            elif edge.type == "inherits":
                color = "red"
            elif edge.type == "contains":
                color = "gray"
            lines.append(f'  "{edge.source}" -> "{edge.target}" [color={color}, label="{edge.type}"];')

        lines.append("}")
        return "\n".join(lines)


def register_dependency_graph_tools():
    """Register dependency graph tools"""
    registry = get_tool_registry()
    registry.register(DependencyGraphTool(), category="analysis")