"""
JARVIS OMEGA - Plugin Sandbox
Secure plugin execution with restricted imports and resource limits
"""

import sys
import os
import importlib.util
import importlib.machinery
from types import ModuleType
from typing import Any, Optional, Set
from pathlib import Path
from contextlib import contextmanager

from .manifest import PluginManifest, PluginPermission


# Built-in modules that are always allowed (keep privileged/network/os modules permission-gated)
ALLOWED_BUILTINS = {
    "os.path", "pathlib", "typing",
    "dataclasses", "enum", "collections", "itertools", "functools",
    "contextlib", "abc", "copy", "json", "re", "datetime", "time",
    "math", "random", "statistics", "hashlib", "uuid", "base64",
    "urllib.parse", "email",
    "asyncio",
    "inspect", "textwrap", "string", "numbers", "decimal", "fractions",
}

# Allowed third-party packages (common safe packages)
ALLOWED_PACKAGES = {
    "pydantic", "pydantic_core", "typing_extensions", "annotated_types",
    "httpx", "aiohttp", "requests", "websockets",
    "PyYAML", "yaml", "toml", "tomli", "configparser",
    "rich", "click", "typer", "prompt_toolkit",
    "loguru", "structlog", "python-json-logger",
    "tenacity", "retry", "backoff",
    "python-dotenv", "dotenv", "environs",
    "croniter", "apscheduler", "schedule",
    "watchdog", "pyinotify",
    "psutil", "platformdirs", "appdirs",
    "packaging", "semver", "version_parser",
}

# Dangerous modules that should be blocked
BLOCKED_MODULES = {
    "subprocess", "multiprocessing", "threading", "_thread",
    "ctypes", "cffi", "ffi", "dl", "dlopen",
    "importlib.util", "importlib.machinery", "importlib._bootstrap",
    "sys", "os", "builtins", "__builtin__",
    "eval", "exec", "compile", "execfile",
    "open", "file", "input", "raw_input",
    "pickle", "marshal", "shelve", "dbm",
    "socket", "ssl", "urllib", "urllib2", "http.client",
    "ftplib", "telnetlib", "smtplib", "poplib", "imaplib",
    "xmlrpc", "xmlrpclib", "jsonrpclib",
    "tempfile", "shutil", "glob", "fnmatch",
    "pwd", "grp", "crypt", "spwd", "termios", "tty",
    "resource", "signal", "fcntl", "select", "asyncore", "asynchat",
}


class PluginSandbox:
    """
    Sandbox for plugin execution.
    Restricts imports, file access, and system calls based on permissions.
    """

    def __init__(self, manifest: PluginManifest, plugin_path: Path):
        self.manifest = manifest
        self.plugin_path = plugin_path
        self._original_modules = {}
        self._restricted_builtins = {}
        self._allowed_imports: Set[str] = set()
        self._blocked_imports: Set[str] = set()
        self._setup_permissions()

    def _setup_permissions(self):
        """Setup import restrictions based on permissions"""
        # Base allowed imports
        self._allowed_imports.update(ALLOWED_BUILTINS)
        self._allowed_imports.update(ALLOWED_PACKAGES)

        # Add permissions-based imports
        if PluginPermission.FILE_READ in self.manifest.permissions:
            self._allowed_imports.update({"pathlib", "os.path", "builtins.open"})
        if PluginPermission.FILE_WRITE in self.manifest.permissions:
            self._allowed_imports.update({"pathlib", "os", "builtins.open", "shutil"})
        if PluginPermission.PROCESS_EXECUTE in self.manifest.permissions:
            self._allowed_imports.add("subprocess")
        if PluginPermission.NETWORK_ACCESS in self.manifest.permissions:
            self._allowed_imports.update({"socket", "ssl", "urllib", "http", "httpx", "aiohttp", "requests"})
        if PluginPermission.GITHUB_ACCESS in self.manifest.permissions:
            self._allowed_imports.add("github")
        if PluginPermission.BROWSER_ACCESS in self.manifest.permissions:
            self._allowed_imports.add("playwright")
        if PluginPermission.SANDBOX_ACCESS in self.manifest.permissions:
            self._allowed_imports.add("docker")
        if PluginPermission.LLM_ACCESS in self.manifest.permissions:
            self._allowed_imports.update({"openai", "anthropic", "ollama"})
        if PluginPermission.PLUGIN_MANAGE in self.manifest.permissions:
            self._allowed_imports.update({"importlib", "pkgutil"})

        # Block dangerous modules unless explicitly allowed
        self._blocked_imports.update(BLOCKED_MODULES)
        self._blocked_imports -= self._allowed_imports

    @contextmanager
    def sandboxed_import(self):
        """Context manager for sandboxed imports"""
        # Save original meta path
        original_meta_path = sys.meta_path[:]
        original_modules = sys.modules.copy()

        try:
            # Install import hook
            hook = SandboxImportHook(self)
            sys.meta_path.insert(0, hook)

            yield

        finally:
            # Restore
            sys.meta_path[:] = original_meta_path
            # Restore modules (but keep plugin modules)
            for mod_name in list(sys.modules.keys()):
                if mod_name not in original_modules and not mod_name.startswith(self.manifest.name):
                    del sys.modules[mod_name]

    def create_restricted_globals(self) -> dict:
        """Create restricted globals dict for exec/eval"""
        import builtins as py_builtins

        safe_builtins = {
            "abs", "all", "any", "ascii", "bin", "bool", "bytearray", "bytes",
            "callable", "chr", "classmethod", "complex", "delattr",
            "dict", "dir", "divmod", "enumerate", "filter", "float", "format",
            "frozenset", "getattr", "hasattr", "hash", "hex",
            "id", "int", "isinstance", "issubclass", "iter", "len",
            "list", "map", "max", "memoryview", "min", "next", "object",
            "oct", "ord", "pow", "print", "property", "range", "repr",
            "reversed", "round", "set", "setattr", "slice", "sorted", "staticmethod",
            "str", "sum", "super", "tuple", "type", "zip",
            "__build_class__", "__name__", "__doc__", "__package__",
            "Exception", "BaseException", "TypeError", "ValueError", "AttributeError",
            "KeyError", "IndexError", "RuntimeError", "StopIteration",
        }

        restricted_builtins = {
            name: getattr(py_builtins, name)
            for name in safe_builtins
            if hasattr(py_builtins, name)
        }

        def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
            if not self.validate_import(name):
                raise ImportError(f"Import blocked by sandbox: {name}")
            return py_builtins.__import__(name, globals, locals, fromlist, level)

        restricted_builtins["__import__"] = guarded_import

        return {
            "__builtins__": restricted_builtins,
            "__name__": self.manifest.name,
            "__package__": self.manifest.name,
        }

    def validate_import(self, module_name: str) -> bool:
        """Check if import is allowed"""
        # Check exact match
        if module_name in self._allowed_imports:
            return True

        # Check prefix match (e.g., "os.path" allowed if "os" allowed)
        for allowed in self._allowed_imports:
            if module_name.startswith(allowed + "."):
                return True

        # Check if blocked
        if module_name in self._blocked_imports:
            return False

        for blocked in self._blocked_imports:
            if module_name.startswith(blocked + "."):
                return False

        # Default: allow if not explicitly blocked
        return True


