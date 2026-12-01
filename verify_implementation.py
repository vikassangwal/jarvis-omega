#!/usr/bin/env python3
"""
JARVIS OMEGA - Implementation Verification
Checks completeness of all implemented components
"""

import os
import sys
from pathlib import Path
from typing import Dict, List, Tuple


# Expected file structure
EXPECTED_FILES = {
    # Phase 1: Foundation
    "backend/llm/__init__.py": "LLM client package",
    "backend/llm/base.py": "LLM base interface",
    "backend/llm/ollama_client.py": "Ollama client",
    "backend/llm/openai_client.py": "OpenAI client",
    "backend/llm/anthropic_client.py": "Anthropic client",
    "backend/llm/factory.py": "LLM factory",
    "backend/llm/models.py": "Model registry",

    "backend/sandbox/__init__.py": "Sandbox package",
    "backend/sandbox/base.py": "Sandbox base interface",
    "backend/sandbox/docker_sandbox.py": "Docker sandbox",
    "backend/sandbox/factory.py": "Sandbox factory",
    "backend/sandbox/models.py": "Sandbox models",
    "backend/sandbox/security.py": "Security policies",

    "backend/tools/github/__init__.py": "GitHub package",
    "backend/tools/github/auth.py": "GitHub auth",
    "backend/tools/github/client.py": "GitHub client",
    "backend/tools/github/models.py": "GitHub models",
    "backend/tools/github/tools.py": "GitHub tools",
    "backend/tools/github/webhook.py": "GitHub webhook",

    # Phase 2: Intelligence
    "backend/memory/code_memory.py": "Code memory",
    "backend/tools/ast_analyzer.py": "AST analyzer",
    "backend/tools/dependency_graph.py": "Dependency graph",
    "backend/tools/test_runner.py": "Test runner",
    "backend/tools/error_analyzer.py": "Error analyzer",
    "backend/tools/test_generator.py": "Test generator (enhanced)",
    "backend/tools/ci_integration.py": "CI integration",

    "backend/browser/__init__.py": "Browser package",
    "backend/browser/client.py": "Playwright client",
    "backend/browser/models.py": "Browser models",
    "backend/browser/tools.py": "Browser tools",
    "backend/browser/vision.py": "Visual grounding",
    "backend/browser/session.py": "Browser sessions",

    "backend/agents/self_correction.py": "Self-correction loop",
    "backend/agents/git_watcher.py": "Git watcher",
    "backend/agents/supervisor.py": "Supervisor agent",
    "backend/agents/team.py": "Agent teams",

    # Phase 3: Production
    "backend/plugins/__init__.py": "Plugin package",
    "backend/plugins/manifest.py": "Plugin manifest",
    "backend/plugins/sandbox.py": "Plugin sandbox",
    "backend/plugins/plugin_manager.py": "Plugin manager",
    "backend/plugins/registry.py": "Plugin registry",
    "backend/plugins/hot_reload.py": "Hot reload",
    "backend/plugins/marketplace.py": "Plugin marketplace",

    "backend/core/graph_state.py": "Graph state",
    "backend/core/human_in_loop.py": "Human in loop",

    # Phase 4: Advanced
    "backend/vision/__init__.py": "Vision package",
    "backend/vision/grounding.py": "Visual grounding",
    "backend/vision/mobile.py": "Mobile automation",
    "backend/vision/ocr.py": "OCR engine",
    "backend/vision/gesture.py": "Gesture controller",
    "backend/vision/models.py": "Vision models",

    # Frontend: VS Code Extension
    "frontend/vscode-extension/package.json": "VS Code package.json",
    "frontend/vscode-extension/tsconfig.json": "TypeScript config",
    "frontend/vscode-extension/README.md": "VS Code README",
    "frontend/vscode-extension/src/extension.ts": "Main extension",
    "frontend/vscode-extension/src/sidebar/chatView.ts": "Chat view",
    "frontend/vscode-extension/src/sidebar/agentsView.ts": "Agents view",
    "frontend/vscode-extension/src/sidebar/toolsView.ts": "Tools view",
    "frontend/vscode-extension/src/sidebar/memoryView.ts": "Memory view",
    "frontend/vscode-extension/src/sidebar/checkpointsView.ts": "Checkpoints view",
    "frontend/vscode-extension/src/sidebar/terminalView.ts": "Terminal view",
    "frontend/vscode-extension/src/diff/diffProvider.ts": "Diff provider",
    "frontend/vscode-extension/src/checkpoints/checkpointManager.ts": "Checkpoint manager",
    "frontend/vscode-extension/src/settings/settingsManager.ts": "Settings manager",
    "frontend/vscode-extension/src/telemetry/telemetryManager.ts": "Telemetry manager",
    "frontend/vscode-extension/src/voice/voiceManager.ts": "Voice manager",

    # Documentation
    "docs/API_REFERENCE.md": "API reference",
    "docs/BENCHMARK.md": "Benchmark suite",
    "docs/MIGRATION_GUIDE.md": "Migration guide",
    "docs/VIDEO_DEMOS.md": "Video demo scripts",
    "docs/ADR/001-llm-abstraction.md": "ADR 001",
    "docs/ADR/002-sandbox-isolation.md": "ADR 002",
    "docs/ADR/003-plugin-architecture.md": "ADR 003",
    "docs/ADR/004-multi-agent-supervision.md": "ADR 004",
    "docs/ADR/005-visual-grounding.md": "ADR 005",

    # Plugin Examples
    "plugins/slack-notifications/manifest.json": "Slack plugin",
    "plugins/github-integration/manifest.json": "GitHub plugin",
    "plugins/notion-sync/manifest.json": "Notion plugin",
    "plugins/jira-integration/manifest.json": "Jira plugin",
    "plugins/docker-manager/manifest.json": "Docker plugin",

    # Benchmarks
    "benchmarks/run_benchmarks.py": "Benchmark runner",

    # Root files
    "LICENSE": "MIT License",
}

