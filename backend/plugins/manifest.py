"""
JARVIS OMEGA - Plugin Manifest
Defines plugin structure, permissions, validation, and cryptographic integrity.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path, PureWindowsPath
from typing import Any, Optional


_PLUGIN_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(-[a-zA-Z0-9.-]+)?(\+[a-zA-Z0-9.-]+)?$")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


def _validate_safe_relative_path(value: str, field_name: str) -> Optional[str]:
    """Validate that a manifest path is a safe relative path without traversal."""
    if not isinstance(value, str) or not value.strip():
        return f"{field_name} must be a non-empty relative path"
    if "\x00" in value:
        return f"{field_name} contains null byte"
    if value.startswith(("/", "\\")):
        return f"{field_name} must be a relative path, not absolute: {value!r}"
    win_path = PureWindowsPath(value)
    if win_path.drive or win_path.is_absolute() or Path(value).is_absolute():
        return f"{field_name} must be a relative path, not absolute: {value!r}"
    parts = value.replace("\\", "/").split("/")
    if any(part == ".." for part in parts):
        return f"{field_name} must not contain path traversal ('..'): {value!r}"
    return None


class PluginPermission(str, Enum):
    """Plugin permissions"""
    # System access
    FILE_READ = "file:read"
    FILE_WRITE = "file:write"
    FILE_EXECUTE = "file:execute"
    PROCESS_EXECUTE = "process:execute"
    NETWORK_ACCESS = "network:access"

    # Agent/Tool access
    TOOL_REGISTER = "tool:register"
    TOOL_EXECUTE = "tool:execute"
    AGENT_REGISTER = "agent:register"
    AGENT_EXECUTE = "agent:execute"

    # Data access
    MEMORY_READ = "memory:read"
    MEMORY_WRITE = "memory:write"
    CONFIG_READ = "config:read"
    CONFIG_WRITE = "config:write"

    # External services
    GITHUB_ACCESS = "github:access"
    BROWSER_ACCESS = "browser:access"
    SANDBOX_ACCESS = "sandbox:access"
    LLM_ACCESS = "llm:access"

    # UI/UX
    UI_RENDER = "ui:render"
    NOTIFICATION_SEND = "notification:send"

    # Admin
    PLUGIN_MANAGE = "plugin:manage"
    SYSTEM_SHUTDOWN = "system:shutdown"


class PluginType(str, Enum):
    """Plugin types"""
    TOOL = "tool"           # Provides tools
    AGENT = "agent"         # Provides agents
    HOOK = "hook"           # Event hooks
    UI = "ui"               # UI components
    INTEGRATION = "integration"  # External service integration
    THEME = "theme"         # UI themes
    EXTENSION = "extension" # VS Code style extensions


@dataclass
class PluginDependency:
    """Plugin dependency"""
    name: str
    version: str = "*"  # Semver range
    optional: bool = False
    source: str = "marketplace"  # marketplace, local, git


@dataclass
class PluginHook:
    """Plugin hook definition"""
    event: str
    handler: str  # Function name in hooks module
    priority: int = 0  # Higher = earlier execution
    async_handler: bool = True


@dataclass
class PluginManifest:
    """Plugin manifest - defines plugin metadata, permissions, and integrity."""
    # Required
    name: str
    version: str
    description: str
    author: str

    # Optional metadata
    license: str = "MIT"
    homepage: str = ""
    repository: str = ""
    keywords: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)

    # Plugin structure
    type: PluginType = PluginType.TOOL
    entry_point: str = "main.py"  # Main module
    hooks_file: str = "hooks.py"  # Event hooks

    # Permissions
    permissions: list[PluginPermission] = field(default_factory=list)
    required_permissions: list[str] = field(default_factory=list)

    # Dependencies
    dependencies: list[PluginDependency] = field(default_factory=list)
    python_requires: str = ">=3.11"
    min_jarvis_version: str = "1.0.0"

    # Exports
    tools: list[str] = field(default_factory=list)      # Tool names to register
    agents: list[str] = field(default_factory=list)     # Agent classes to register
    hooks: list[PluginHook] = field(default_factory=list)  # Event hooks
    ui_components: list[str] = field(default_factory=list)  # UI component names

    # Configuration
    config_schema: dict = field(default_factory=dict)  # JSON schema for config
    default_config: dict = field(default_factory=dict)

    # Integrity
    checksum: str = ""
    signature: str = ""

    # Runtime (fail closed by default: auto_load requires explicit opt-in)
    sandboxed: bool = True
    auto_load: bool = False
    hot_reload: bool = False

    def __post_init__(self):
        # Normalize string dependencies passed by legacy plugins
        normalized_deps: list[PluginDependency] = []
        for dep in self.dependencies:
            if isinstance(dep, PluginDependency):
                normalized_deps.append(dep)
            elif isinstance(dep, str):
                normalized_deps.append(PluginDependency(name=dep))
            elif isinstance(dep, dict):
                normalized_deps.append(PluginDependency(**dep))
            else:
                raise TypeError(f"Invalid dependency entry: {dep!r}")
        self.dependencies = normalized_deps

        # Normalize string permissions if provided as raw strings
        normalized_perms: list[PluginPermission] = []
        for perm in self.permissions:
            normalized_perms.append(perm if isinstance(perm, PluginPermission) else PluginPermission(perm))
        self.permissions = normalized_perms

    @classmethod
    def from_file(cls, path: Path) -> "PluginManifest":
        """Load and schema-validate manifest from JSON file."""
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, dict):
            raise ValueError("Plugin manifest JSON root must be an object")

        for req_key in ("name", "version", "description", "author"):
            val = data.get(req_key)
            if not isinstance(val, str) or not val.strip():
                raise ValueError(f"Manifest field '{req_key}' must be a non-empty string")

        str_fields = (
            "license", "homepage", "repository", "entry_point", "hooks_file",
            "python_requires", "min_jarvis_version", "checksum", "signature",
        )
        for sf in str_fields:
            if sf in data and not isinstance(data[sf], str):
                raise ValueError(f"Manifest field '{sf}' must be a string")

        list_str_fields = ("keywords", "categories", "tools", "agents", "ui_components", "required_permissions")
        for lf in list_str_fields:
            if lf in data:
                val = data[lf]
                if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
                    raise ValueError(f"Manifest field '{lf}' must be a list of strings")

        for df in ("config_schema", "default_config"):
            if df in data and not isinstance(data[df], dict):
                raise ValueError(f"Manifest field '{df}' must be an object")

        for bf in ("sandboxed", "auto_load", "hot_reload"):
            if bf in data and not isinstance(data[bf], bool):
                raise ValueError(f"Manifest field '{bf}' must be a boolean")

        raw_perms = data.get("permissions", [])
        if not isinstance(raw_perms, list):
            raise ValueError("Manifest field 'permissions' must be a list")
        permissions = [PluginPermission(p) for p in raw_perms]

        raw_deps = data.get("dependencies", [])
        if not isinstance(raw_deps, list):
            raise ValueError("Manifest field 'dependencies' must be a list")
        dependencies = []
        for d in raw_deps:
            if isinstance(d, str):
                dependencies.append(PluginDependency(name=d))
            elif isinstance(d, dict) and isinstance(d.get("name"), str):
                dependencies.append(PluginDependency(**d))
            else:
                raise ValueError(f"Invalid dependency schema: {d!r}")

        raw_hooks = data.get("hooks", [])
        if not isinstance(raw_hooks, list):
            raise ValueError("Manifest field 'hooks' must be a list")
        hooks = []
        for h in raw_hooks:
            if not isinstance(h, dict) or not isinstance(h.get("event"), str) or not isinstance(h.get("handler"), str):
                raise ValueError(f"Invalid hook schema: {h!r}")
            hooks.append(PluginHook(**h))

        plugin_type = PluginType(data.get("type", "tool"))

        manifest = cls(
            name=data["name"],
            version=data["version"],
            description=data["description"],
            author=data["author"],
            license=data.get("license", "MIT"),
            homepage=data.get("homepage", ""),
            repository=data.get("repository", ""),
            keywords=data.get("keywords", []),
            categories=data.get("categories", []),
            type=plugin_type,
            entry_point=data.get("entry_point", "main.py"),
            hooks_file=data.get("hooks_file", "hooks.py"),
            permissions=permissions,
            required_permissions=data.get("required_permissions", []),
            dependencies=dependencies,
            python_requires=data.get("python_requires", ">=3.11"),
            min_jarvis_version=data.get("min_jarvis_version", "1.0.0"),
            tools=data.get("tools", []),
            agents=data.get("agents", []),
            hooks=hooks,
            ui_components=data.get("ui_components", []),
            config_schema=data.get("config_schema", {}),
            default_config=data.get("default_config", {}),
            checksum=data.get("checksum", ""),
            signature=data.get("signature", ""),
            sandboxed=data.get("sandboxed", True),
            auto_load=data.get("auto_load", True),
            hot_reload=data.get("hot_reload", True),
        )

        errors = manifest.validate()
        if errors:
            raise ValueError(f"Invalid plugin manifest: {'; '.join(errors)}")
        return manifest

    def to_file(self, path: Path):
        """Save manifest to JSON file."""
        data = {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "author": self.author,
            "license": self.license,
            "homepage": self.homepage,
            "repository": self.repository,
            "keywords": self.keywords,
            "categories": self.categories,
            "type": self.type.value,
            "entry_point": self.entry_point,
            "hooks_file": self.hooks_file,
            "permissions": [p.value for p in self.permissions],
            "required_permissions": self.required_permissions,
            "dependencies": [
                {"name": d.name, "version": d.version, "optional": d.optional, "source": d.source}
                for d in self.dependencies
            ],
            "python_requires": self.python_requires,
            "min_jarvis_version": self.min_jarvis_version,
            "tools": self.tools,
            "agents": self.agents,
            "hooks": [
                {"event": h.event, "handler": h.handler, "priority": h.priority, "async_handler": h.async_handler}
                for h in self.hooks
            ],
            "ui_components": self.ui_components,
            "config_schema": self.config_schema,
            "default_config": self.default_config,
            "checksum": self.checksum,
            "signature": self.signature,
            "sandboxed": self.sandboxed,
            "auto_load": self.auto_load,
            "hot_reload": self.hot_reload,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    def validate(self) -> list[str]:
        """Validate manifest, return list of errors."""
        errors: list[str] = []

        if not self.name or not isinstance(self.name, str):
            errors.append("Plugin name is required")
        elif not _PLUGIN_SLUG_RE.match(self.name):
            errors.append(
                "Plugin name must match slug pattern ^[a-z0-9][a-z0-9_-]{1,63}$"
            )

        if not self.version or not isinstance(self.version, str):
            errors.append("Plugin version is required")
        elif not _SEMVER_RE.match(self.version):
            errors.append("Version must be valid semver (e.g., 1.0.0)")

        if not self.description:
            errors.append("Plugin description is required")
        if not self.author:
            errors.append("Plugin author is required")

        entry_err = _validate_safe_relative_path(self.entry_point, "entry_point")
        if entry_err:
            errors.append(entry_err)

        hooks_err = _validate_safe_relative_path(self.hooks_file, "hooks_file")
        if hooks_err:
            errors.append(hooks_err)

        for perm in self.permissions:
            if perm not in PluginPermission:
                errors.append(f"Invalid permission: {perm}")

        if self.checksum:
            normalized_chk = self.checksum.lower().removeprefix("sha256:")
            if not _SHA256_HEX_RE.match(normalized_chk):
                errors.append("checksum must be a 64-character hex SHA-256 digest")

        return errors

    @staticmethod
    def calculate_checksum(plugin_dir: Path) -> str:
        """Compute deterministic SHA-256 checksum over all plugin files (excluding manifest.json)."""
        plugin_root = Path(plugin_dir).resolve()
        if not plugin_root.is_dir():
            raise FileNotFoundError(f"Plugin directory not found: {plugin_dir}")

        hasher = hashlib.sha256()
        files = sorted(
            (
                p for p in plugin_root.rglob("*")
                if p.is_file()
                and p.name != "manifest.json"
                and "__pycache__" not in p.parts
                and p.suffix != ".pyc"
            ),
            key=lambda p: p.relative_to(plugin_root).as_posix(),
        )
        for file_path in files:
            rel = file_path.relative_to(plugin_root).as_posix().encode("utf-8")
            hasher.update(rel + b"\x00")
            hasher.update(file_path.read_bytes())
            hasher.update(b"\x00")
        return hasher.hexdigest()

    def verify_checksum(self, plugin_dir: Path) -> bool:
        """Verify stored SHA-256 checksum against plugin directory contents."""
        if not self.checksum:
            return False
        expected = self.checksum.lower().removeprefix("sha256:")
        if not _SHA256_HEX_RE.match(expected):
            return False
        actual = self.calculate_checksum(plugin_dir)
        return hmac.compare_digest(actual, expected)

    def _canonical_signing_payload(self, checksum: str) -> bytes:
        return f"{self.name}:{self.version}:{checksum}".encode("utf-8")

    def sign(self, plugin_dir: Path, secret_or_private_key: bytes | str | Any) -> str:
        """Calculate checksum and sign manifest using HMAC-SHA256 secret or Ed25519 private key."""
        self.checksum = self.calculate_checksum(plugin_dir)
        payload = self._canonical_signing_payload(self.checksum)

        if isinstance(secret_or_private_key, (bytes, str)):
            secret_bytes = (
                secret_or_private_key.encode("utf-8")
                if isinstance(secret_or_private_key, str)
                else secret_or_private_key
            )
            tag = hmac.new(secret_bytes, payload, hashlib.sha256).hexdigest()
            self.signature = f"hmac-sha256:{tag}"
            return self.signature

        # Ed25519PrivateKey from cryptography
        sig_bytes = secret_or_private_key.sign(payload)
        self.signature = f"ed25519:{base64.b64encode(sig_bytes).decode('ascii')}"
        return self.signature

    def verify_integrity(
        self,
        plugin_dir: Path,
        public_key_or_secret: bytes | str | Any | None = None,
    ) -> bool:
        """
        Verify manifest validity, path containment, SHA-256 checksum, and
        HMAC-SHA256 or Ed25519 signature when public_key_or_secret (or signature) is provided.
        """
        if self.validate():
            return False

        plugin_root = Path(plugin_dir).resolve()
        entry_path = (plugin_root / self.entry_point).resolve()
        if not entry_path.is_relative_to(plugin_root):
            return False

        if not self.verify_checksum(plugin_root):
            return False

        normalized_checksum = self.checksum.lower().removeprefix("sha256:")
        payload = self._canonical_signing_payload(normalized_checksum)

        if public_key_or_secret is None:
            # Fail closed if manifest claims a signature but no verification key was provided
            return not bool(self.signature)

        if not self.signature:
            return False

        sig = self.signature
        if isinstance(public_key_or_secret, (bytes, str)) and not sig.startswith("ed25519:"):
            # Could be HMAC secret OR PEM/raw Ed25519 public key
            if isinstance(public_key_or_secret, str) and "BEGIN PUBLIC KEY" in public_key_or_secret:
                return self._verify_ed25519(public_key_or_secret.encode("utf-8"), sig, payload)
            if isinstance(public_key_or_secret, bytes) and b"BEGIN PUBLIC KEY" in public_key_or_secret:
                return self._verify_ed25519(public_key_or_secret, sig, payload)

            secret_bytes = (
                public_key_or_secret.encode("utf-8")
                if isinstance(public_key_or_secret, str)
                else public_key_or_secret
            )
            expected_sig = sig.removeprefix("hmac-sha256:").lower()
            actual_sig = hmac.new(secret_bytes, payload, hashlib.sha256).hexdigest()
            return hmac.compare_digest(actual_sig, expected_sig)

        return self._verify_ed25519(public_key_or_secret, sig, payload)

    @staticmethod
    def _verify_ed25519(public_key: Any, signature: str, payload: bytes) -> bool:
        """Verify Ed25519 signature using a public key object, PEM bytes, or raw 32-byte key."""
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
            from cryptography.hazmat.primitives.serialization import load_pem_public_key

            if isinstance(public_key, bytes):
                if b"BEGIN PUBLIC KEY" in public_key:
                    key_obj = load_pem_public_key(public_key)
                else:
                    key_obj = Ed25519PublicKey.from_public_bytes(public_key)
            elif isinstance(public_key, str):
                key_obj = load_pem_public_key(public_key.encode("utf-8"))
            else:
                key_obj = public_key

            if not isinstance(key_obj, Ed25519PublicKey):
                return False

            raw_sig = signature.removeprefix("ed25519:")
            try:
                sig_bytes = base64.b64decode(raw_sig, validate=True)
            except Exception:
                sig_bytes = bytes.fromhex(raw_sig)
            key_obj.verify(sig_bytes, payload)
            return True
        except Exception:
            return False


@dataclass
class PluginInfo:
    """Runtime plugin information"""
    manifest: PluginManifest
    path: Path
    loaded: bool = False
    enabled: bool = True
    error: Optional[str] = None
    module: Any = None
    hooks_module: Any = None
    config: dict = field(default_factory=dict)
    load_time: float = 0.0
    last_reload: Optional[float] = None

    def to_dict(self) -> dict:
        return {
            "name": self.manifest.name,
            "version": self.manifest.version,
            "description": self.manifest.description,
            "author": self.manifest.author,
            "type": self.manifest.type.value,
            "loaded": self.loaded,
            "enabled": self.enabled,
            "error": self.error,
            "tools": self.manifest.tools,
            "agents": self.manifest.agents,
            "hooks": len(self.manifest.hooks),
            "permissions": [p.value for p in self.manifest.permissions],
            "load_time": self.load_time,
            "last_reload": self.last_reload,
        }