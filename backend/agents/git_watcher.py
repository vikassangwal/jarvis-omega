"""
JARVIS OMEGA - Git Watcher
Monitors git commits, learns patterns, and triggers automation
"""

import asyncio
import hashlib
import json
import os
import subprocess
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, Callable, Awaitable

try:
    from ..tools.github.client import GitHubAPIClient
    from ..tools.ast_analyzer import ASTAnalyzer, get_ast_analyzer
    from ..memory.code_memory import CodeMemory, get_code_memory
except ImportError:
    from tools.github.client import GitHubAPIClient
    from tools.ast_analyzer import ASTAnalyzer, get_ast_analyzer
    from memory.code_memory import CodeMemory, get_code_memory


@dataclass
class CommitInfo:
    """Git commit information"""
    sha: str
    message: str
    author: str
    author_email: str
    timestamp: datetime
    files_changed: list[str]
    additions: int
    deletions: int
    stats: dict = field(default_factory=dict)


@dataclass
class FileChange:
    """File change in commit"""
    file_path: str
    change_type: str  # added, modified, deleted, renamed
    old_path: str = ""
    diff: str = ""
    language: str = ""


@dataclass
class Pattern:
    """Learned code pattern"""
    id: str
    name: str
    pattern_type: str  # function, class, pattern, anti-pattern, convention
    language: str
    code_template: str
    description: str
    frequency: int = 1
    examples: list[str] = field(default_factory=list)
    confidence: float = 0.5
    created_at: datetime = field(default_factory=datetime.now)
    last_seen: datetime = field(default_factory=datetime.now)


@dataclass
class BreakingChange:
    """Detected breaking change"""
    type: str  # api_removed, signature_changed, behavior_changed, config_changed
    severity: str  # low, medium, high, critical
    file_path: str
    description: str
    old_signature: str = ""
    new_signature: str = ""
    suggested_migration: str = ""