# Expected directories
EXPECTED_DIRS = [
    "backend/llm",
    "backend/sandbox",
    "backend/tools/github",
    "backend/memory",
    "backend/tools",
    "backend/browser",
    "backend/agents",
    "backend/plugins",
    "backend/core",
    "backend/vision",
    "frontend/vscode-extension/src",
    "frontend/vscode-extension/src/sidebar",
    "frontend/vscode-extension/src/diff",
    "frontend/vscode-extension/src/checkpoints",
    "frontend/vscode-extension/src/settings",
    "frontend/vscode-extension/src/telemetry",
    "frontend/vscode-extension/src/voice",
    "docs/ADR",
    "plugins/slack-notifications",
    "plugins/github-integration",
    "plugins/notion-sync",
    "plugins/jira-integration",
    "plugins/docker-manager",
    "benchmarks",
]


def check_file(filepath: str, base_path: Path) -> Tuple[bool, str]:
    """Check if file exists and is non-empty"""
    full_path = base_path / filepath
    if not full_path.exists():
        return False, "MISSING"
    if full_path.stat().st_size == 0:
        return False, "EMPTY"
    return True, "OK"


def check_dir(dirpath: str, base_path: Path) -> Tuple[bool, str]:
    """Check if directory exists"""
    full_path = base_path / dirpath
    if not full_path.exists():
        return False, "MISSING"
    if not full_path.is_dir():
        return False, "NOT A DIR"
    return True, "OK"


def main():
    base_path = Path(__file__).parent / "outputs"

    if not base_path.exists():
        print(f"ERROR: Output directory not found: {base_path}")
        return 1

    print("="*60)
    print("JARVIS OMEGA - Implementation Verification")
    print("="*60)

    # Check files
    print("\n📁 Checking Files...")
    file_results = []
    for filepath, description in EXPECTED_FILES.items():
        exists, status = check_file(filepath, base_path)
        file_results.append((filepath, description, exists, status))
        icon = "✅" if exists else "❌"
        print(f"  {icon} {filepath} - {description} [{status}]")

    # Check directories
    print("\n📂 Checking Directories...")
    dir_results = []
    for dirpath in EXPECTED_DIRS:
        exists, status = check_dir(dirpath, base_path)
        dir_results.append((dirpath, exists, status))
        icon = "✅" if exists else "❌"
        print(f"  {icon} {dirpath} [{status}]")

    # Summary
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)

    total_files = len(EXPECTED_FILES)
    existing_files = sum(1 for _, _, exists, _ in file_results if exists)
    total_dirs = len(EXPECTED_DIRS)
    existing_dirs = sum(1 for _, exists, _ in dir_results if exists)

    print(f"Files: {existing_files}/{total_files} ({existing_files/total_files*100:.1f}%)")
    print(f"Dirs:  {existing_dirs}/{total_dirs} ({existing_dirs/total_dirs*100:.1f}%)")
    print(f"Total: {existing_files + existing_dirs}/{total_files + total_dirs}")

    # Missing files
    missing_files = [f for f, _, exists, _ in file_results if not exists]
    if missing_files:
        print(f"\n❌ Missing Files ({len(missing_files)}):")
        for f in missing_files:
            print(f"  - {f}")

    # Phase breakdown
    print("\n📋 Phase Breakdown:")
    phases = {
        "Phase 1 (Foundation)": [
            "backend/llm/", "backend/sandbox/", "backend/tools/github/"
        ],
        "Phase 2 (Intelligence)": [
            "backend/memory/", "backend/tools/ast_analyzer.py",
            "backend/tools/dependency_graph.py", "backend/tools/test_runner.py",
            "backend/tools/error_analyzer.py", "backend/tools/test_generator.py",
            "backend/tools/ci_integration.py", "backend/browser/",
            "backend/agents/self_correction.py", "backend/agents/git_watcher.py"
        ],
        "Phase 3 (Production)": [
            "backend/plugins/", "backend/core/graph_state.py",
            "backend/core/human_in_loop.py", "frontend/vscode-extension/"
        ],
        "Phase 4 (Advanced)": [
            "backend/vision/", "backend/agents/supervisor.py",
            "backend/agents/team.py", "backend/agents/git_watcher.py"
        ],
    }

    for phase, components in phases.items():
        phase_total = 0
        phase_existing = 0
        for comp in components:
            comp_path = base_path / comp
            if comp.endswith("/"):
                # Directory
                for root, dirs, files in os.walk(comp_path):
                    phase_total += len(files)
                    for file in files:
                        if (Path(root) / file).exists():
                            phase_existing += 1
            else:
                # File
                phase_total += 1
                if comp_path.exists():
                    phase_existing += 1

        pct = phase_existing/phase_total*100 if phase_total > 0 else 0
        icon = "✅" if pct >= 80 else "⚠️" if pct >= 50 else "❌"
        print(f"  {icon} {phase}: {phase_existing}/{phase_total} ({pct:.1f}%)")

    # Overall status
    overall_pct = (existing_files + existing_dirs) / (total_files + total_dirs) * 100
    print(f"\n🎯 Overall Completion: {overall_pct:.1f}%")

    if overall_pct >= 95:
        print("🎉 EXCELLENT - Implementation nearly complete!")
    elif overall_pct >= 80:
        print("✅ GOOD - Minor gaps remaining")
    elif overall_pct >= 60:
        print("⚠️ PARTIAL - Significant gaps")
    else:
        print("❌ INCOMPLETE - Major components missing")

    return 0 if overall_pct >= 80 else 1


if __name__ == "__main__":
    sys.exit(main())