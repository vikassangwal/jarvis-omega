# ADR 003: Plugin Architecture

## Status
Accepted

## Context
JARVIS OMEGA needs extensibility for tools, agents, hooks, and UI components without core modifications. Plugins should be sandboxed, hot-reloadable, and discoverable via marketplace.

## Decision
Implement a plugin system with:
- Manifest-based declaration (`manifest.json`)
- Permission-based security model
- Dynamic loading/unloading via import hooks
- File watching for hot reload
- Registry for discovery and versioning
- Marketplace for distribution

## Consequences
- **Positive**: Extensible without core changes, secure by default, hot reload for development
- **Negative**: Added complexity, import hook overhead, version compatibility concerns

## Permission Model
- Granular permissions (file:read, network:access, github:access, etc.)
- Sandboxed execution with restricted imports
- Config schema validation

## Implementation
- `backend/plugins/manifest.py` - Manifest and permissions
- `backend/plugins/plugin_manager.py` - Lifecycle management
- `backend/plugins/sandbox.py` - Import hook sandboxing
- `backend/plugins/registry.py` - Plugin registry
- `backend/plugins/hot_reload.py` - Watchdog-based reloading
- `backend/plugins/marketplace.py` - Marketplace client