"""
JARVIS OMEGA - Plugin Sandbox
Secure fail-closed plugin execution with restricted imports, isolated globals,
and timeout/memory limits.
"""

from __future__ import annotations

import builtins as py_builtins
import concurrent.futures
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import tracemalloc
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Optional, Set

from .manifest import PluginManifest, PluginPermission


# Built-in modules that are always allowed (strictly pure/safe stdlib; NO os, os.path, asyncio, sys, subprocess)
ALLOWED_BUILTINS: Set[str] = {
    "typing",
    "dataclasses",
    "enum",
    "collections",
    "itertools",
    "functools",
    "contextlib",
    "abc",
    "copy",
    "json",
    "re",
    "datetime",
    "time",
    "math",
    "random",
    "statistics",
    "hashlib",
    "uuid",
    "base64",
    "urllib.parse",
    "textwrap",
    "string",
    "numbers",
    "decimal",
    "fractions",
}

# Allowed third-party packages (pure data/formatting/validation only; network clients require NETWORK_ACCESS)
ALLOWED_PACKAGES: Set[str] = {
    "pydantic",
    "pydantic_core",
    "typing_extensions",
    "annotated_types",
    "PyYAML",
    "yaml",
    "toml",
    "tomli",
    "rich",
    "tenacity",
    "packaging",
    "semver",
}

# Network packages strictly gated behind PluginPermission.NETWORK_ACCESS
NETWORK_MODULES: Set[str] = {
    "socket",
    "ssl",
    "urllib",
    "http",
    "httpx",
    "aiohttp",
    "requests",
    "websockets",
}

# Dangerous modules that are blocked unless explicitly granted by permission
BLOCKED_MODULES: Set[str] = {
    "subprocess", "multiprocessing", "threading", "_thread", "concurrent",
    "asyncio", "ctypes", "cffi", "ffi", "dl", "dlopen",
    "importlib", "pkgutil", "runpy", "code", "codeop", "pdb", "pty", "tty",
    "sys", "os", "builtins", "__builtin__", "gc", "weakref",
    "pickle", "marshal", "shelve", "dbm", "sqlite3",
    "socket", "ssl", "urllib", "urllib2", "http", "httpx", "aiohttp", "requests", "websockets",
    "ftplib", "telnetlib", "smtplib", "poplib", "imaplib",
    "xmlrpc", "xmlrpclib", "jsonrpclib",
    "pathlib", "tempfile", "shutil", "glob", "fnmatch", "io",
    "pwd", "grp", "crypt", "spwd", "termios",
    "resource", "signal", "fcntl", "select", "selectors", "asyncore", "asynchat",
}


