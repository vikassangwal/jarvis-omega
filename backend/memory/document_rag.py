"""
JARVIS OMEGA - Workspace-Contained Local Document RAG Engine
============================================================
Indexes PDF, Excel (.xlsx), Word (.docx), and text/code files strictly inside
WorkspaceManager.workspace_root into SQLite, and answers queries using ranked
multi-term passage retrieval + unified InferenceManager.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("jarvis.memory.document_rag")

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None  # type: ignore[assignment]

try:
    import openpyxl
except ImportError:
    openpyxl = None  # type: ignore[assignment]

try:
    import docx as python_docx
except ImportError:
    python_docx = None  # type: ignore[assignment]

_STOP_WORDS: frozenset[str] = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
    "how", "in", "is", "it", "of", "on", "or", "that", "the", "this", "to", "was",
    "what", "when", "where", "which", "who", "why", "with", "kya", "hai", "ka", "ki",
})

_MAX_DOC_BYTES = 25 * 1024 * 1024
_TEXT_EXTS = frozenset({".txt", ".md", ".csv", ".py", ".json", ".yaml", ".yml", ".log"})


class LocalKnowledgeRAG:
    """Secure local SQLite document indexer & multi-term retriever."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        default_dir = Path(os.getenv("JARVIS_DATA_DIR", "./data")).resolve()
        default_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(db_path) if db_path else (default_dir / "rag_index.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS doc_chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_path TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL DEFAULT 0,
                    content TEXT NOT NULL,
                    indexed_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def index_file_sync(self, file_path: str) -> dict[str, Any]:
        """Extract text from an authorized workspace document and store chunks in SQLite."""
        from tools.builtin.file_tools import get_workspace

        resolved = get_workspace().resolve_path(file_path)
        if not resolved.exists() or not resolved.is_file():
            return {"ok": False, "error": f"Document not found in workspace: {file_path}"}
        if resolved.stat().st_size > _MAX_DOC_BYTES:
            return {"ok": False, "error": "Document exceeds 25MB security size cap"}

        ext = resolved.suffix.lower()
        text = ""
        if ext in _TEXT_EXTS:
            text = resolved.read_text(encoding="utf-8", errors="ignore")
        elif ext == ".pdf":
            if not PdfReader:
                return {"ok": False, "error": "pypdf is not installed for PDF indexing"}
            text = "\n".join((page.extract_text() or "") for page in PdfReader(str(resolved)).pages)
        elif ext == ".xlsx":
            if not openpyxl:
                return {"ok": False, "error": "openpyxl is not installed for Excel indexing"}
            wb = openpyxl.load_workbook(str(resolved), data_only=True)
            rows: list[str] = []
            for sheet_name in wb.sheetnames:
                for row in wb[sheet_name].iter_rows(values_only=True):
                    if any(cell is not None for cell in row):
                        rows.append(" | ".join(str(c if c is not None else "") for c in row))
            text = "\n".join(rows)
        elif ext == ".docx":
            if not python_docx:
                return {"ok": False, "error": "python-docx is not installed for Word indexing"}
            document = python_docx.Document(str(resolved))
            text = "\n".join(p.text for p in document.paragraphs if p.text)
        else:
            return {"ok": False, "error": f"Unsupported document format: {ext}"}

        cleaned = text.strip()
        if not cleaned:
            return {"ok": False, "error": "No extractable text in document"}

        chunk_size = 1000
        overlap = 150
        step = chunk_size - overlap
        chunks = [cleaned[i : i + chunk_size] for i in range(0, len(cleaned), step)]
        rel_label = str(resolved)
        now_iso = datetime.now(timezone.utc).isoformat()

        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM doc_chunks WHERE file_path = ?", (rel_label,))
            conn.executemany(
                "INSERT INTO doc_chunks (file_path, chunk_index, content, indexed_at) VALUES (?, ?, ?, ?)",
                [(rel_label, idx, chunk, now_iso) for idx, chunk in enumerate(chunks)],
            )
            conn.commit()

        return {"ok": True, "file": rel_label, "chunks": len(chunks)}

    async def index_file(self, file_path: str) -> dict[str, Any]:
        return await asyncio.to_thread(self.index_file_sync, file_path)

    def search_chunks_sync(self, question: str, top_k: int = 5) -> list[dict[str, Any]]:
        """Multi-term keyword ranking over indexed chunks."""
        raw_tokens = re.findall(r"[a-z0-9_]{2,}", (question or "").lower())
        terms = list(dict.fromkeys(t for t in raw_tokens if t not in _STOP_WORDS))
        if not terms and raw_tokens:
            terms = raw_tokens[:3]
        if not terms:
            return []

        clauses = " OR ".join("LOWER(content) LIKE ?" for _ in terms)
        params = [f"%{t}%" for t in terms]
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                f"SELECT file_path, chunk_index, content, indexed_at FROM doc_chunks WHERE {clauses} LIMIT 150",
                params,
            ).fetchall()

        scored: list[tuple[float, dict[str, Any]]] = []
        for row in rows:
            low_content = row["content"].lower()
            unique_hits = sum(1 for t in terms if t in low_content)
            freq_hits = sum(low_content.count(t) for t in terms)
            score = unique_hits * 3.0 + min(freq_hits, 20) * 0.5
            scored.append((
                score,
                {
                    "file_path": row["file_path"],
                    "chunk_index": row["chunk_index"],
                    "content": row["content"],
                    "score": round(score, 2),
                },
            ))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [item for _, item in scored[: max(1, min(int(top_k), 12))]]

    async def ask_documents(self, question: str, top_k: int = 5) -> dict[str, Any]:
        """Retrieve relevant workspace document passages and synthesize an answer if an LLM is available."""
        hits = await asyncio.to_thread(self.search_chunks_sync, question, top_k)
        if not hits:
            return {
                "ok": True,
                "answer": "No matching indexed passages found in workspace documents.",
                "matches": [],
            }

        context_text = "\n\n---\n\n".join(
            f"[{Path(h['file_path']).name}#{h['chunk_index']}] {h['content']}"
            for h in hits
        )
        answer = context_text
        try:
            from core.inference_providers import get_inference_manager

            mgr = get_inference_manager()
            reply = await mgr.complete([
                {
                    "role": "system",
                    "content": "Answer strictly using the provided workspace document excerpts. Cite filenames when possible.",
                },
                {
                    "role": "user",
                    "content": f"Document Excerpts:\n{context_text}\n\nQuestion: {question}",
                },
            ])
            if isinstance(reply, str) and reply.strip():
                answer = reply.strip()
        except Exception as exc:
            logger.debug(f"Returning raw RAG excerpts (LLM synthesis unavailable): {exc}")

        return {
            "ok": True,
            "answer": answer,
            "matches": [{"file_path": h["file_path"], "chunk_index": h["chunk_index"], "score": h["score"]} for h in hits],
        }


_rag_engine: LocalKnowledgeRAG | None = None


def get_document_rag() -> LocalKnowledgeRAG:
    global _rag_engine
    if _rag_engine is None:
        _rag_engine = LocalKnowledgeRAG()
    return _rag_engine
