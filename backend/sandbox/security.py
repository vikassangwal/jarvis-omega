"""
Sandbox Security
================
Security utilities for sandbox isolation.
"""

import os
import re
from typing import List, Set
from pathlib import Path


# Dangerous patterns that should be blocked
DANGEROUS_PATTERNS = [
    # System access
    r"os\.system",
    r"subprocess\.(run|call|Popen)",
    r"eval\(",
    r"exec\(",
    r"__import__\(",
    r"importlib\.",
    r"import\s+os",
    r"import\s+subprocess",
    r"import\s+sys",
    r"import\s+shutil",
    r"import\s+pathlib",
    r"from\s+os\s+import",
    r"from\s+subprocess\s+import",
    r"from\s+sys\s+import",
    r"from\s+shutil\s+import",
    r"from\s+pathlib\s+import",

    # File system
    r"open\(",
    r"Path\(",
    r"os\.path",
    r"os\.listdir",
    r"os\.walk",
    r"os\.mkdir",
    r"os\.rmdir",
    r"os\.remove",
    r"os\.unlink",
    r"shutil\.",

    # Network
    r"socket\.",
    r"urllib\.",
    r"requests\.",
    r"httpx\.",
    r"aiohttp\.",
    r"http\.client",

    # Process
    r"multiprocessing\.",
    r"threading\.",
    r"_thread\.",

    # Dangerous builtins
    r"__builtins__",
    r"globals\(",
    r"locals\(",
    r"vars\(",
    r"dir\(",
    r"getattr\(",
    r"setattr\(",
    r"delattr\(",
    r"hasattr\(",

    # Code injection
    r"compile\(",
    r"types\.FunctionType",
    r"types\.CodeType",
]

# Allowed modules for Python execution
ALLOWED_MODULES = {
    "math", "random", "datetime", "json", "re", "string",
    "collections", "itertools", "functools", "operator",
    "statistics", "decimal", "fractions", "numbers",
    "typing", "dataclasses", "enum", "uuid", "hashlib",
    "base64", "binascii", "textwrap", "pprint", "copy",
    "inspect", "time", "calendar", "zoneinfo",
    "html", "urllib.parse", "email.utils",
    "csv", "xml.etree.ElementTree", "xml.dom.minidom",
    "sqlite3", "pickle", "shelve", "dbm",
    "logging", "argparse", "configparser",
    "pathlib",  # Read-only operations only
}

# Allowed builtins
ALLOWED_BUILTINS = {
    "abs", "all", "any", "ascii", "bin", "bool", "bytearray", "bytes",
    "callable", "chr", "complex", "dict", "divmod", "enumerate",
    "filter", "float", "format", "frozenset", "hash", "hex", "id",
    "int", "isinstance", "issubclass", "iter", "len", "list", "map",
    "max", "min", "next", "oct", "ord", "pow", "print", "range",
    "repr", "reversed", "round", "set", "slice", "sorted", "str",
    "sum", "tuple", "type", "zip", "zip_longest",
    "Exception", "ValueError", "TypeError", "KeyError", "IndexError",
    "AttributeError", "RuntimeError", "StopIteration", "ZeroDivisionError",
    "True", "False", "None", "Ellipsis", "NotImplemented",
}


def validate_python_code(code: str) -> tuple[bool, List[str]]:
    """
    Validate Python code for safety.

    Returns:
        (is_safe, violations)
    """
    violations = []

    # Check for dangerous patterns
    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, code):
            violations.append(f"Dangerous pattern detected: {pattern}")

    # Check imports
    import_pattern = r"^\s*(?:from\s+(\S+)\s+)?import\s+(\S+)"
    for match in re.finditer(import_pattern, code, re.MULTILINE):
        module = match.group(1) or match.group(2)
        module_base = module.split(".")[0]
        if module_base not in ALLOWED_MODULES:
            violations.append(f"Disallowed import: {module}")

    return len(violations) == 0, violations


def sanitize_environment(env: dict) -> dict:
    """Sanitize environment variables"""
    # Remove dangerous env vars
    dangerous = {
        "PATH", "LD_LIBRARY_PATH", "LD_PRELOAD", "PYTHONPATH",
        "HOME", "USER", "SHELL", "TERM", "DISPLAY",
        "AWS_", "AZURE_", "GOOGLE_", "GITHUB_", "GITLAB_",
        "DOCKER_", "KUBERNETES_", "KUBECONFIG",
    }

    safe_env = {}
    for key, value in env.items():
        if not any(key.startswith(d) for d in dangerous):
            safe_env[key] = value

    return safe_env


def get_safe_builtins() -> dict:
    """Get safe builtins dict for exec"""
    return {name: __builtins__[name] for name in ALLOWED_BUILTINS if name in __builtins__}


class SecurityError(Exception):
    """Security violation error"""
    pass