"""
JARVIS OMEGA - Built-in Self-Evolution, RAG & Repo Diagnostics Tools
===================================================================
Registered into ToolRegistry under centralized SecurityGovernanceEngine control.
"""

from __future__ import annotations

from typing import Any

from tools.tool_registry import ToolMetadata, ToolParameter, ToolRegistry


async def _tool_mutate_ui(params: dict[str, Any]) -> dict[str, Any]:
    from core.self_evolution import get_evolution_engine
    instruction = str(params.get("instruction") or "").strip()
    if not instruction:
        return {"ok": False, "error": "instruction is required"}
    return await get_evolution_engine().mutate_ui_from_instruction(instruction)


async def _tool_reset_ui(_params: dict[str, Any] | None = None, **_kwargs: Any) -> dict[str, Any]:
    from core.self_evolution import get_evolution_engine
    return get_evolution_engine().reset_ui()


async def _tool_absorb_script(params: dict[str, Any]) -> dict[str, Any]:
    from core.self_evolution import get_evolution_engine
    script_path = str(params.get("script_path") or "").strip()
    custom_name = str(params.get("custom_name") or "").strip()
    if not script_path:
        return {"ok": False, "error": "script_path is required"}
    return get_evolution_engine().absorb_script(script_path, custom_name=custom_name)


async def _tool_create_new_skill(params: dict[str, Any]) -> dict[str, Any]:
    from core.self_evolution import get_evolution_engine
    feature_request = str(params.get("feature_request") or "").strip()
    if not feature_request:
        return {"ok": False, "error": "feature_request is required"}
    return await get_evolution_engine().create_and_absorb_skill_from_prompt(feature_request)


async def _tool_index_document(params: dict[str, Any]) -> dict[str, Any]:
    from memory.document_rag import get_document_rag
    file_path = str(params.get("file_path") or "").strip()
    if not file_path:
        return {"ok": False, "error": "file_path is required"}
    return await get_document_rag().index_file(file_path)


async def _tool_ask_documents(params: dict[str, Any]) -> dict[str, Any]:
    from memory.document_rag import get_document_rag
    question = str(params.get("question") or "").strip()
    top_k = int(params.get("top_k", 5))
    if not question:
        return {"ok": False, "error": "question is required"}
    return await get_document_rag().ask_documents(question, top_k=top_k)


async def _tool_repo_doctor(_params: dict[str, Any] | None = None, **_kwargs: Any) -> dict[str, Any]:
    from core.repo_doctor import RepoAutoDoctor
    return RepoAutoDoctor().run_full_diagnostic()


def register_evolution_tools(registry: ToolRegistry) -> None:
    """Register v5 self-evolution, UI mutation, RAG, and repo doctor tools."""
    specs = [
        (
            "mutate_ui",
            _tool_mutate_ui,
            "Change JARVIS HUD color theme and 3D hologram geometry from natural language",
            [ToolParameter("instruction", "string", "UI/hologram instruction", required=True)],
            False,
        ),
        (
            "reset_ui",
            _tool_reset_ui,
            "Reset HUD color theme and 3D hologram geometry to defaults",
            [],
            False,
        ),
        (
            "absorb_script",
            _tool_absorb_script,
            "AST-validate and absorb a workspace Python script into sandboxed dynamic skills",
            [
                ToolParameter("script_path", "string", "Workspace-relative .py file path", required=True),
                ToolParameter("custom_name", "string", "Optional skill slug"),
            ],
            True,
        ),
        (
            "create_new_skill",
            _tool_create_new_skill,
            "Generate, AST-validate, and register a new sandboxed Python skill from a prompt",
            [ToolParameter("feature_request", "string", "Requested skill capability", required=True)],
            True,
        ),
        (
            "index_document",
            _tool_index_document,
            "Index a workspace PDF, Excel, Word, or text file into local SQLite RAG",
            [ToolParameter("file_path", "string", "Workspace-relative document path", required=True)],
            False,
        ),
        (
            "ask_documents",
            _tool_ask_documents,
            "Search indexed workspace documents using multi-term ranking",
            [
                ToolParameter("question", "string", "Question or search query", required=True),
                ToolParameter("top_k", "integer", "Max chunks to return", default=5),
            ],
            False,
        ),
        (
            "repo_doctor",
            _tool_repo_doctor,
            "Run Python syntax audit and runtime dependency diagnostic across repository",
            [],
            False,
        ),
    ]

    for name, fn, desc, params, req_approval in specs:
        if registry.has_tool(name):
            continue
        registry.register(
            name,
            fn,
            ToolMetadata(
                name=name,
                description=desc,
                category="evolution",
                parameters=params,
                requires_approval=req_approval,
                sandboxed=True,
            ),
        )