class GitWatcher:
    """
    Monitors git repository for changes.
    Learns patterns, detects breaking changes, and triggers automation.
    """

    def __init__(
        self,
        repo_path: str = ".",
        github_client: GitHubAPIClient = None,
        code_memory: CodeMemory = None,
    ):
        self.repo_path = Path(repo_path).resolve()
        self.github_client = github_client
        self.code_memory = code_memory
        self._analyzer = get_ast_analyzer()

        self._last_checked_sha = None
        self._patterns: dict[str, Pattern] = {}
        self._breaking_changes: list[BreakingChange] = []
        self._callbacks: dict[str, list[Callable]] = defaultdict(list)
        self._running = False
        self._watch_task = None

    async def initialize(self):
        """Initialize git watcher"""
        # Get current HEAD
        self._last_checked_sha = await self._get_current_sha()

        # Load existing patterns
        await self._load_patterns()

    async def start_watching(self, interval: int = 60):
        """Start watching for changes"""
        self._running = True
        self._watch_task = asyncio.create_task(self._watch_loop(interval))

    async def stop_watching(self):
        """Stop watching"""
        self._running = False
        if self._watch_task:
            self._watch_task.cancel()
            try:
                await self._watch_task
            except asyncio.CancelledError:
                pass

    async def _watch_loop(self, interval: int):
        """Main watch loop"""
        while self._running:
            try:
                await self.check_for_changes()
            except Exception as e:
                print(f"Git watcher error: {e}")

            await asyncio.sleep(interval)

    async def check_for_changes(self) -> list[CommitInfo]:
        """Check for new commits"""
        current_sha = await self._get_current_sha()

        if current_sha == self._last_checked_sha:
            return []

        # Get new commits
        commits = await self._get_commits_between(self._last_checked_sha, current_sha)

        for commit in commits:
            await self._process_commit(commit)

        self._last_checked_sha = current_sha

        # Trigger callbacks
        for commit in commits:
            await self._trigger_callbacks("commit", commit)

        return commits

    async def _get_current_sha(self) -> str:
        """Get current HEAD SHA"""
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=self.repo_path,
                capture_output=True,
                text=True,
            )
        )
        return result.stdout.strip()

    async def _get_commits_between(self, from_sha: str, to_sha: str) -> list[CommitInfo]:
        """Get commits between two SHAs"""
        if not from_sha:
            return []

        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(
                ["git", "log", f"{from_sha}..{to_sha}", "--pretty=format:%H|%s|%an|%ae|%at", "--reverse"],
                cwd=self.repo_path,
                capture_output=True,
                text=True,
            )
        )

        commits = []
        for line in result.stdout.strip().split("\n"):
            if not line:
                continue
            parts = line.split("|", 4)
            if len(parts) == 5:
                sha, message, author, email, timestamp = parts
                commits.append(CommitInfo(
                    sha=sha,
                    message=message,
                    author=author,
                    author_email=email,
                    timestamp=datetime.fromtimestamp(int(timestamp)),
                    files_changed=[],
                    additions=0,
                    deletions=0,
                ))

        return commits

    async def _process_commit(self, commit: CommitInfo):
        """Process a commit"""
        # Get file changes
        commit.files_changed = await self._get_changed_files(commit.sha)
        commit.additions, commit.deletions = await self._get_commit_stats(commit.sha)

        # Analyze each changed file
        for file_path in commit.files_changed:
            await self._analyze_file_change(commit, file_path)

        # Update code memory
        if self.code_memory:
            await self._update_code_memory(commit)

        # Detect breaking changes
        breaking_changes = await self._detect_breaking_changes(commit)
        self._breaking_changes.extend(breaking_changes)

        # Extract patterns
        await self._extract_patterns(commit)

    async def _get_changed_files(self, sha: str) -> list[str]:
        """Get files changed in commit"""
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(
                ["git", "show", "--name-only", "--pretty=format:", sha],
                cwd=self.repo_path,
                capture_output=True,
                text=True,
            )
        )
        return [f for f in result.stdout.strip().split("\n") if f]

    async def _get_commit_stats(self, sha: str) -> tuple[int, int]:
        """Get additions/deletions for commit"""
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(
                ["git", "show", "--stat", "--pretty=format:", sha],
                cwd=self.repo_path,
                capture_output=True,
                text=True,
            )
        )

        # Parse stats output
        additions = deletions = 0
        for line in result.stdout.strip().split("\n"):
            if "insertion" in line or "deletion" in line:
                parts = line.split(",")
                for part in parts:
                    if "insertion" in part:
                        additions = int(part.strip().split()[0])
                    elif "deletion" in part:
                        deletions = int(part.strip().split()[0])
        return additions, deletions

    async def _analyze_file_change(self, commit: CommitInfo, file_path: str):
        """Analyze a specific file change"""
        try:
            # Get diff
            diff = await self._get_file_diff(commit.sha, file_path)

            # Get file content
            full_path = self.repo_path / file_path
            if full_path.exists():
                content = full_path.read_text(encoding="utf-8", errors="ignore")
                language = self._detect_language(file_path)

                # Analyze with AST
                if language in ("python", "javascript", "typescript"):
                    analysis = self._analyzer.analyze_file(content, file_path)

                    # Update code memory with new elements
                    if self.code_memory:
                        elements = analysis.elements if hasattr(analysis, "elements") else analysis
                        for elem in elements:
                            await self.code_memory.add_code_element(
                                file_path=file_path,
                                content=elem.code,
                                language=language,
                                element_type=elem.type,
                                name=elem.name,
                                signature=elem.signature,
                                docstring=elem.docstring,
                                start_line=elem.start_line,
                                end_line=elem.end_line,
                                complexity=elem.complexity,
                                dependencies=elem.dependencies,
                                tags=elem.tags,
                                repo=str(self.repo_path),
                                commit=commit.sha,
                            )

        except Exception as e:
            print(f"Error analyzing {file_path}: {e}")

    def _detect_language(self, file_path: str) -> str:
        """Detect programming language from file extension"""
        ext = Path(file_path).suffix.lower()
        lang_map = {
            ".py": "python",
            ".js": "javascript",
            ".jsx": "javascript",
            ".ts": "typescript",
            ".tsx": "typescript",
            ".java": "java",
            ".go": "go",
            ".rs": "rust",
            ".cpp": "cpp",
            ".c": "c",
            ".cs": "csharp",
        }
        return lang_map.get(ext, "unknown")

    async def _get_file_diff(self, sha: str, file_path: str) -> str:
        """Get diff for file in commit"""
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(
                ["git", "show", sha, "--", file_path],
                cwd=self.repo_path,
                capture_output=True,
                text=True,
            )
        )
        return result.stdout

    async def _update_code_memory(self, commit: CommitInfo):
        """Update code memory with commit changes"""
        if not self.code_memory:
            return

        for file_path in commit.files_changed:
            full_path = self.repo_path / file_path
            if full_path.exists() and full_path.suffix in [".py", ".js", ".ts"]:
                try:
                    content = full_path.read_text(encoding="utf-8", errors="ignore")
                    language = self._detect_language(file_path)
                    analysis = self._analyzer.analyze_file(content, file_path)

                    for elem in analysis.elements:
                        await self.code_memory.add_code_element(
                            file_path=file_path,
                            content=elem.code,
                            language=language,
                            element_type=elem.type,
                            name=elem.name,
                            signature=elem.signature,
                            docstring=elem.docstring,
                            start_line=elem.start_line,
                            end_line=elem.end_line,
                            complexity=elem.complexity,
                            dependencies=elem.dependencies,
                            tags=elem.tags,
                            repo=str(self.repo_path),
                            commit=commit.sha,
                        )
                except Exception:
                    pass

    async def _detect_breaking_changes(self, commit: CommitInfo) -> list[BreakingChange]:
        """Detect breaking changes in commit"""
        breaking_changes = []

        for file_path in commit.files_changed:
            diff = await self._get_file_diff(commit.sha, file_path)

            # Check for function signature changes
            sig_changes = self._detect_signature_changes(diff)
            for change in sig_changes:
                breaking_changes.append(BreakingChange(
                    type="signature_changed",
                    severity="high",
                    file_path=file_path,
                    description=f"Function signature changed: {change['name']}",
                    old_signature=change.get("old", ""),
                    new_signature=change.get("new", ""),
                    suggested_migration=f"Update calls to {change['name']} with new signature",
                ))

            # Check for removed exports
            removed = self._detect_removed_exports(diff)
            for item in removed:
                breaking_changes.append(BreakingChange(
                    type="api_removed",
                    severity="critical",
                    file_path=file_path,
                    description=f"Exported {item['type']} removed: {item['name']}",
                    suggested_migration=f"Find alternative for {item['name']}",
                ))

        return breaking_changes

    def _detect_signature_changes(self, diff: str) -> list[dict]:
        """Detect function signature changes from diff"""
        changes = []
        lines = diff.split("\n")

        # Simplified: look for function definitions in diff
        for i, line in enumerate(lines):
            if line.startswith("+") and "def " in line and "(" in line:
                # Look for corresponding removal
                for j in range(max(0, i-5), min(len(lines), i+5)):
                    if lines[j].startswith("-") and "def " in lines[j] and "(" in lines[j]:
                        new_sig = line[1:].strip()
                        old_sig = lines[j][1:].strip()
                        if new_sig != old_sig:
                            # Extract function name
                            name_match = new_sig.split("def ")[1].split("(")[0] if "def " in new_sig else "unknown"
                            changes.append({
                                "name": name_match,
                                "old": old_sig,
                                "new": new_sig,
                            })
        return changes

    def _detect_removed_exports(self, diff: str) -> list[dict]:
        """Detect removed exports from diff"""
        removed = []
        for line in diff.split("\n"):
            if line.startswith("-") and ("export " in line or "__all__" in line):
                # Simplified detection
                removed.append({
                    "type": "export",
                    "name": line[1:].strip()[:50],
                })
        return removed

    async def _extract_patterns(self, commit: CommitInfo):
        """Extract code patterns from commit"""
        if not self.code_memory:
            return

        for file_path in commit.files_changed:
            full_path = self.repo_path / file_path
            if not full_path.exists():
                continue

            try:
                content = full_path.read_text(encoding="utf-8", errors="ignore")
                language = self._detect_language(file_path)
                analysis = self._analyzer.analyze_file(content, file_path)

                # Extract patterns
                patterns = self._analyzer.detect_patterns(content, file_path)
                for pattern in patterns:
                    pattern_id = hashlib.md5(
                        f"{pattern['pattern']}:{pattern.get('class', '')}:{pattern.get('function', '')}".encode()
                    ).hexdigest()[:12]

                    if pattern_id in self._patterns:
                        self._patterns[pattern_id].frequency += 1
                        self._patterns[pattern_id].last_seen = datetime.now()
                        self._patterns[pattern_id].confidence = min(1.0, self._patterns[pattern_id].confidence + 0.05)
                    else:
                        self._patterns[pattern_id] = Pattern(
                            id=pattern_id,
                            name=f"{pattern['pattern']}: {pattern.get('class', pattern.get('function', 'unknown'))}",
                            pattern_type=pattern["pattern"],
                            language=language,
                            code_template="",  # Could store example code
                            description=f"Detected {pattern['pattern']} pattern in {file_path}",
                            examples=[file_path],
                            confidence=pattern.get("confidence", 0.7),
                        )

            except Exception:
                pass

    # Pattern management

    def get_patterns(self, pattern_type: str = None) -> list[Pattern]:
        """Get learned patterns"""
        patterns = list(self._patterns.values())
        if pattern_type:
            patterns = [p for p in patterns if p.pattern_type == pattern_type]
        return sorted(patterns, key=lambda p: p.confidence, reverse=True)

    def get_breaking_changes(self, since: datetime = None) -> list[BreakingChange]:
        """Get detected breaking changes"""
        changes = self._breaking_changes
        if since:
            changes = [c for c in changes if c.timestamp >= since]
        return changes

    async def _save_patterns(self):
        """Save patterns to disk"""
        # Implementation would save to JSON file
        pass

    async def _load_patterns(self):
        """Load patterns from disk"""
        # Implementation would load from JSON file
        pass

    # Callbacks

    def on_commit(self, callback: Callable[[CommitInfo], Awaitable[None]]):
        """Register commit callback"""
        self._callbacks["commit"].append(callback)

    def on_breaking_change(self, callback: Callable[[BreakingChange], Awaitable[None]]):
        """Register breaking change callback"""
        self._callbacks["breaking_change"].append(callback)

    def on_pattern(self, callback: Callable[[Pattern], Awaitable[None]]):
        """Register pattern callback"""
        self._callbacks["pattern"].append(callback)

    async def _trigger_callbacks(self, event_type: str, data: Any):
        """Trigger callbacks for event"""
        for callback in self._callbacks.get(event_type, []):
            try:
                await callback(data)
            except Exception as e:
                print(f"Callback error: {e}")

    # GitHub integration

    async def sync_with_github(self, repo_full_name: str):
        """Sync with GitHub to get remote commits"""
        if not self.github_client:
            return

        try:
            commits = await self.github_client.get_commits(repo_full_name)
            # Process new commits
            for commit in commits:
                # Convert to CommitInfo and process
                pass
        except Exception as e:
            print(f"GitHub sync error: {e}")

    async def auto_changelog(self, since_tag: str = None) -> str:
        """Generate changelog from commits"""
        # Get commits since tag
        if since_tag:
            result = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: subprocess.run(
                    ["git", "log", f"{since_tag}..HEAD", "--pretty=format:- %s (%an)"],
                    cwd=self.repo_path,
                    capture_output=True,
                    text=True,
                )
            )
        else:
            result = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: subprocess.run(
                    ["git", "log", "--pretty=format:- %s (%an)", "-20"],
                    cwd=self.repo_path,
                    capture_output=True,
                    text=True,
                )
            )

        return result.stdout