class PluginSandbox:
    """
    Fail-closed sandbox for plugin execution.
    Restricts imports, builtins, globals, and execution resources based on manifest permissions.
    """

    def __init__(self, manifest: PluginManifest | str, plugin_path: Optional[Path] = None):
        if isinstance(manifest, str):
            manifest = PluginManifest(
                name=manifest,
                version="0.0.0",
                description="Inline sandboxed plugin",
                author="sandbox",
                permissions=[],
            )
        self.manifest = manifest
        self.plugin_path = Path(plugin_path) if plugin_path is not None else Path(".")
        self._allowed_imports: Set[str] = set()
        self._blocked_imports: Set[str] = set()
        self._setup_permissions()

    def _setup_permissions(self) -> None:
        """Setup fail-closed import allowlist based on manifest permissions."""
        self._allowed_imports = set(ALLOWED_BUILTINS) | set(ALLOWED_PACKAGES)
        self._blocked_imports = set(BLOCKED_MODULES)

        perms = set(self.manifest.permissions)

        if PluginPermission.FILE_READ in perms:
            self._allowed_imports.update({"pathlib", "os.path"})
        if PluginPermission.FILE_WRITE in perms:
            self._allowed_imports.update({"pathlib", "os.path", "shutil"})
        if PluginPermission.PROCESS_EXECUTE in perms:
            self._allowed_imports.add("subprocess")
        if PluginPermission.NETWORK_ACCESS in perms:
            self._allowed_imports.update(NETWORK_MODULES)
        if PluginPermission.GITHUB_ACCESS in perms:
            self._allowed_imports.add("github")
        if PluginPermission.BROWSER_ACCESS in perms:
            self._allowed_imports.add("playwright")
        if PluginPermission.SANDBOX_ACCESS in perms:
            self._allowed_imports.add("docker")
        if PluginPermission.LLM_ACCESS in perms:
            self._allowed_imports.update({"openai", "anthropic", "ollama"})

        # Only unblock modules that were explicitly granted
        self._blocked_imports -= self._allowed_imports

    @contextmanager
    def sandboxed_import(self):
        """Context manager for thread-scoped sandboxed imports using sys.meta_path hook."""
        original_modules = set(sys.modules.keys())
        hook = SandboxImportHook(self, owner_tid=threading.get_ident())

        try:
            sys.meta_path.insert(0, hook)
            yield
        finally:
            try:
                sys.meta_path.remove(hook)
            except ValueError:
                pass
            plugin_prefix = f"{self.manifest.name}."
            for mod_name in list(sys.modules.keys()):
                if (
                    mod_name not in original_modules
                    and (mod_name == self.manifest.name or mod_name.startswith(plugin_prefix))
                ):
                    del sys.modules[mod_name]

    def create_restricted_globals(
        self,
        module_name: Optional[str] = None,
        package_name: Optional[str] = None,
    ) -> dict[str, Any]:
        """Create an isolated restricted globals dict for a single module/execution."""
        target_name = module_name or self.manifest.name
        target_package = package_name or self.manifest.name

        safe_builtin_names = {
            "abs", "all", "any", "ascii", "bin", "bool", "bytearray", "bytes",
            "callable", "chr", "classmethod", "complex", "delattr",
            "dict", "dir", "divmod", "enumerate", "filter", "float", "format",
            "frozenset", "getattr", "hasattr", "hash", "hex",
            "id", "int", "isinstance", "issubclass", "iter", "len",
            "list", "map", "max", "min", "next", "object",
            "oct", "ord", "pow", "print", "property", "range", "repr",
            "reversed", "round", "set", "setattr", "slice", "sorted", "staticmethod",
            "str", "sum", "super", "tuple", "type", "zip",
            "__build_class__", "__name__", "__doc__", "__package__",
            "Exception", "TypeError", "ValueError", "AttributeError",
            "KeyError", "IndexError", "RuntimeError", "ImportError",
            "TimeoutError", "MemoryError", "StopIteration",
        }

        restricted_builtins: dict[str, Any] = {
            name: getattr(py_builtins, name)
            for name in safe_builtin_names
            if hasattr(py_builtins, name)
        }

        sandbox_ref = self

        def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
            if level and level > 0:
                pkg = (globals or {}).get("__package__", "")
                if pkg != target_package and not str(pkg).startswith(f"{target_package}."):
                    raise ImportError(f"Relative import blocked by sandbox: {name}")
            if not sandbox_ref.validate_import(name):
                raise ImportError(f"Import blocked by sandbox: {name}")
            if fromlist:
                for sub in fromlist:
                    if sub != "*" and isinstance(sub, str):
                        candidate = f"{name}.{sub}"
                        if (
                            sub in sandbox_ref._blocked_imports
                            or candidate in sandbox_ref._blocked_imports
                            or (name not in sandbox_ref._allowed_imports and not sandbox_ref.validate_import(candidate))
                        ):
                            raise ImportError(f"Import blocked by sandbox: {candidate}")
            return py_builtins.__import__(name, globals, locals, fromlist, level)

        restricted_builtins["__import__"] = guarded_import

        return {
            "__builtins__": restricted_builtins,
            "__name__": target_name,
            "__package__": target_package,
        }

    def validate_import(self, module_name: str) -> bool:
        """Fail-closed import validation: only explicitly allowlisted modules or plugin submodules pass."""
        if not module_name or not isinstance(module_name, str):
            return False

        mod = module_name.strip()
        if not mod or mod.startswith("."):
            return False

        # Allow plugin's own namespace with strict dot boundary
        if mod == self.manifest.name or mod.startswith(f"{self.manifest.name}."):
            return True

        # Must match explicit allowlist (exact or submodule of allowlisted package)
        is_allowed = mod in self._allowed_imports or any(
            mod.startswith(f"{allowed}.") for allowed in self._allowed_imports
        )
        if not is_allowed:
            return False

        # Blocklist check (explicitly blocked unless a deeper allowlist entry like urllib.parse matches)
        if mod in self._blocked_imports:
            return False

        for blocked in self._blocked_imports:
            if mod.startswith(f"{blocked}."):
                if mod not in self._allowed_imports and not any(
                    mod.startswith(f"{allowed}.") and len(allowed) > len(blocked)
                    for allowed in self._allowed_imports
                ):
                    return False

        return True

    def execute_with_limits(
        self,
        func: Callable[..., Any],
        *args: Any,
        timeout_seconds: float = 5.0,
        max_memory_mb: Optional[int] = None,
        **kwargs: Any,
    ) -> Any:
        """Execute an untrusted plugin callable inside the import sandbox with timeout and optional memory limits."""
        def _runner():
            with self.sandboxed_import():
                if max_memory_mb is not None and max_memory_mb > 0:
                    was_tracing = tracemalloc.is_tracing()
                    if not was_tracing:
                        tracemalloc.start()
                    try:
                        res = func(*args, **kwargs)
                        _, peak = tracemalloc.get_traced_memory()
                    finally:
                        if not was_tracing:
                            tracemalloc.stop()
                    if peak > max_memory_mb * 1024 * 1024:
                        raise MemoryError(
                            f"Plugin '{self.manifest.name}' exceeded memory limit ({max_memory_mb} MB)"
                        )
                    return res
                return func(*args, **kwargs)

        executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = executor.submit(_runner)
        try:
            return future.result(timeout=timeout_seconds)
        except concurrent.futures.TimeoutError as exc:
            raise TimeoutError(
                f"Plugin '{self.manifest.name}' execution timed out after {timeout_seconds}s"
            ) from exc
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def execute(
        self,
        code: str,
        context: Optional[dict[str, Any]] = None,
        timeout_seconds: float = 15.0,
        max_memory_mb: Optional[int] = None,
        isolated_process: bool = True,
    ) -> dict[str, Any]:
        """
        Execute untrusted Python source code in an isolated subprocess (default) with
        scrubbed environment, OS CPU/RAM limits, network block, and restricted imports.
        """
        if isolated_process:
            return self.execute_in_subprocess(
                code=code,
                context=context,
                timeout_seconds=timeout_seconds,
                max_memory_mb=max_memory_mb or 128,
            )

        sandbox_globals = self.create_restricted_globals()
        if context:
            for key, value in context.items():
                if key != "__builtins__":
                    sandbox_globals[key] = value

        compiled = py_builtins.compile(code, f"<plugin:{self.manifest.name}>", "exec")

        def _exec_code():
            py_builtins.exec(compiled, sandbox_globals)
            return sandbox_globals

        return self.execute_with_limits(
            _exec_code,
            timeout_seconds=timeout_seconds,
            max_memory_mb=max_memory_mb,
        )

    def execute_in_subprocess(
        self,
        code: str,
        context: Optional[dict[str, Any]] = None,
        timeout_seconds: float = 15.0,
        max_memory_mb: int = 128,
    ) -> dict[str, Any]:
        """Run untrusted plugin code in a separate scrubbed OS subprocess with resource limits."""
        safe_context = {}
        if context:
            for k, v in context.items():
                if k == "__builtins__":
                    continue
                try:
                    json.dumps(v)
                    safe_context[k] = v
                except TypeError:
                    safe_context[k] = repr(v)

        perms = [p.value for p in self.manifest.permissions]
        allow_network = PluginPermission.NETWORK_ACCESS.value in perms
        allow_fs_read = PluginPermission.FILE_READ.value in perms
        allow_fs_write = PluginPermission.FILE_WRITE.value in perms

        backend_root = str(Path(__file__).resolve().parent.parent)
        plugin_root = str(self.plugin_path.resolve())

        worker_source = """
import json, os, sys
req = json.loads(sys.stdin.read())
sys.path.insert(0, req["backend_root"])
try:
    import resource
    cpu_lim = max(1, int(req["timeout_seconds"]) + 1)
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_lim, cpu_lim))
    mem_bytes = max(16, int(req["max_memory_mb"])) * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
except Exception:
    pass

from plugins.manifest import PluginManifest, PluginPermission
from plugins.sandbox import PluginSandbox

manifest = PluginManifest(
    name=req["plugin_name"],
    version="1.0.0",
    description="Isolated subprocess plugin",
    author="sandbox",
    permissions=[PluginPermission(p) for p in req["permissions"]],
)
sandbox = PluginSandbox(manifest, plugin_path=req["plugin_root"])

if not req["allow_network"]:
    import socket
    def _blocked_net(*_a, **_kw):
        raise PermissionError("Network access blocked inside plugin sandbox")
    socket.socket = _blocked_net
    socket.create_connection = _blocked_net

import tracemalloc
tracemalloc.start()
ns = sandbox.create_restricted_globals()
for k, v in (req.get("context") or {}).items():
    if k != "__builtins__":
        ns[k] = v

try:
    with sandbox.sandboxed_import():
        compiled = compile(req["code"], f"<plugin:{req['plugin_name']}>", "exec")
        exec(compiled, ns)
    _, peak = tracemalloc.get_traced_memory()
    if peak > int(req["max_memory_mb"]) * 1024 * 1024:
        raise MemoryError(f"Plugin exceeded memory limit ({req['max_memory_mb']} MB)")
    serializable = {}
    for k, v in ns.items():
        if k.startswith("__"):
            continue
        try:
            json.dumps(v)
            serializable[k] = v
        except TypeError:
            serializable[k] = repr(v)
    print(json.dumps({"ok": True, "result": serializable}))
except Exception as exc:
    print(json.dumps({"ok": False, "error_type": type(exc).__name__, "error": str(exc)}))
    sys.exit(1)
"""
        scrubbed_env = {
            k: os.environ[k]
            for k in ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "LANG", "LC_ALL")
            if k in os.environ
        }
        scrubbed_env["PYTHONNOUSERSITE"] = "1"
        scrubbed_env["PYTHONDONTWRITEBYTECODE"] = "1"
        scrubbed_env["JARVIS_SANDBOX_FS_READ"] = "1" if allow_fs_read else "0"
        scrubbed_env["JARVIS_SANDBOX_FS_WRITE"] = "1" if allow_fs_write else "0"

        payload = json.dumps({
            "code": code,
            "context": safe_context,
            "plugin_name": self.manifest.name,
            "permissions": perms,
            "allow_network": allow_network,
            "timeout_seconds": timeout_seconds,
            "max_memory_mb": max_memory_mb,
            "backend_root": backend_root,
            "plugin_root": plugin_root,
        })

        with tempfile.TemporaryDirectory(prefix="jarvis_plugin_sandbox_") as isolated_cwd:
            proc = subprocess.Popen(
                [sys.executable, "-I", "-s", "-c", worker_source],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=scrubbed_env,
                cwd=isolated_cwd,
            )
            try:
                stdout, stderr = proc.communicate(input=payload, timeout=timeout_seconds)
            except subprocess.TimeoutExpired as exc:
                proc.kill()
                try:
                    proc.communicate(timeout=2)
                except Exception:
                    pass
                raise TimeoutError(
                    f"Plugin '{self.manifest.name}' execution timed out after {timeout_seconds}s"
                ) from exc

        out_line = (stdout or "").strip().splitlines()[-1] if (stdout or "").strip() else ""
        if out_line:
            try:
                parsed = json.loads(out_line)
                if parsed.get("ok"):
                    return parsed.get("result", {})
                err_type = parsed.get("error_type", "RuntimeError")
                err_msg = parsed.get("error", "Plugin execution failed")
                if err_type == "ImportError":
                    raise ImportError(err_msg)
                if err_type == "MemoryError":
                    raise MemoryError(err_msg)
                if err_type == "PermissionError":
                    raise PermissionError(err_msg)
                raise RuntimeError(f"{err_type}: {err_msg}")
            except json.JSONDecodeError:
                pass
        raise RuntimeError(f"Plugin sandbox subprocess failed (code={proc.returncode}): {(stderr or stdout)[:300]}")


