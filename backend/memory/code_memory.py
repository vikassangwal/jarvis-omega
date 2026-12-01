"""
JARVIS OMEGA - Code Memory (CODE_MEMORY Tier)
Semantic code search using CodeBERT/GraphCodeBERT embeddings + ChromaDB
"""

import asyncio
import hashlib
import json
import os
import uuid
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

from .memory_manager import MemoryTier, MemoryEntry as MemoryItem


@dataclass
class CodeEmbedding:
    """Code embedding with metadata"""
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

    def to_chroma_metadata(self) -> dict:
        """Convert to ChromaDB metadata"""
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
        }

    @classmethod
    def from_chroma(cls, doc: dict, embedding: list[float]) -> "CodeEmbedding":
        """Create from ChromaDB document"""
        meta = doc.get("metadata", {})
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
            start_line=meta.get("start_line", 0),
            end_line=meta.get("end_line", 0),
            complexity=meta.get("complexity"),
            dependencies=json.loads(meta.get("dependencies", "[]")),
            tags=json.loads(meta.get("tags", "[]")),
            repo=meta.get("repo", ""),
            commit=meta.get("commit", ""),
            created_at=datetime.fromisoformat(meta.get("created_at", datetime.now().isoformat())),
        )


class CodeMemory:
    """
    Semantic code memory using vector embeddings.
    Supports CodeBERT, GraphCodeBERT, UniXcoder models for code understanding.
    """

    # Model configurations
    MODELS = {
        "codebert": "microsoft/codebert-base",
        "graphcodebert": "microsoft/graphcodebert-base",
        "unixcoder": "microsoft/unixcoder-base",
        "codebert-python": "microsoft/codebert-base-python",
        "minilm": "sentence-transformers/all-MiniLM-L6-v2",  # Fast, general
        "minilm-code": "sentence-transformers/all-MiniLM-L6-v2",  # Can fine-tune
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

        self._model: Optional[SentenceTransformer] = None
        self._client: Optional[chromadb.Client] = None
        self._collection = None

    async def initialize(self):
        """Initialize model and ChromaDB"""
        # Load embedding model
        model_path = self.MODELS.get(self.model_name, self.model_name)
        self._model = SentenceTransformer(model_path)

        # Initialize ChromaDB
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(
            path=str(self.persist_dir),
            settings=Settings(anonymized_telemetry=False),
        )

        # Get or create collection
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def _get_model(self) -> SentenceTransformer:
        if self._model is None:
            raise RuntimeError("CodeMemory not initialized. Call initialize() first.")
        return self._model

    def _get_collection(self):
        if self._collection is None:
            raise RuntimeError("CodeMemory not initialized. Call initialize() first.")
        return self._collection

    def _generate_id(self, file_path: str, name: str, element_type: str) -> str:
        """Generate deterministic ID for code element"""
        content = f"{file_path}:{name}:{element_type}"
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    async def embed_code(self, code: str) -> list[float]:
        """Generate embedding for code snippet"""
        model = self._get_model()
        # Run in thread pool since sentence-transformers is synchronous
        loop = asyncio.get_event_loop()
        embedding = await loop.run_in_executor(None, model.encode, code)
        return embedding.tolist()

    async def embed_batch(self, codes: list[str]) -> list[list[float]]:
        """Generate embeddings for multiple code snippets"""
        model = self._get_model()
        loop = asyncio.get_event_loop()
        embeddings = await loop.run_in_executor(None, model.encode, codes)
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
    ) -> str:
        """Add a code element to memory"""
        element_id = self._generate_id(file_path, name, element_type)

        # Create searchable content
        searchable_content = self._create_searchable_content(
            content, name, signature, docstring, element_type
        )

        # Generate embedding
        embedding = await self.embed_code(searchable_content)

        # Create metadata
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
        }

        # Add to ChromaDB
        collection = self._get_collection()
        await asyncio.get_event_loop().run_in_executor(
            None,
            collection.upsert,
            ids=[element_id],
            documents=[searchable_content],
            embeddings=[embedding],
            metadatas=[metadata],
        )

        return element_id

    def _create_searchable_content(
        self,
        code: str,
        name: str,
        signature: Optional[str],
        docstring: Optional[str],
        element_type: str,
    ) -> str:
        """Create searchable text from code element"""
        parts = [
            f"Type: {element_type}",
            f"Name: {name}",
        ]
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
    ) -> list[CodeEmbedding]:
        """Search for similar code elements"""
        # Generate query embedding
        query_embedding = await self.embed_code(query)

        # Build where filter
        where = {}
        if language:
            where["language"] = language
        if element_type:
            where["element_type"] = element_type
        if repo:
            where["repo"] = repo

        # Search
        collection = self._get_collection()
        results = await asyncio.get_event_loop().run_in_executor(
            None,
            collection.query,
            query_embeddings=[query_embedding],
            n_results=n_results,
            where=where if where else None,
            include=["documents", "embeddings", "metadatas"],
        )

        # Convert to CodeEmbedding objects
        embeddings = []
        if results["ids"] and results["ids"][0]:
            for i, doc_id in enumerate(results["ids"][0]):
                distance = results["distances"][0][i] if results["distances"] else 0
                score = 1.0 - distance  # Convert cosine distance to similarity

                if score >= min_score:
                    embedding = CodeEmbedding.from_chroma(
                        {
                            "id": doc_id,
                            "document": results["documents"][0][i],
                            "metadata": results["metadatas"][0][i],
                        },
                        results["embeddings"][0][i] if results["embeddings"] else [],
                    )
                    embeddings.append(embedding)

        return embeddings

    async def search_by_name(
        self,
        name: str,
        n_results: int = 10,
        **kwargs,
    ) -> list[CodeEmbedding]:
        """Search by function/class name"""
        return await self.search(f"name:{name}", n_results=n_results, **kwargs)

    async def search_by_signature(
        self,
        signature: str,
        n_results: int = 10,
        **kwargs,
    ) -> list[CodeEmbedding]:
        """Search by function signature"""
        return await self.search(f"signature:{signature}", n_results=n_results, **kwargs)

    async def find_similar(
        self,
        element_id: str,
        n_results: int = 10,
        **kwargs,
    ) -> list[CodeEmbedding]:
        """Find similar code elements to a given element"""
        collection = self._get_collection()

        # Get element embedding
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            collection.get,
            ids=[element_id],
            include=["embeddings"],
        )

        if not result["ids"]:
            return []

        embedding = result["embeddings"][0]

        # Search for similar
        results = await asyncio.get_event_loop().run_in_executor(
            None,
            collection.query,
            query_embeddings=[embedding],
            n_results=n_results + 1,  # +1 to exclude self
            include=["documents", "embeddings", "metadatas"],
        )

        # Convert and exclude self
        embeddings = []
        if results["ids"] and results["ids"][0]:
            for i, doc_id in enumerate(results["ids"][0]):
                if doc_id == element_id:
                    continue
                distance = results["distances"][0][i] if results["distances"] else 0
                score = 1.0 - distance

                embedding = CodeEmbedding.from_chroma(
                    {
                        "id": doc_id,
                        "document": results["documents"][0][i],
                        "metadata": results["metadatas"][0][i],
                    },
                    results["embeddings"][0][i] if results["embeddings"] else [],
                )
                embeddings.append(embedding)

                if len(embeddings) >= n_results:
                    break

        return embeddings

    async def get_element(self, element_id: str) -> Optional[CodeEmbedding]:
        """Get a specific code element by ID"""
        collection = self._get_collection()
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            collection.get,
            ids=[element_id],
            include=["documents", "embeddings", "metadatas"],
        )

        if result["ids"]:
            return CodeEmbedding.from_chroma(
                {
                    "id": result["ids"][0],
                    "document": result["documents"][0],
                    "metadata": result["metadatas"][0],
                },
                result["embeddings"][0] if result["embeddings"] else [],
            )
        return None

    async def update_element(
        self,
        element_id: str,
        **updates,
    ) -> bool:
        """Update a code element"""
        # Get existing
        existing = await self.get_element(element_id)
        if not existing:
            return False

        # Apply updates
        for key, value in updates.items():
            if hasattr(existing, key):
                setattr(existing, key, value)

        # Re-embed if content changed
        if "content" in updates or "name" in updates or "signature" in updates:
            searchable = self._create_searchable_content(
                existing.content,
                existing.name,
                existing.signature,
                existing.docstring,
                existing.element_type,
            )
            embedding = await self.embed_code(searchable)
        else:
            embedding = existing.embedding

        # Update in ChromaDB
        collection = self._get_collection()
        await asyncio.get_event_loop().run_in_executor(
            None,
            collection.update,
            ids=[element_id],
            documents=[searchable] if "content" in updates else None,
            embeddings=[embedding],
            metadatas=[existing.to_chroma_metadata()],
        )

        return True

    async def delete_element(self, element_id: str) -> bool:
        """Delete a code element"""
        collection = self._get_collection()
        await asyncio.get_event_loop().run_in_executor(
            None,
            collection.delete,
            ids=[element_id],
        )
        return True

    async def delete_by_file(self, file_path: str) -> int:
        """Delete all elements from a file"""
        collection = self._get_collection()
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            collection.get,
            where={"file_path": file_path},
            include=["ids"],
        )

        if result["ids"]:
            await asyncio.get_event_loop().run_in_executor(
                None,
                collection.delete,
                ids=result["ids"],
            )
            return len(result["ids"])
        return 0

    async def delete_by_repo(self, repo: str) -> int:
        """Delete all elements from a repo"""
        collection = self._get_collection()
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            collection.get,
            where={"repo": repo},
            include=["ids"],
        )

        if result["ids"]:
            await asyncio.get_event_loop().run_in_executor(
                None,
                collection.delete,
                ids=result["ids"],
            )
            return len(result["ids"])
        return 0

    async def list_elements(
        self,
        language: Optional[str] = None,
        element_type: Optional[str] = None,
        repo: Optional[str] = None,
        limit: int = 100,
    ) -> list[CodeEmbedding]:
        """List code elements with filters"""
        where = {}
        if language:
            where["language"] = language
        if element_type:
            where["element_type"] = element_type
        if repo:
            where["repo"] = repo

        collection = self._get_collection()
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            collection.get,
            where=where if where else None,
            limit=limit,
            include=["documents", "embeddings", "metadatas"],
        )

        embeddings = []
        if result["ids"]:
            for i, doc_id in enumerate(result["ids"]):
                embedding = CodeEmbedding.from_chroma(
                    {
                        "id": doc_id,
                        "document": result["documents"][i],
                        "metadata": result["metadatas"][i],
                    },
                    result["embeddings"][i] if result["embeddings"] else [],
                )
                embeddings.append(embedding)

        return embeddings

    async def get_stats(self) -> dict:
        """Get collection statistics"""
        collection = self._get_collection()
        count = await asyncio.get_event_loop().run_in_executor(None, collection.count)

        # Sample to get language/type distribution
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            collection.get,
            limit=min(1000, count),
            include=["metadatas"],
        )

        languages = {}
        types = {}
        repos = {}

        if result["metadatas"]:
            for meta in result["metadatas"]:
                lang = meta.get("language", "unknown")
                languages[lang] = languages.get(lang, 0) + 1

                elem_type = meta.get("element_type", "unknown")
                types[elem_type] = types.get(elem_type, 0) + 1

                repo = meta.get("repo", "unknown")
                repos[repo] = repos.get(repo, 0) + 1

        return {
            "total_elements": count,
            "languages": languages,
            "element_types": types,
            "repos": repos,
            "model": self.model_name,
            "embedding_dim": self.embedding_dim,
        }

    async def close(self):
        """Close connections"""
        if self._client:
            # ChromaDB persistent client doesn't need explicit close
            pass


