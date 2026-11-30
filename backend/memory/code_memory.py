"""
Code Memory (CODE_MEMORY Tier)
==============================
Semantic code search using CodeBERT/GraphCodeBERT embeddings + ChromaDB.
"""

import os
import hashlib
import json
import asyncio
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

import chromadb
from chromadb.config import Settings

from backend.llm import get_best_client_for_task
from backend.config import get_llm_config


class CodeElementType(str, Enum):
    """Types of code elements"""
    FUNCTION = "function"
    CLASS = "class"
    METHOD = "method"
    VARIABLE = "variable"
    IMPORT = "import"
    MODULE = "module"
    PATTERN = "pattern"  # Design patterns, anti-patterns


@dataclass
class CodeElement:
    """Represents a code element with embedding"""
    id: str
    type: CodeElementType
    name: str
    qualified_name: str  # module.class.method
    file_path: str
    line_start: int
    line_end: int
    source_code: str
    docstring: Optional[str] = None
    signature: Optional[str] = None
    complexity: int = 0
    dependencies: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    embedding: Optional[List[float]] = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)

    def to_chroma_doc(self) -> Dict[str, Any]:
        """Convert to ChromaDB document format"""
        return {
            "id": self.id,
            "document": self._build_search_text(),
            "metadata": {
                "type": self.type.value,
                "name": self.name,
                "qualified_name": self.qualified_name,
                "file_path": self.file_path,
                "line_start": self.line_start,
                "line_end": self.line_end,
                "signature": self.signature or "",
                "docstring": self.docstring or "",
                "complexity": self.complexity,
                "dependencies": json.dumps(self.dependencies),
                "metadata": json.dumps(self.metadata),
                "created_at": self.created_at.isoformat(),
                "updated_at": self.updated_at.isoformat(),
            }
        }

    def _build_search_text(self) -> str:
        """Build text for semantic search"""
        parts = [
            f"Type: {self.type.value}",
            f"Name: {self.name}",
            f"Qualified: {self.qualified_name}",
            f"File: {self.file_path}",
        ]
        if self.signature:
            parts.append(f"Signature: {self.signature}")
        if self.docstring:
            parts.append(f"Docstring: {self.docstring}")
        parts.append(f"Code:\n{self.source_code}")
        return "\n\n".join(parts)


@dataclass
class SearchResult:
    """Code search result"""
    element: CodeElement
    score: float
    distance: float