class SandboxImportHook:
    """Thread-scoped import hook for sandboxed plugin imports."""

    def __init__(self, sandbox: PluginSandbox, owner_tid: int | None = None):
        self.sandbox = sandbox
        self.owner_tid = owner_tid

    def find_spec(self, fullname: str, path: Any, target: Any = None):
        """Enforce fail-closed import policy only on the owning sandbox thread."""
        if self.owner_tid is not None and threading.get_ident() != self.owner_tid:
            return None

        plugin_name = self.sandbox.manifest.name
        if fullname == plugin_name or fullname.startswith(f"{plugin_name}."):
            return None  # Use default finder for plugin's own modules

        if not self.sandbox.validate_import(fullname):
            raise ImportError(f"Import blocked by sandbox: {fullname}")

        return None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        pass


def _resolve_contained_path(plugin_path: Path, relative_file: str) -> Path:
    """Resolve a relative plugin file path and ensure it cannot escape plugin_path."""
    base = plugin_path.resolve()
    candidate = (base / relative_file).resolve()
    if not candidate.is_relative_to(base):
        raise ValueError(f"Plugin path escapes plugin directory: {relative_file!r}")
    return candidate


def create_plugin_module(manifest: PluginManifest, plugin_path: Path) -> ModuleType:
    """Create a new module for the plugin."""
    module_name = manifest.name
    spec = importlib.util.spec_from_loader(module_name, loader=None)
    module = importlib.util.module_from_spec(spec)
    entry_point = _resolve_contained_path(plugin_path, manifest.entry_point)
    module.__file__ = str(entry_point)
    module.__path__ = [str(plugin_path.resolve())]
    module.__manifest__ = manifest
    module.__plugin_path__ = plugin_path
    return module


