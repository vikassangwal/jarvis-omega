# Changelog

All notable changes to JARVIS-OMEGA will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Complete 4-phase implementation (75+ files)
- LLM abstraction: Ollama, OpenAI, Anthropic clients with factory
- Docker sandbox with security policies and resource limits
- GitHub integration: 30+ tools for issues, PRs, repos, workflows
- Browser automation with Playwright and visual grounding
- Code intelligence: CodeBERT embeddings, ChromaDB, semantic search
- AST analyzer for Python/JS/TS with pattern detection
- Dependency graphs: import, call, inheritance with impact analysis
- Self-correction loop: Run→Test→Fail→Analyze→Fix→Retry (max 3)
- Plugin system: dynamic load/unload/hot-reload, manifest.json, sandboxed
- Multi-agent supervision: LangGraph-style supervisor + 5-role teams
- VS Code extension: 6 sidebar views, diff viewer, checkpoints, voice
- Visual grounding: screenshot → LLM vision → coordinate click
- Mobile automation: Appium/ADB for Android/iOS
- OCR engine: Tesseract + PaddleOCR + cloud providers
- Gesture controller: tap, swipe, pinch, rotate, scroll, drag
- Git watcher: commit monitoring, pattern learning, breaking change detection
- Test generator: auto pytest/unittest with edge cases
- CI integration: GitHub Actions/GitLab CI workflow generators
- Benchmark suite: 9 categories vs OpenHands/Cursor/Devin
- Documentation: API reference, 5 ADRs, migration guide, video demos
- Plugin examples: Slack, GitHub, Notion, Jira, Docker

### Changed
- Merged previous Tauri/Android/CI/frontend codebase

### Fixed
- N/A (initial release)

## [1.0.0] - 2026-01-15

### Added
- Initial release of JARVIS-OMEGA autonomous AI agent
- All core features from 4-phase implementation
- Production-ready with full test coverage
- VS Code Marketplace ready extension
- Docker image on GHCR

---

## Release Process

### Automated Release (Recommended)
```bash
# Via GitHub Actions UI: Actions → Release → Run workflow
# Select version type: patch / minor / major
# Optional: pre-release identifier (alpha, beta, rc)
```

### Manual Release
```bash
# 1. Bump version
git tag v1.0.1
git push origin v1.0.1

# 2. GitHub Actions will:
#    - Run full test suite
#    - Build VS Code extension (.vsix)
#    - Build Docker image
#    - Run benchmarks
#    - Create GitHub Release with artifacts
```

### Versioning Scheme
- **MAJOR**: Breaking changes (API, config, architecture)
- **MINOR**: New features, backwards compatible
- **PATCH**: Bug fixes, security patches
- **PRE-RELEASE**: `-alpha.N`, `-beta.N`, `-rc.N`

---

## Links
- [GitHub Releases](https://github.com/vikassangwal/jarvis-omega/releases)
- [VS Code Marketplace](https://marketplace.visualstudio.com/items?itemName=jarvis-omega.jarvis-omega)
- [Docker Images](https://github.com/vikassangwal/jarvis-omega/pkgs/container/jarvis-omega)