class CodeMemory:
    """Semantic code memory using embeddings + ChromaDB"""

    def __init__(
        self,
        collection_name: str = "jarvis_code_memory",
        persist_dir: str = "./data/chromadb",
        embedding_model: str = "nomic-embed-text:latest",
        embedding_provider: str = "ollama",
    ):
        self.collection_name = collection_name
        self.persist_dir = persist_dir
        self.embedding_model = embedding_model
        self.embedding_provider = embedding_provider

        # Initialize ChromaDB
        self._client: Optional[chromadb.PersistentClient] = None
        self._collection = None
        self._embedding_client = None

        # Stats
        self._stats = {
            "indexed_elements": 0,
            "last_indexed": None,
            "total_files": 0,
        }

    async def initialize(self):
        """Initialize ChromaDB and embedding client"""
        # Create persist directory
        os.makedirs(self.persist_dir, exist_ok=True)

        # Initialize ChromaDB
        self._client = chromadb.PersistentClient(
            path=self.persist_dir,
            settings=Settings(anonymized_telemetry=False),
        )

        # Get or create collection
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

        # Initialize embedding client
        self._embedding_client = get_best_client_for_task(
            "embedding",
            prefer_local=True,
        )

        # Load stats
        count = self._collection.count()
        self._stats["indexed_elements"] = count

        print(f"✅ CodeMemory initialized: {count} elements in '{self.collection_name}'")

    @property
    def collection(self):
        if self._collection is None:
            raise RuntimeError("CodeMemory not initialized. Call initialize() first.")
        return self._collection

    async def _get_embeddings(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for texts"""
        if not self._embedding_client:
            raise RuntimeError("Embedding client not initialized")

        return await self._embedding_client.embed(texts)

    def _generate_id(self, file_path: str, qualified_name: str) -> str:
        """Generate unique ID for code element"""
        content = f"{file_path}:{qualified_name}"
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    async def index_element(self, element: CodeElement) -> bool:
        """Index a single code element"""
        try:
            # Generate embedding if not present
            if element.embedding is None:
                search_text = element._build_search_text()
                embeddings = await self._get_embeddings([search_text])
                element.embedding = embeddings[0]

            # Upsert to ChromaDB
            doc = element.to_chroma_doc()
            self.collection.upsert(
                ids=[doc["id"]],
                documents=[doc["document"]],
                metadatas=[doc["metadata"]],
                embeddings=[element.embedding],
            )

            self._stats["indexed_elements"] = self.collection.count()
            return True

        except Exception as e:
            print(f"Failed to index element {element.id}: {e}")
            return False

    async def index_elements(self, elements: List[CodeElement]) -> int:
        """Batch index multiple elements"""
        if not elements:
            return 0

        # Generate embeddings for all
        search_texts = [e._build_search_text() for e in elements]
        embeddings = await self._get_embeddings(search_texts)

        # Prepare batch
        ids = []
        documents = []
        metadatas = []
        embs = []

        for element, embedding in zip(elements, embeddings):
            element.embedding = embedding
            doc = element.to_chroma_doc()
            ids.append(doc["id"])
            documents.append(doc["document"])
            metadatas.append(doc["metadata"])
            embs.append(embedding)

        # Batch upsert
        self.collection.upsert(
            ids=ids,
            documents=documents,
            metadatas=metadatas,
            embeddings=embs,
        )

        self._stats["indexed_elements"] = self.collection.count()
        return len(elements)

    async def search(
        self,
        query: str,
        n_results: int = 10,
        element_types: Optional[List[CodeElementType]] = None,
        file_pattern: Optional[str] = None,
    ) -> List[SearchResult]:
        """Semantic search for code elements"""
        # Generate query embedding
        query_embedding = (await self._get_embeddings([query]))[0]

        # Build where filter
        where = {}
        if element_types:
            where["type"] = {"$in": [t.value for t in element_types]}
        if file_pattern:
            where["file_path"] = {"$like": file_pattern}

        # Search
        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results,
            where=where if where else None,
            include=["documents", "metadatas", "distances"],
        )

        # Convert to SearchResult objects
        search_results = []
        if results["ids"] and results["ids"][0]:
            for i, (id_, doc, metadata, distance) in enumerate(zip(
                results["ids"][0],
                results["documents"][0],
                results["metadatas"][0],
                results["distances"][0],
            )):
                element = self._metadata_to_element(id_, metadata, doc)
                score = 1.0 - distance  # Cosine similarity
                search_results.append(SearchResult(
                    element=element,
                    score=score,
                    distance=distance,
                ))

        return search_results

    async def search_by_name(
        self,
        name: str,
        n_results: int = 10,
        exact: bool = False,
    ) -> List[SearchResult]:
        """Search by element name (exact or fuzzy)"""
        where = {}
        if exact:
            where["name"] = name
        else:
            where["name"] = {"$like": f"%{name}%"}

        results = self.collection.query(
            query_texts=[name],
            n_results=n_results,
            where=where,
            include=["documents", "metadatas", "distances"],
        )

        search_results = []
        if results["ids"] and results["ids"][0]:
            for id_, doc, metadata, distance in zip(
                results["ids"][0],
                results["documents"][0],
                results["metadatas"][0],
                results["distances"][0],
            ):
                element = self._metadata_to_element(id_, metadata, doc)
                score = 1.0 - distance
                search_results.append(SearchResult(
                    element=element,
                    score=score,
                    distance=distance,
                ))

        return search_results

    async def find_similar(
        self,
        element_id: str,
        n_results: int = 10,
    ) -> List[SearchResult]:
        """Find elements similar to a given element"""
        # Get element embedding
        result = self.collection.get(ids=[element_id], include=["embeddings"])
        if not result["ids"]:
            return []

        embedding = result["embeddings"][0]

        # Search similar
        results = self.collection.query(
            query_embeddings=[embedding],
            n_results=n_results + 1,  # +1 to exclude self
            include=["documents", "metadatas", "distances"],
        )

        search_results = []
        if results["ids"] and results["ids"][0]:
            for id_, doc, metadata, distance in zip(
                results["ids"][0],
                results["documents"][0],
                results["metadatas"][0],
                results["distances"][0],
            ):
                if id_ == element_id:
                    continue  # Skip self
                element = self._metadata_to_element(id_, metadata, doc)
                score = 1.0 - distance
                search_results.append(SearchResult(
                    element=element,
                    score=score,
                    distance=distance,
                ))

        return search_results[:n_results]

    async def get_element(self, element_id: str) -> Optional[CodeElement]:
        """Get element by ID"""
        result = self.collection.get(ids=[element_id], include=["documents", "metadatas"])
        if not result["ids"]:
            return None

        return self._metadata_to_element(
            result["ids"][0],
            result["metadatas"][0],
            result["documents"][0],
        )

    async def delete_element(self, element_id: str) -> bool:
        """Delete element by ID"""
        try:
            self.collection.delete(ids=[element_id])
            self._stats["indexed_elements"] = self.collection.count()
            return True
        except Exception:
            return False

    async def delete_by_file(self, file_path: str) -> int:
        """Delete all elements from a file"""
        try:
            # Get all IDs for this file
            results = self.collection.get(
                where={"file_path": file_path},
                include=["metadatas"],
            )

            if results["ids"]:
                self.collection.delete(ids=results["ids"])
                deleted = len(results["ids"])
                self._stats["indexed_elements"] = self.collection.count()
                return deleted
            return 0
        except Exception:
            return 0

    async def update_element(self, element: CodeElement) -> bool:
        """Update an existing element"""
        element.updated_at = datetime.utcnow()
        return await self.index_element(element)

    def _metadata_to_element(self, id_: str, metadata: Dict, document: str) -> CodeElement:
        """Convert ChromaDB metadata back to CodeElement"""
        return CodeElement(
            id=id_,
            type=CodeElementType(metadata["type"]),
            name=metadata["name"],
            qualified_name=metadata["qualified_name"],
            file_path=metadata["file_path"],
            line_start=metadata["line_start"],
            line_end=metadata["line_end"],
            source_code=document.split("Code:\n")[-1] if "Code:\n" in document else "",
            docstring=metadata.get("docstring") or None,
            signature=metadata.get("signature") or None,
            complexity=metadata.get("complexity", 0),
            dependencies=json.loads(metadata.get("dependencies", "[]")),
            metadata=json.loads(metadata.get("metadata", "{}")),
        )

    def get_stats(self) -> Dict[str, Any]:
        """Get memory statistics"""
        return {
            **self._stats,
            "collection_name": self.collection_name,
            "persist_dir": self.persist_dir,
            "embedding_model": self.embedding_model,
        }

    async def clear(self) -> bool:
        """Clear all indexed elements"""
        try:
            self._client.delete_collection(self.collection_name)
            self._collection = self._client.create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"},
            )
            self._stats["indexed_elements"] = 0
            return True
        except Exception:
            return False


# Global instance
_code_memory: Optional[CodeMemory] = None


def get_code_memory(
    collection_name: str = "jarvis_code_memory",
    persist_dir: str = "./data/chromadb",
    embedding_model: str = "nomic-embed-text:latest",
    embedding_provider: str = "ollama",
) -> CodeMemory:
    """Get or create global CodeMemory instance"""
    global _code_memory
    if _code_memory is None:
        _code_memory = CodeMemory(
            collection_name=collection_name,
            persist_dir=persist_dir,
            embedding_model=embedding_model,
            embedding_provider=embedding_provider,
        )
    return _code_memory


async def initialize_code_memory(**kwargs) -> CodeMemory:
    """Initialize global code memory"""
    memory = get_code_memory(**kwargs)
    await memory.initialize()
    return memory