def load_plugin_module(manifest: PluginManifest, plugin_path: Path) -> ModuleType:
    """Load plugin module and optional hooks module with strict sandboxing and isolated globals."""
    errors = manifest.validate()
    if errors:
        raise ValueError(f"Invalid plugin manifest for {manifest.name}: {'; '.join(errors)}")

    sandbox = PluginSandbox(manifest, plugin_path)
    entry_point = _resolve_contained_path(plugin_path, manifest.entry_point)
    if not entry_point.exists():
        raise FileNotFoundError(f"Entry point not found: {entry_point}")

    with sandbox.sandboxed_import():
        spec = importlib.util.spec_from_file_location(manifest.name, entry_point)
        if spec is None or spec.loader is None:
            raise ImportError(f"Unable to create module spec for {entry_point}")
        module = importlib.util.module_from_spec(spec)

        # Isolate restricted_globals per module
        module.__dict__.update(
            sandbox.create_restricted_globals(module_name=manifest.name, package_name=manifest.name)
        )
        module.__manifest__ = manifest
        module.__plugin_path__ = plugin_path
        module.__sandbox__ = sandbox

        spec.loader.exec_module(module)

        # Load hooks module if exists (with its own fresh isolated globals dict)
        hooks_path = _resolve_contained_path(plugin_path, manifest.hooks_file)
        if hooks_path.exists():
            hooks_name = f"{manifest.name}.hooks"
            hooks_spec = importlib.util.spec_from_file_location(hooks_name, hooks_path)
            if hooks_spec is None or hooks_spec.loader is None:
                raise ImportError(f"Unable to create hooks spec for {hooks_path}")
            hooks_module = importlib.util.module_from_spec(hooks_spec)
            hooks_module.__dict__.update(
                sandbox.create_restricted_globals(module_name=hooks_name, package_name=manifest.name)
            )
            hooks_module.__manifest__ = manifest
            hooks_module.__plugin_path__ = plugin_path
            hooks_module.__sandbox__ = sandbox
            hooks_spec.loader.exec_module(hooks_module)
            module.__hooks__ = hooks_module

        return module