# Global code memory instance
_code_memory: Optional[CodeMemory] = None


async def get_code_memory(
    collection_name: str = "code_memory",
    model_name: str = "graphcodebert",
    persist_dir: str = "./data/chromadb",
) -> CodeMemory:
    """Get or create global code memory"""
    global _code_memory
    if _code_memory is None:
        _code_memory = CodeMemory(collection_name, model_name, persist_dir)
        await _code_memory.initialize()
    return _code_memory


# Convenience search functions

async def search_code(
    query: str,
    n_results: int = 10,
    **kwargs,
) -> list[CodeEmbedding]:
    """Search code memory"""
    memory = await get_code_memory()
    return await memory.search(query, n_results, **kwargs)


async def find_similar_function(
    name: str,
    n_results: int = 5,
    **kwargs,
) -> list[CodeEmbedding]:
    """Find functions similar to given name"""
    memory = await get_code_memory()
    return await memory.search_by_name(name, n_results, **kwargs)


async def find_similar_to_element(
    element_id: str,
    n_results: int = 5,
) -> list[CodeEmbedding]:
    """Find code similar to element"""
    memory = await get_code_memory()
    return await memory.find_similar(element_id, n_results)


async def index_repository(
    repo_path: str,
    repo_name: str = "",
    commit: str = "",
    extensions: list[str] = None,
) -> int:
    """
    Index all code in a repository.
    Uses AST analyzer to extract functions, classes, etc.
    """
    from ..tools.ast_analyzer import ASTAnalyzer

    if extensions is None:
        extensions = [".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".go", ".rs", ".cpp", ".c", ".h"]

    memory = await get_code_memory()
    analyzer = ASTAnalyzer()
    indexed = 0

    for ext in extensions:
        for file_path in Path(repo_path).rglob(f"*{ext}"):
            if any(part.startswith(".") for part in file_path.parts):
                continue  # Skip hidden dirs

            try:
                content = file_path.read_text(encoding="utf-8")
                rel_path = str(file_path.relative_to(repo_path))

                # Analyze with AST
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
                    )
                    indexed += 1

            except Exception as e:
                print(f"Failed to index {file_path}: {e}")

    return indexed