# Convenience functions
async def start_git_watcher(
    repo_path: str = ".",
    interval: int = 60,
    github_token: str = None,
) -> GitWatcher:
    """Start git watcher"""
    github_client = None
    if github_token:
        from ..tools.github.client import GitHubAPIClient
        from ..tools.github.auth import GitHubAuth
        github_client = GitHubAPIClient(GitHubAuth.from_token(github_token))

    watcher = GitWatcher(repo_path, github_client)
    await watcher.initialize()
    await watcher.start_watching(interval)
    return watcher


async def analyze_repository_history(repo_path: str = ".", max_commits: int = 100) -> dict:
    """Analyze repository commit history"""
    watcher = GitWatcher(repo_path)
    await watcher.initialize()

    # Get recent commits
    result = await asyncio.get_event_loop().run_in_executor(
        None,
        lambda: subprocess.run(
            ["git", "log", f"-{max_commits}", "--pretty=format:%H|%s|%an|%ae|%at"],
            cwd=repo_path,
            capture_output=True,
            text=True,
        )
    )

    commits = []
    for line in result.stdout.strip().split("\n"):
        if not line:
            continue
        parts = line.split("|", 4)
        if len(parts) == 5:
            sha, message, author, email, timestamp = parts
            commits.append({
                "sha": sha,
                "message": message,
                "author": author,
                "email": email,
                "timestamp": datetime.fromtimestamp(int(timestamp)).isoformat(),
            })

    return {
        "total_commits": len(commits),
        "commits": commits,
        "patterns": [p.to_dict() for p in watcher.get_patterns()],
        "breaking_changes": [c.to_dict() for c in watcher.get_breaking_changes()],
    }