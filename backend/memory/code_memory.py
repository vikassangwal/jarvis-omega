"""
JARVIS OMEGA - Code Memory (CODE_MEMORY Tier)
Semantic code search using CodeBERT/GraphCodeBERT embeddings + ChromaDB,
with strict user_id isolation, local fallback, TTL, export, and user deletion.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

try:
    import chromadb
    from chromadb.config import Settings
    HAS_CHROMADB = True
except ImportError:
    chromadb = Settings = None  # type: ignore[assignment]
    HAS_CHROMADB = False

try:
    from sentence_transformers import SentenceTransformer
    HAS_SENTENCE_TRANSFORMERS = True
except ImportError:
    SentenceTransformer = None  # type: ignore[assignment]
    HAS_SENTENCE_TRANSFORMERS = False

from .memory_manager import (
    MemoryEntry as MemoryItem,
    MemoryTier,
    compute_content_hash,
    normalize_user_id,
)

logger = logging.getLogger("jarvis.memory.code")


@dataclass
class CodeEmbedding:
    """Code embedding with metadata and user_id scoping."""

    id: str
    content: str
    embedding: list[float]
    file_path: str
    language: str
    element_type: str  # function, class, method, module, pattern
    name: str
    signature: Optional[str] = None
    docstring: Optional[str] = None
    start_line: int = 0
    end_line: int = 0
    complexity: Optional[float] = None
    dependencies: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    repo: str = ""
    commit: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    user_id: str = "default"
    provenance: str = "code_analysis"
    created_by_agent: Optional[str] = None
    expires_at: Optional[float] = None
    content_hash: str = ""

    def __post_init__(self) -> None:
        self.user_id = normalize_user_id(self.user_id)
        if not self.content_hash:
            self.content_hash = compute_content_hash(self.content)

    def is_expired(self, now: float | None = None) -> bool:
        if self.expires_at is None:
            return False
        current = time.time() if now is None else now
        return current >= float(self.expires_at)

    def to_chroma_metadata(self) -> dict[str, Any]:
        """Convert to ChromaDB metadata."""
        return {
            "file_path": self.file_path,
            "language": self.language,
            "element_type": self.element_type,
            "name": self.name,
            "signature": self.signature or "",
            "docstring": self.docstring or "",
            "start_line": self.start_line,
            "end_line": self.end_line,
            "complexity": self.complexity or 0.0,
            "dependencies": json.dumps(self.dependencies),
            "tags": json.dumps(self.tags),
            "repo": self.repo,
            "commit": self.commit,
            "created_at": self.created_at.isoformat(),
            "user_id": self.user_id,
            "provenance": self.provenance,
            "created_by_agent": self.created_by_agent or "",
            "expires_at": self.expires_at if self.expires_at is not None else -1.0,
            "content_hash": self.content_hash,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "content": self.content,
            "embedding": self.embedding,
            **self.to_chroma_metadata(),
            "dependencies": list(self.dependencies),
            "tags": list(self.tags),
            "expires_at": self.expires_at,
            "created_by_agent": self.created_by_agent,
        }

    @classmethod
    def from_chroma(cls, doc: dict, embedding: list[float]) -> "CodeEmbedding":
        """Create from ChromaDB document."""
        meta = doc.get("metadata", {})
        raw_exp = meta.get("expires_at")
        expires_at = None if (raw_exp is None or raw_exp == -1.0) else float(raw_exp)
        raw_deps = meta.get("dependencies", "[]")
        raw_tags = meta.get("tags", "[]")
        deps = json.loads(raw_deps) if isinstance(raw_deps, str) else list(raw_deps or [])
        tags = json.loads(raw_tags) if isinstance(raw_tags, str) else list(raw_tags or [])
        return cls(
            id=doc["id"],
            content=doc["document"],
            embedding=embedding,
            file_path=meta.get("file_path", ""),
            language=meta.get("language", ""),
            element_type=meta.get("element_type", ""),
            name=meta.get("name", ""),
            signature=meta.get("signature") or None,
            docstring=meta.get("docstring") or None,
            start_line=int(meta.get("start_line", 0)),
            end_line=int(meta.get("end_line", 0)),
            complexity=meta.get("complexity"),
            dependencies=deps,
            tags=tags,
            repo=meta.get("repo", ""),
            commit=meta.get("commit", ""),
            created_at=datetime.fromisoformat(meta.get("created_at", datetime.now().isoformat())),
            user_id=normalize_user_id(meta.get("user_id", "default")),
            provenance=meta.get("provenance", "code_analysis"),
            created_by_agent=meta.get("created_by_agent") or None,
            expires_at=expires_at,
            content_hash=meta.get("content_hash", ""),
        )


class CodeMemory:
    """
    Semantic code memory using vector embeddings + ChromaDB (with local fallback).
    Enforces strict user_id isolation across all operations.
    """

    MODELS = {
        "codebert": "microsoft/codebert-base",
        "graphcodebert": "microsoft/graphcodebert-base",
        "unixcoder": "microsoft/unixcoder-base",
        "codebert-python": "microsoft/codebert-base-python",
        "minilm": "sentence-transformers/all-MiniLM-L6-v2",
        "minilm-code": "sentence-transformers/all-MiniLM-L6-v2",
    }

    def __init__(
        self,
        collection_name: str = "code_memory",
        model_name: str = "graphcodebert",
        persist_dir: str = "./data/chromadb",
        embedding_dim: int = 768,
    ):
        self.collection_name = collection_name
        self.model_name = model_name
        self.persist_dir = Path(persist_dir)
        self.embedding_dim = embedding_dim

        self._model: Optional[Any] = None
        self._client: Optional[Any] = None
        self._collection = None
        self._fallback_store: dict[str, dict[str, Any]] = {}
        self._fallback_path = self.persist_dir / f"{self.collection_name}_fallback.json"
        self._initialized = False

    async def initialize(self):
        """Initialize model and ChromaDB (or fallback store when unavailable)."""
        self.persist_dir.mkdir(parents=True, exist_ok=True)

        if self._fallback_path.exists():
            try:
                self._fallback_store = json.loads(self._fallback_path.read_text(encoding="utf-8"))
            except Exception:
                self._fallback_store = {}

        if HAS_SENTENCE_TRANSFORMERS:
            try:
                model_path = self.MODELS.get(self.model_name, self.model_name)
                self._model = SentenceTransformer(model_path)
            except Exception as e:
                logger.warning(f"CodeMemory embedding model init failed: {e}")

        if HAS_CHROMADB:
            try:
                self._client = chromadb.PersistentClient(
                    path=str(self.persist_dir),
                    settings=Settings(anonymized_telemetry=False),
                )
                self._collection = self._client.get_or_create_collection(
                    name=self.collection_name,
                    metadata={"hnsw:space": "cosine"},
                )
            except Exception as e:
                logger.warning(f"CodeMemory ChromaDB init failed: {e}")

        self._initialized = True

    def _save_fallback(self) -> None:
        try:
            self.persist_dir.mkdir(parents=True, exist_ok=True)
            self._fallback_path.write_text(
                json.dumps(self._fallback_store, default=str),
                encoding="utf-8",
            )
        except Exception as e:
            logger.warning(f"Failed to save CodeMemory fallback: {e}")

    def _generate_id(
        self,
        file_path: str,
        name: str,
        element_type: str,
        user_id: str = "default",
    ) -> str:
        """Generate deterministic user-scoped ID for code element."""
        uid = normalize_user_id(user_id)
        content = f"{uid}:{file_path}:{name}:{element_type}"
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    async def embed_code(self, code: str) -> list[float]:
        """Generate embedding for code snippet."""
        if self._model is None:
            return []
        loop = asyncio.get_running_loop()
        embedding = await loop.run_in_executor(None, self._model.encode, code)
        return embedding.tolist()

    async def embed_batch(self, codes: list[str]) -> list[list[float]]:
        """Generate embeddings for multiple code snippets."""
        if self._model is None:
            return [[] for _ in codes]
        loop = asyncio.get_running_loop()
        embeddings = await loop.run_in_executor(None, self._model.encode, codes)
        return [e.tolist() for e in embeddings]

    async def add_code_element(
        self,
        file_path: str,
        content: str,
        language: str,
        element_type: str,
        name: str,
        signature: Optional[str] = None,
        docstring: Optional[str] = None,
        start_line: int = 0,
        end_line: int = 0,
        complexity: Optional[float] = None,
        dependencies: Optional[list[str]] = None,
        tags: Optional[list[str]] = None,
        repo: str = "",
        commit: str = "",
        user_id: str = "default",
        provenance: str = "code_analysis",
        created_by_agent: Optional[str] = None,
        expires_at: Optional[float] = None,
    ) -> str:
        """Add a code element to memory scoped to user_id."""
        uid = normalize_user_id(user_id)
        element_id = self._generate_id(file_path, name, element_type, user_id=uid)
        searchable_content = self._create_searchable_content(
            content, name, signature, docstring, element_type
        )
        embedding = await self.embed_code(searchable_content)
        c_hash = compute_content_hash(searchable_content)

        metadata = {
            "file_path": file_path,
            "language": language,
            "element_type": element_type,
            "name": name,
            "signature": signature or "",
            "docstring": docstring or "",
            "start_line": start_line,
            "end_line": end_line,
            "complexity": complexity or 0.0,
            "dependencies": json.dumps(dependencies or []),
            "tags": json.dumps(tags or []),
            "repo": repo,
            "commit": commit,
            "created_at": datetime.now().isoformat(),
            "user_id": uid,
            "provenance": provenance,
            "created_by_agent": created_by_agent or "",
            "expires_at": expires_at if expires_at is not None else -1.0,
            "content_hash": c_hash,
        }

        if self._collection is not None and embedding:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(
                None,
                lambda: self._collection.upsert(
                    ids=[element_id],
                    documents=[searchable_content],
                    embeddings=[embedding],
                    metadatas=[metadata],
                ),
            )

        self._fallback_store[element_id] = {
            "id": element_id,
            "document": searchable_content,
            "embedding": embedding,
            "metadata": metadata,
        }
        self._save_fallback()
        return element_id

    def _create_searchable_content(
        self,
        code: str,
        name: str,
        signature: Optional[str],
        docstring: Optional[str],
        element_type: str,
    ) -> str:
        parts = [f"Type: {element_type}", f"Name: {name}"]
        if signature:
            parts.append(f"Signature: {signature}")
        if docstring:
            parts.append(f"Docstring: {docstring}")
        parts.append(f"Code:\n{code}")
        return "\n\n".join(parts)

    async def search(
        self,
        query: str,
        n_results: int = 10,
        language: Optional[str] = None,
        element_type: Optional[str] = None,
        repo: Optional[str] = None,
        min_score: float = 0.0,
        user_id: str = "default",
    ) -> list[CodeEmbedding]:
        """Search for similar code elements strictly within user_id."""
        uid = normalize_user_id(user_id)
        query_embedding = await self.embed_code(query)

        if self._collection is not None and query_embedding:
            filters: list[dict[str, Any]] = [{"user_id": uid}]
            if language:
                filters.append({"language": language})
            if element_type:
                filters.append({"element_type": element_type})
            if repo:
                filters.append({"repo": repo})
            where: dict[str, Any] = filters[0] if len(filters) == 1 else {"$and": filters}

            loop = asyncio.get_running_loop()
            results = await loop.run_in_executor(
                None,
                lambda: self._collection.query(
                    query_embeddings=[query_embedding],
                    n_results=n_results,
                    where=where,
                    include=["documents", "embeddings", "metadatas", "distances"],
                ),
            )
            embeddings: list[CodeEmbedding] = []
            if results["ids"] and results["ids"][0]:
                for i, doc_id in enumerate(results["ids"][0]):
                    distance = results["distances"][0][i] if results.get("distances") else 0
                    score = 1.0 - distance
                    if score >= min_score:
                        item = CodeEmbedding.from_chroma(
                            {
                                "id": doc_id,
                                "document": results["documents"][0][i],
                                "metadata": results["metadatas"][0][i],
                            },
                            results["embeddings"][0][i] if results.get("embeddings") else [],
                        )
                        if item.user_id == uid and not item.is_expired():
                            embeddings.append(item)
            return embeddings

        # Fallback keyword search
        query_lower = query.lower().strip()
        tokens = [t for t in query_lower.split() if t]
        scored: list[tuple[float, CodeEmbedding]] = []
        for doc in self._fallback_store.values():
            item = CodeEmbedding.from_chroma(doc, doc.get("embedding", []))
            if item.user_id != uid or item.is_expired():
                continue
            if language and item.language != language:
                continue
            if element_type and item.element_type != element_type:
                continue
            if repo and item.repo != repo:
                continue
            haystack = item.content.lower()
            if not query_lower:
                score = 1.0
            elif query_lower in haystack:
                score = 1.0
            elif tokens:
                hits = sum(1 for t in tokens if t in haystack)
                score = hits / len(tokens) if hits else 0.0
            else:
                score = 0.0
            if score > 0 and score >= min_score:
                scored.append((score, item))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [x[1] for x in scored[:n_results]]

    async def search_by_name(
        self,
        name: str,
        n_results: int = 10,
        user_id: str = "default",
        **kwargs,
    ) -> list[CodeEmbedding]:
        return await self.search(f"name:{name}", n_results=n_results, user_id=user_id, **kwargs)

    async def search_by_signature(
        self,
        signature: str,
        n_results: int = 10,
        user_id: str = "default",
        **kwargs,
    ) -> list[CodeEmbedding]:
        return await self.search(f"signature:{signature}", n_results=n_results, user_id=user_id, **kwargs)

    async def find_similar(
        self,
        element_id: str,
        n_results: int = 10,
        user_id: str = "default",
        **kwargs,
    ) -> list[CodeEmbedding]:
        uid = normalize_user_id(user_id)
        existing = await self.get_element(element_id, user_id=uid)
        if not existing:
            return []
        results = await self.search(existing.name, n_results=n_results + 1, user_id=uid, **kwargs)
        return [r for r in results if r.id != element_id][:n_results]

    async def get_element(
        self,
        element_id: str,
        user_id: str = "default",
    ) -> Optional[CodeEmbedding]:
        """Get a specific code element by ID strictly scoped to user_id."""
        uid = normalize_user_id(user_id)
        if element_id in self._fallback_store:
            doc = self._fallback_store[element_id]
            item = CodeEmbedding.from_chroma(doc, doc.get("embedding", []))
            if item.user_id != uid or item.is_expired():
                return None
            return item

        if self._collection is not None:
            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(
                None,
                lambda: self._collection.get(
                    ids=[element_id],
                    include=["documents", "embeddings", "metadatas"],
                ),
            )
            if result["ids"]:
                item = CodeEmbedding.from_chroma(
                    {
                        "id": result["ids"][0],
                        "document": result["documents"][0],
                        "metadata": result["metadatas"][0],
                    },
                    result["embeddings"][0] if result.get("embeddings") else [],
                )
                if item.user_id == uid and not item.is_expired():
                    return item
        return None

    async def update_element(
        self,
        element_id: str,
        user_id: str = "default",
        **updates,
    ) -> bool:
        """Update a code element strictly owned by user_id."""
        uid = normalize_user_id(user_id)
        existing = await self.get_element(element_id, user_id=uid)
        if not existing:
            return False

        for key, value in updates.items():
            if key == "user_id":
                continue
            if hasattr(existing, key):
                setattr(existing, key, value)

        searchable = self._create_searchable_content(
            existing.content,
            existing.name,
            existing.signature,
            existing.docstring,
            existing.element_type,
        )
        existing.content_hash = compute_content_hash(searchable)
        if "content" in updates or "name" in updates or "signature" in updates:
            embedding = await self.embed_code(searchable)
            existing.embedding = embedding

        if self._collection is not None and existing.embedding:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(
                None,
                lambda: self._collection.update(
                    ids=[element_id],
                    documents=[searchable],
                    embeddings=[existing.embedding],
                    metadatas=[existing.to_chroma_metadata()],
                ),
            )

        self._fallback_store[element_id] = {
            "id": element_id,
            "document": searchable,
            "embedding": existing.embedding,
            "metadata": existing.to_chroma_metadata(),
        }
        self._save_fallback()
        return True

    async def delete_element(self, element_id: str, user_id: str = "default") -> bool:
        """Delete a code element strictly owned by user_id."""
        uid = normalize_user_id(user_id)
        existing = await self.get_element(element_id, user_id=uid)
        if not existing:
            return False

        if self._collection is not None:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, lambda: self._collection.delete(ids=[element_id]))

        self._fallback_store.pop(element_id, None)
        self._save_fallback()
        return True

    async def delete_by_file(self, file_path: str, user_id: str = "default") -> int:
        uid = normalize_user_id(user_id)
        matching = [
            eid for eid, doc in self._fallback_store.items()
            if doc.get("metadata", {}).get("file_path") == file_path
            and normalize_user_id(doc.get("metadata", {}).get("user_id", "default")) == uid
        ]
        for eid in matching:
            await self.delete_element(eid, user_id=uid)
        return len(matching)

    async def delete_by_repo(self, repo: str, user_id: str = "default") -> int:
        uid = normalize_user_id(user_id)
        matching = [
            eid for eid, doc in self._fallback_store.items()
            if doc.get("metadata", {}).get("repo") == repo
            and normalize_user_id(doc.get("metadata", {}).get("user_id", "default")) == uid
        ]
        for eid in matching:
            await self.delete_element(eid, user_id=uid)
        return len(matching)

    async def delete_user_memories(self, user_id: str) -> int:
        """Delete all code elements owned by user_id."""
        uid = normalize_user_id(user_id)
        matching = [
            eid for eid, doc in self._fallback_store.items()
            if normalize_user_id(doc.get("metadata", {}).get("user_id", "default")) == uid
        ]
        for eid in matching:
            self._fallback_store.pop(eid, None)
        if matching:
            self._save_fallback()
        if self._collection is not None:
            try:
                loop = asyncio.get_running_loop()
                await loop.run_in_executor(
                    None, lambda: self._collection.delete(where={"user_id": uid})
                )
            except Exception:
                pass
        return len(matching)

    async def list_elements(
        self,
        language: Optional[str] = None,
        element_type: Optional[str] = None,
        repo: Optional[str] = None,
        limit: int = 100,
        user_id: str = "default",
    ) -> list[CodeEmbedding]:
        """List code elements strictly scoped to user_id."""
        uid = normalize_user_id(user_id)
        items: list[CodeEmbedding] = []
        for doc in self._fallback_store.values():
            item = CodeEmbedding.from_chroma(doc, doc.get("embedding", []))
            if item.user_id != uid or item.is_expired():
                continue
            if language and item.language != language:
                continue
            if element_type and item.element_type != element_type:
                continue
            if repo and item.repo != repo:
                continue
            items.append(item)
            if len(items) >= limit:
                break
        return items

    async def get_stats(self) -> dict:
        languages: dict[str, int] = {}
        types: dict[str, int] = {}
        repos: dict[str, int] = {}

        for doc in self._fallback_store.values():
            meta = doc.get("metadata", {})
            lang = meta.get("language", "unknown")
            languages[lang] = languages.get(lang, 0) + 1
            etype = meta.get("element_type", "unknown")
            types[etype] = types.get(etype, 0) + 1
            r = meta.get("repo", "unknown")
            repos[r] = repos.get(r, 0) + 1

        return {
            "total_elements": len(self._fallback_store),
            "languages": languages,
            "element_types": types,
            "repos": repos,
            "model": self.model_name,
            "embedding_dim": self.embedding_dim,
        }

    async def close(self):
        self._save_fallback()


_code_memory: Optional[CodeMemory] = None


async def get_code_memory(
    collection_name: str = "code_memory",
    model_name: str = "graphcodebert",
    persist_dir: str = "./data/chromadb",
) -> CodeMemory:
    global _code_memory
    if _code_memory is None:
        _code_memory = CodeMemory(collection_name, model_name, persist_dir)
        await _code_memory.initialize()
    return _code_memory


async def search_code(
    query: str,
    n_results: int = 10,
    user_id: str = "default",
    **kwargs,
) -> list[CodeEmbedding]:
    memory = await get_code_memory()
    return await memory.search(query, n_results, user_id=user_id, **kwargs)


async def find_similar_function(
    name: str,
    n_results: int = 5,
    user_id: str = "default",
    **kwargs,
) -> list[CodeEmbedding]:
    memory = await get_code_memory()
    return await memory.search_by_name(name, n_results, user_id=user_id, **kwargs)


async def find_similar_to_element(
    element_id: str,
    n_results: int = 5,
    user_id: str = "default",
) -> list[CodeEmbedding]:
    memory = await get_code_memory()
    return await memory.find_similar(element_id, n_results, user_id=user_id)


async def index_repository(
    repo_path: str,
    repo_name: str = "",
    commit: str = "",
    extensions: list[str] | None = None,
    user_id: str = "default",
) -> int:
    """Index all code in a repository using AST analyzer scoped to user_id."""
    from ..tools.ast_analyzer import ASTAnalyzer

    if extensions is None:
        extensions = [".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".go", ".rs", ".cpp", ".c", ".h"]

    memory = await get_code_memory()
    analyzer = ASTAnalyzer()
    indexed = 0

    for ext in extensions:
        for file_path in Path(repo_path).rglob(f"*{ext}"):
            if any(part.startswith(".") for part in file_path.parts):
                continue
            try:
                content = file_path.read_text(encoding="utf-8")
                rel_path = str(file_path.relative_to(repo_path))
                elements = analyzer.analyze_file(content, rel_path)
                for elem in elements:
                    await memory.add_code_element(
                        file_path=rel_path,
                        content=elem["code"],
                        language=elem["language"],
                        element_type=elem["type"],
                        name=elem["name"],
                        signature=elem.get("signature"),
                        docstring=elem.get("docstring"),
                        start_line=elem.get("start_line", 0),
                        end_line=elem.get("end_line", 0),
                        complexity=elem.get("complexity"),
                        dependencies=elem.get("dependencies"),
                        tags=elem.get("tags"),
                        repo=repo_name or Path(repo_path).name,
                        commit=commit,
                        user_id=user_id,
                    )
                    indexed += 1
            except Exception as e:
                logger.warning(f"Failed to index {file_path}: {e}")

    return indexed


__all__ = [
    "CodeMemory",
    "CodeEmbedding",
    "get_code_memory",
    "search_code",
    "find_similar_function",
    "find_similar_to_element",
    "index_repository",
]