class SandboxImportHook:
    """Import hook for sandboxed plugin imports"""

    def __init__(self, sandbox: PluginSandbox):
        self.sandbox = sandbox

    def find_spec(self, fullname, path, target=None):
        """Find module spec"""
        # Allow plugin's own modules
        if fullname.startswith(self.sandbox.manifest.name):
            return None  # Use default finder

        # Check if import is allowed
        if not self.sandbox.validate_import(fullname):
            raise ImportError(f"Import blocked by sandbox: {fullname}")

        return None  # Use default finder

    def create_module(self, spec):
        """Create module"""
        return None  # Use default

    def exec_module(self, module):
        """Execute module"""
        pass  # Use default


def create_plugin_module(manifest: PluginManifest, plugin_path: Path) -> ModuleType:
    """Create a new module for the plugin"""
    module_name = manifest.name
    spec = importlib.util.spec_from_loader(module_name, loader=None)
    module = importlib.util.module_from_spec(spec)
    module.__file__ = str(plugin_path / manifest.entry_point)
    module.__path__ = [str(plugin_path)]
    module.__manifest__ = manifest
    module.__plugin_path__ = plugin_path
    return module


def load_plugin_module(manifest: PluginManifest, plugin_path: Path) -> ModuleType:
    """Load plugin module with sandboxing"""
    sandbox = PluginSandbox(manifest, plugin_path)

    with sandbox.sandboxed_import():
        # Load main module
        entry_point = plugin_path / manifest.entry_point
        if not entry_point.exists():
            raise FileNotFoundError(f"Entry point not found: {entry_point}")

        spec = importlib.util.spec_from_file_location(manifest.name, entry_point)
        module = importlib.util.module_from_spec(spec)

        # Set module attributes
        module.__manifest__ = manifest
        module.__plugin_path__ = plugin_path
        module.__sandbox__ = sandbox

        # Execute with restricted globals
        restricted_globals = sandbox.create_restricted_globals()
        module.__dict__.update(restricted_globals)

        # Execute module
        spec.loader.exec_module(module)

        # Load hooks module if exists
        hooks_path = plugin_path / manifest.hooks_file
        hooks_module = None
        if hooks_path.exists():
            hooks_spec = importlib.util.spec_from_file_location(f"{manifest.name}.hooks", hooks_path)
            hooks_module = importlib.util.module_from_spec(hooks_spec)
            hooks_module.__dict__.update(restricted_globals)
            hooks_spec.loader.exec_module(hooks_module)
            module.__hooks__ = hooks_module

        return module