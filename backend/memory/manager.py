"""
Memory Manager
==============
Coordinates all 7 memory tiers.
"""

import asyncio
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
from enum import Enum
from datetime import datetime

from backend.memory.code_memory import CodeMemory, get_code_memory, initialize_code_memory


class MemoryTier(str, Enum):
    """7 Memory Tiers"""
    SHORT_TERM = "short_term"      # Current conversation context (RAM)
    WORKING = "working"            # Active task context (RAM)
    EPISODIC = "episodic"          # Past experiences (Mem0)
    SEMANTIC = "semantic"          # Knowledge/facts (ChromaDB)
    CODE = "code"                  # Code embeddings (CodeBERT + ChromaDB)
    GRAPH = "graph"                # Relationships (Neo4j)
    PROCEDURAL = "procedural"      # Skills/procedures (Plugin system)
    REFLECTIVE = "reflective"      # Self-improvement (Meta-learning)


@dataclass
class MemoryConfig:
    """Memory system configuration"""
    # Code Memory
    code_memory_enabled: bool = True
    code_collection: str = "jarvis_code_memory"
    code_persist_dir: str = "./data/chromadb"
    code_embedding_model: str = "nomic-embed-text:latest"
    code_embedding_provider: str = "ollama"

    # Semantic Memory (general knowledge)
    semantic_memory_enabled: bool = True
    semantic_collection: str = "jarvis_semantic_memory"
    semantic_persist_dir: str = "./data/chromadb"
    semantic_embedding_model: str = "nomic-embed-text:latest"

    # Episodic Memory (Mem0)
    episodic_memory_enabled: bool = False  # Requires Mem0 setup
    episodic_user_id: str = "default"

    # Graph Memory (Neo4j)
    graph_memory_enabled: bool = False  # Requires Neo4j
    graph_uri: str = "bolt://localhost:7687"
    graph_user: str = "neo4j"
    graph_password: str = "password"

    # Short-term / Working (in-memory)
    short_term_max_tokens: int = 8000
    working_max_items: int = 100


class MemoryManager:
    """Manages all memory tiers"""

    def __init__(self, config: Optional[MemoryConfig] = None):
        self.config = config or MemoryConfig()
        self._code_memory: Optional[CodeMemory] = None
        self._initialized = False

        # In-memory tiers
        self._short_term: List[Dict[str, Any]] = []  # Conversation history
        self._working: Dict[str, Any] = {}  # Task context

    async def initialize(self):
        """Initialize all memory tiers"""
        if self._initialized:
            return

        # Initialize Code Memory
        if self.config.code_memory_enabled:
            self._code_memory = await initialize_code_memory(
                collection_name=self.config.code_collection,
                persist_dir=self.config.code_persist_dir,
                embedding_model=self.config.code_embedding_model,
                embedding_provider=self.config.code_embedding_provider,
            )

        self._initialized = True
        print("✅ MemoryManager initialized")

    @property
    def code_memory(self) -> Optional[CodeMemory]:
        return self._code_memory

    # Short-term memory (conversation)
    def add_short_term(self, role: str, content: str, metadata: Dict = None):
        """Add to short-term memory"""
        self._short_term.append({
            "role": role,
            "content": content,
            "timestamp": datetime.utcnow().isoformat(),
            "metadata": metadata or {},
        })
        # Trim to max tokens (approximate)
        self._trim_short_term()

    def get_short_term(self, max_items: int = 20) -> List[Dict]:
        """Get recent short-term memory"""
        return self._short_term[-max_items:]

    def clear_short_term(self):
        """Clear short-term memory"""
        self._short_term.clear()

    def _trim_short_term(self):
        """Trim short-term memory to token limit"""
        # Rough token estimation: 1 token ≈ 4 chars
        total_chars = sum(len(item["content"]) for item in self._short_term)
        max_chars = self.config.short_term_max_tokens * 4

        while total_chars > max_chars and len(self._short_term) > 1:
            removed = self._short_term.pop(0)
            total_chars -= len(removed["content"])

    # Working memory (task context)
    def set_working(self, key: str, value: Any):
        """Set working memory value"""
        if len(self._working) >= self.config.working_max_items:
            # Remove oldest
            oldest = next(iter(self._working))
            del self._working[oldest]
        self._working[key] = {
            "value": value,
            "timestamp": datetime.utcnow().isoformat(),
        }

    def get_working(self, key: str, default: Any = None) -> Any:
        """Get working memory value"""
        item = self._working.get(key)
        return item["value"] if item else default

    def delete_working(self, key: str) -> bool:
        """Delete working memory key"""
        if key in self._working:
            del self._working[key]
            return True
        return False

    def clear_working(self):
        """Clear working memory"""
        self._working.clear()

    # Code memory operations
    async def index_code(self, path: str, recursive: bool = True) -> Dict[str, int]:
        """Index code files"""
        if not self._code_memory:
            return {"error": "Code memory not initialized"}

        from backend.tools.code_embedder import CodeEmbedder
        embedder = CodeEmbedder(self._code_memory)

        if Path(path).is_file():
            count = await embedder.index_file(path)
            return {"indexed": count, "files": 1}
        else:
            return await embedder.index_directory(path, recursive=recursive)

    async def search_code(
        self,
        query: str,
        n_results: int = 10,
        element_types: List[str] = None,
    ) -> List[Dict]:
        """Search code semantically"""
        if not self._code_memory:
            return [{"error": "Code memory not initialized"}]

        from backend.memory.code_memory import CodeElementType
        types = [CodeElementType(t) for t in element_types] if element_types else None

        results = await self._code_memory.search(query, n_results, types)
        return [
            {
                "name": r.element.name,
                "type": r.element.type.value,
                "file": r.element.file_path,
                "lines": f"{r.element.line_start}-{r.element.line_end}",
                "signature": r.element.signature,
                "docstring": r.element.docstring,
                "score": r.score,
            }
            for r in results
        ]

    async def find_similar_code(self, element_id: str, n_results: int = 10) -> List[Dict]:
        """Find similar code elements"""
        if not self._code_memory:
            return [{"error": "Code memory not initialized"}]

        results = await self._code_memory.find_similar(element_id, n_results)
        return [
            {
                "name": r.element.name,
                "type": r.element.type.value,
                "file": r.element.file_path,
                "score": r.score,
            }
            for r in results
        ]

    def get_stats(self) -> Dict[str, Any]:
        """Get memory statistics"""
        stats = {
            "short_term_items": len(self._short_term),
            "working_items": len(self._working),
            "initialized": self._initialized,
        }

        if self._code_memory:
            stats["code_memory"] = self._code_memory.get_stats()

        return stats


# Global instance
_memory_manager: Optional[MemoryManager] = None


def get_memory_manager(config: Optional[MemoryConfig] = None) -> MemoryManager:
    """Get global memory manager"""
    global _memory_manager
    if _memory_manager is None:
        _memory_manager = MemoryManager(config)
    return _memory_manager


async def initialize_memory(config: Optional[MemoryConfig] = None) -> MemoryManager:
    """Initialize global memory manager"""
    manager = get_memory_manager(config)
    await manager.initialize()
    return manager