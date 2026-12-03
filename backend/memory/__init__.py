"""
JARVIS OMEGA - Memory Package
==============================
7-Tier Memory Architecture + Code Memory:
1. Short-term: Immediate context (in-memory LRU + TTL)
2. Working: Active task memory (in-memory)
3. Episodic: Personal experiences (Mem0 + local fallback)
4. Semantic: Facts & knowledge (ChromaDB + local fallback)
5. Graph: Relationships (Neo4j + local Graph fallback)
6. Procedural: Skills & procedures (local)
7. Reflective: Self-improvement logs (local)
"""

from .memory_manager import (
    MemoryManager,
    MemoryTier,
    MemoryEntry,
    compute_content_hash,
    normalize_user_id,
    extract_entities_and_keywords,
    get_memory_manager,
    init_memory_manager,
    shutdown_memory_manager,
)

from .short_term import (
    ShortTermMemory,
    ShortTermConfig,
    get_short_term_memory,
)

from .working import (
    WorkingMemory,
    WorkingConfig,
)

from .episodic import (
    EpisodicMemory,
    EpisodicConfig,
    get_episodic_memory,
)

from .semantic import (
    SemanticMemory,
    SemanticConfig,
    get_semantic_memory,
)

from .graph import (
    GraphMemory,
    GraphConfig,
    get_graph_memory,
)

from .procedural import (
    ProceduralMemory,
    ProceduralConfig,
)

from .reflective import (
    ReflectiveMemory,
    ReflectiveConfig,
)

from .code_memory import (
    CodeMemory,
    CodeEmbedding,
    get_code_memory,
)

__all__ = [
    # Memory Manager
    "MemoryManager",
    "MemoryTier",
    "MemoryEntry",
    "compute_content_hash",
    "normalize_user_id",
    "extract_entities_and_keywords",
    "get_memory_manager",
    "init_memory_manager",
    "shutdown_memory_manager",

    # Short-term
    "ShortTermMemory",
    "ShortTermConfig",
    "get_short_term_memory",

    # Working
    "WorkingMemory",
    "WorkingConfig",

    # Episodic
    "EpisodicMemory",
    "EpisodicConfig",
    "get_episodic_memory",

    # Semantic
    "SemanticMemory",
    "SemanticConfig",
    "get_semantic_memory",

    # Graph
    "GraphMemory",
    "GraphConfig",
    "get_graph_memory",

    # Procedural
    "ProceduralMemory",
    "ProceduralConfig",

    # Reflective
    "ReflectiveMemory",
    "ReflectiveConfig",

    # Code Memory
    "CodeMemory",
    "CodeEmbedding",
    "get_code_memory",
]
