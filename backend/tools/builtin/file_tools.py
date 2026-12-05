"""
JARVIS OMEGA - File Tools
=========================
Built-in tools for file system operations:
- Read, write, append, delete
- List, search, glob patterns
- Copy, move, rename
- Archive (zip, tar)
- Metadata, permissions
- Safe path resolution (workspace isolation)

References:
- open-interpreter/open-interpreter: File operation patterns
- agentskills.io: File skill standards
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from tools.tool_registry import ToolRegistry, ToolMetadata, ToolParameter

logger = logging.getLogger("vega.tools.file")


# =============================================================================
# WORKSPACE MANAGEMENT
# =============================================================================

class WorkspaceManager:
    """Manages safe file access within authorized workspace boundaries with symlink/TOCTOU checks."""

    def __init__(self, workspace_root: Path | str | None = None, authorized_dirs: list[Path] | None = None):
        raw_root = Path(workspace_root) if workspace_root is not None else (Path.home() / ".vega" / "workspace")
        raw_root.mkdir(parents=True, exist_ok=True)
        self.workspace_root = Path(os.path.realpath(raw_root))
        self.authorized_dirs: list[Path] = [
            Path(os.path.realpath(d)) for d in (authorized_dirs or [])
        ]

    def _allowed_roots(self) -> list[Path]:
        roots = [self.workspace_root, *self.authorized_dirs]
        try:
            from security.security_governance import PermissionCategory, PermissionDecision, get_security_governance

            rule = get_security_governance().get_rule(PermissionCategory.FILESYSTEM)
            if rule.decision == PermissionDecision.ALLOW_SCOPED:
                for scope in rule.allowed_scopes:
                    if scope:
                        roots.append(Path(os.path.realpath(scope)))
        except Exception:
            pass
        return roots

    def _is_within_roots(self, candidate: Path, roots: list[Path]) -> bool:
        for root in roots:
            try:
                candidate.relative_to(root)
                return True
            except ValueError:
                continue
        return False

    def resolve_path(self, path: str, *, allow_authorized: bool = True) -> Path:
        """
        Canonicalize path safely via ``os.path.realpath`` and verify every symlink/ancestor
        resolves strictly inside authorized workspace directories (defeating traversal & symlink escapes).
        """
        if not path or not isinstance(path, str) or "\x00" in path:
            raise PermissionError("Invalid filesystem path")

        target = Path(path)
        roots = self._allowed_roots() if allow_authorized else [self.workspace_root]

        if target.is_absolute():
            lexical = Path(os.path.normpath(str(target)))
            real_target = Path(os.path.realpath(lexical))
        else:
            lexical = Path(os.path.normpath(str(self.workspace_root / target)))
            real_target = Path(os.path.realpath(lexical))

        if not self._is_within_roots(real_target, roots):
            try:
                from security.security_governance import get_security_governance
                get_security_governance().record_security_event(
                    event_type="filesystem_escape_blocked",
                    severity="high",
                    message=f"Blocked path traversal or symlink escape attempt: '{path}' -> '{real_target}'",
                    recommendation="Verify active plugin/tool parameters and restrict filesystem scopes.",
                )
            except Exception:
                pass
            raise PermissionError(f"Path outside authorized workspace: {path}")

        # Walk ancestors from lexical path to detect symlink rebinding inside workspace
        probe = lexical
        while True:
            if probe.exists() and probe.is_symlink():
                link_real = Path(os.path.realpath(probe))
                if not self._is_within_roots(link_real, roots):
                    raise PermissionError(f"Symlink escape blocked: {probe}")
            parent = probe.parent
            if parent == probe:
                break
            probe = parent

        return real_target

    def ensure_parent(self, path: Path) -> None:
        real_parent = Path(os.path.realpath(path.parent))
        if not self._is_within_roots(real_parent, self._allowed_roots()):
            raise PermissionError(f"Parent directory outside authorized workspace: {path.parent}")
        real_parent.mkdir(parents=True, exist_ok=True)


_workspace = WorkspaceManager()


def get_workspace() -> WorkspaceManager:
    return _workspace


def set_workspace_root(root: Path | str) -> None:
    global _workspace
    _workspace = WorkspaceManager(Path(root))


# =============================================================================
# TOOL IMPLEMENTATIONS
# =============================================================================

async def file_read(params: dict) -> dict:
    path = _workspace.resolve_path(params["path"])
    encoding = params.get("encoding", "utf-8")
    max_size = params.get("max_size", 10 * 1024 * 1024)

    if not path.exists():
        return {"success": False, "error": "File not found"}

    if path.stat().st_size > max_size:
        return {"success": False, "error": f"File too large (max {max_size} bytes)"}

    try:
        if encoding == "binary":
            content = path.read_bytes()
        else:
            content = path.read_text(encoding=encoding)

        return {
            "success": True,
            "content": content,
            "size": path.stat().st_size,
            "encoding": encoding,
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


async def file_write(params: dict) -> dict:
    path = _workspace.resolve_path(params["path"])
    content = params["content"]
    encoding = params.get("encoding", "utf-8")
    mode = params.get("mode", "w")

    _workspace.ensure_parent(path)

    try:
        if isinstance(content, str):
            if encoding == "binary":
                import base64
                data = base64.b64decode(content)
                if mode == "a" and path.exists():
                    with open(path, "ab") as f:
                        f.write(data)
                else:
                    path.write_bytes(data)
            else:
                if mode == "a" and path.exists():
                    with open(path, "a", encoding=encoding) as f:
                        f.write(content)
                else:
                    path.write_text(content, encoding=encoding)
        else:
            return {"success": False, "error": "Content must be string"}

        return {
            "success": True,
            "path": str(path),
            "size": path.stat().st_size,
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


async def file_append(params: dict) -> dict:
    params["mode"] = "a"
    return await file_write(params)


async def file_delete(params: dict) -> dict:
    path = _workspace.resolve_path(params["path"])
    recursive = params.get("recursive", False)

    if not path.exists():
        return {"success": False, "error": "Path not found"}

    try:
        if path.is_dir():
            if recursive:
                shutil.rmtree(path)
            else:
                path.rmdir()
        else:
            path.unlink()

        return {"success": True, "path": str(path)}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def file_list(params: dict) -> dict:
    path = _workspace.resolve_path(params.get("path", "."))
    pattern = params.get("pattern", "*")
    recursive = params.get("recursive", False)
    include_hidden = params.get("include_hidden", False)

    if not path.exists() or not path.is_dir():
        return {"success": False, "error": "Directory not found"}

    try:
        if recursive:
            files = path.rglob(pattern)
        else:
            files = path.glob(pattern)

        ws_root = _workspace.workspace_root.resolve()
        result = []
        for f in files:
            try:
                if os.path.commonpath([str(ws_root), os.path.realpath(f)]) != str(ws_root):
                    continue
            except Exception:
                continue
            if not include_hidden and f.name.startswith("."):
                continue

            stat = f.stat()
            result.append({
                "name": f.name,
                "path": str(f.relative_to(_workspace.workspace_root)),
                "size": stat.st_size,
                "modified": stat.st_mtime,
                "is_dir": f.is_dir(),
                "extension": f.suffix,
            })
            if len(result) >= 2000:
                break

        return {"success": True, "files": result, "count": len(result)}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def file_search(params: dict) -> dict:
    path = _workspace.resolve_path(params.get("path", "."))
    pattern = params.get("pattern", "*")
    content = params.get("content")
    file_types = params.get("file_types")
    max_results = params.get("max_results", 50)

    if not path.exists():
        return {"success": False, "error": "Path not found"}

    try:
        ws_root = _workspace.workspace_root.resolve()
        matches = []

        for f in path.rglob(pattern):
            try:
                if os.path.commonpath([str(ws_root), os.path.realpath(f)]) != str(ws_root):
                    continue
            except Exception:
                continue
            if not f.is_file():
                continue

            if file_types and f.suffix not in file_types:
                continue

            if content:
                try:
                    if content not in f.read_text(encoding="utf-8", errors="ignore"):
                        continue
                except Exception:
                    continue

            matches.append({
                "path": str(f.relative_to(_workspace.workspace_root)),
            })

            if len(matches) >= max_results:
                break

        return {"success": True, "matches": matches, "count": len(matches)}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def file_copy(params: dict) -> dict:
    src = _workspace.resolve_path(params["src"])
    dst = _workspace.resolve_path(params["dst"])
    overwrite = params.get("overwrite", False)

    if not src.exists():
        return {"success": False, "error": "Source not found"}

    if dst.exists() and not overwrite:
        return {"success": False, "error": "Destination exists (use overwrite=true)"}

    _workspace.ensure_parent(dst)

    try:
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=overwrite)
        else:
            shutil.copy2(src, dst)

        return {"success": True, "src": str(src), "dst": str(dst)}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def file_move(params: dict) -> dict:
    src = _workspace.resolve_path(params["src"])
    dst = _workspace.resolve_path(params["dst"])
    overwrite = params.get("overwrite", False)

    if not src.exists():
        return {"success": False, "error": "Source not found"}

    if dst.exists() and not overwrite:
        return {"success": False, "error": "Destination exists (use overwrite=true)"}

    _workspace.ensure_parent(dst)

    try:
        shutil.move(str(src), str(dst))
        return {"success": True, "src": str(src), "dst": str(dst)}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def file_info(params: dict) -> dict:
    path = _workspace.resolve_path(params["path"])

    if not path.exists():
        return {"success": False, "error": "Path not found"}

    try:
        stat = path.stat()
        return {
            "success": True,
            "path": str(path.relative_to(_workspace.workspace_root)),
            "name": path.name,
            "size": stat.st_size,
            "created": stat.st_ctime,
            "modified": stat.st_mtime,
            "is_dir": path.is_dir(),
            "is_file": path.is_file(),
            "extension": path.suffix,
            "permissions": oct(stat.st_mode)[-3:],
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


async def file_archive(params: dict) -> dict:
    paths = [_workspace.resolve_path(p) for p in params["paths"]]
    output = _workspace.resolve_path(params["output"])
    format = params.get("format", "zip")

    _workspace.ensure_parent(output)

    try:
        if format == "zip":
            import zipfile
            with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
                for p in paths:
                    if p.is_dir():
                        for f in p.rglob("*"):
                            if f.is_file():
                                zf.write(f, f.relative_to(_workspace.workspace_root))
                    else:
                        zf.write(p, p.relative_to(_workspace.workspace_root))
        elif format in ["tar.gz", "tgz"]:
            import tarfile
            with tarfile.open(output, "w:gz") as tf:
                for p in paths:
                    tf.add(p, arcname=str(p.relative_to(_workspace.workspace_root)))
        else:
            return {"success": False, "error": f"Unsupported format: {format}"}

        return {"success": True, "output": str(output), "size": output.stat().st_size}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def file_extract(params: dict) -> dict:
    archive = _workspace.resolve_path(params["archive"])
    output = _workspace.resolve_path(params["output"])
    format = params.get("format")

    if not archive.exists():
        return {"success": False, "error": "Archive not found"}

    _workspace.ensure_parent(output)

    try:
        output_root = output.resolve()
        if format == "zip" or (not format and archive.suffix == ".zip"):
            import zipfile
            max_members = 2000
            max_total_bytes = 256 * 1024 * 1024
            total_uncompressed = 0
            with zipfile.ZipFile(archive, "r") as zf:
                infos = zf.infolist()
                if len(infos) > max_members:
                    return {"success": False, "error": f"Archive exceeds max member limit ({max_members})"}
                for member in infos:
                    if (member.external_attr >> 16) & 0o170000 == 0o120000:
                        return {"success": False, "error": f"Symlink entry blocked in archive: {member.filename}"}
                    total_uncompressed += max(0, member.file_size)
                    if total_uncompressed > max_total_bytes:
                        return {"success": False, "error": "Archive uncompressed size limit exceeded"}
                    dest = (output_root / member.filename).resolve()
                    if not dest.is_relative_to(output_root):
                        return {"success": False, "error": f"Unsafe archive path: {member.filename}"}
                zf.extractall(output_root)
        elif format in ["tar.gz", "tgz"] or (not format and archive.suffix in [".tar.gz", ".tgz"]):
            import tarfile
            with tarfile.open(archive, "r:gz") as tf:
                for member in tf.getmembers():
                    dest = (output_root / member.name).resolve()
                    if not dest.is_relative_to(output_root) or member.issym() or member.islnk():
                        return {"success": False, "error": f"Unsafe archive member: {member.name}"}
                tf.extractall(output_root)
        else:
            return {"success": False, "error": f"Unsupported format: {format}"}

        return {"success": True, "output": str(output)}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def file_temp(params: dict) -> dict:
    prefix = params.get("prefix", "vega_")
    suffix = params.get("suffix", "")
    directory = params.get("directory", False)

    # Sanitize prefix/suffix to prevent directory separators inside temp name
    safe_prefix = os.path.basename(str(prefix or "vega_")).replace("..", "_")
    safe_suffix = os.path.basename(str(suffix or "")).replace("..", "_")
    tmp_root = _workspace.workspace_root / ".tmp"
    tmp_root.mkdir(parents=True, exist_ok=True)

    try:
        if directory:
            path = Path(tempfile.mkdtemp(prefix=safe_prefix, suffix=safe_suffix, dir=str(tmp_root)))
        else:
            fd, tmp_path = tempfile.mkstemp(prefix=safe_prefix, suffix=safe_suffix, dir=str(tmp_root))
            os.close(fd)
            path = Path(tmp_path)

        return {"success": True, "path": str(path)}
    except Exception as e:
        return {"success": False, "error": str(e)}


# =============================================================================
# REGISTRATION
# =============================================================================

def register_file_tools(registry: ToolRegistry) -> None:
    tools = [
        ("file_read", file_read, "Read file contents", [
            ToolParameter("path", "string", "File path relative to workspace", required=True),
            ToolParameter("encoding", "string", "Text encoding", default="utf-8"),
            ToolParameter("max_size", "integer", "Max bytes to read", default=10485760),
        ], False),
        ("file_write", file_write, "Write content to file", [
            ToolParameter("path", "string", "File path", required=True),
            ToolParameter("content", "string", "Content to write", required=True),
            ToolParameter("encoding", "string", "Text encoding", default="utf-8"),
            ToolParameter("mode", "string", "Write mode: w=overwrite, a=append", default="w"),
        ], True),
        ("file_append", file_append, "Append content to file", [
            ToolParameter("path", "string", "File path", required=True),
            ToolParameter("content", "string", "Content to append", required=True),
            ToolParameter("encoding", "string", "Text encoding", default="utf-8"),
        ], True),
        ("file_delete", file_delete, "Delete file or directory", [
            ToolParameter("path", "string", "Path to delete", required=True),
            ToolParameter("recursive", "boolean", "Delete directories recursively", default=False),
        ], True),
        ("file_list", file_list, "List files in directory", [
            ToolParameter("path", "string", "Directory path", default="."),
            ToolParameter("pattern", "string", "Glob pattern", default="*"),
            ToolParameter("recursive", "boolean", "Search recursively", default=False),
            ToolParameter("include_hidden", "boolean", "Include hidden files", default=False),
        ], False),
        ("file_search", file_search, "Search files by name or content", [
            ToolParameter("pattern", "string", "Filename pattern", default="*"),
            ToolParameter("content", "string", "Text to search in file contents"),
            ToolParameter("path", "string", "Search root", default="."),
            ToolParameter("file_types", "array", "File extensions to include"),
            ToolParameter("max_results", "integer", "Maximum results", default=50),
        ], False),
        ("file_copy", file_copy, "Copy file or directory", [
            ToolParameter("src", "string", "Source path", required=True),
            ToolParameter("dst", "string", "Destination path", required=True),
            ToolParameter("overwrite", "boolean", "Overwrite if exists", default=False),
        ], True),
        ("file_move", file_move, "Move/rename file or directory", [
            ToolParameter("src", "string", "Source path", required=True),
            ToolParameter("dst", "string", "Destination path", required=True),
            ToolParameter("overwrite", "boolean", "Overwrite if exists", default=False),
        ], True),
        ("file_info", file_info, "Get file metadata", [
            ToolParameter("path", "string", "File path", required=True),
        ], False),
        ("file_archive", file_archive, "Create archive (zip/tar.gz)", [
            ToolParameter("paths", "array", "Paths to archive", required=True),
            ToolParameter("output", "string", "Output archive path", required=True),
            ToolParameter("format", "string", "Archive format: zip or tar.gz", default="zip"),
        ], True),
        ("file_extract", file_extract, "Extract archive", [
            ToolParameter("archive", "string", "Archive path", required=True),
            ToolParameter("output", "string", "Output directory", required=True),
            ToolParameter("format", "string", "Archive format: zip or tar.gz"),
        ], True),
        ("file_temp", file_temp, "Create temporary file/directory", [
            ToolParameter("prefix", "string", "Temp name prefix", default="vega_"),
            ToolParameter("suffix", "string", "Temp name suffix", default=""),
            ToolParameter("directory", "boolean", "Create temp directory", default=False),
        ], False),
    ]

    for name, func, desc, params, req_approval in tools:
        metadata = ToolMetadata(
            name=name,
            description=desc,
            category="file",
            parameters=params,
            returns={"type": "object"},
            sandboxed=True,
            requires_approval=req_approval,
            tags=["file", "filesystem"],
        )
        registry.register(name, func, metadata)

    logger.info("Registered file tools")


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "register_file_tools",
    "WorkspaceManager",
    "get_workspace",
    "set_workspace_root",
]