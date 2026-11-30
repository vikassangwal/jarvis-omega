#!/usr/bin/env python
"""
Push to GitHub
==============
Pushes the JARVIS-OMEGA implementation to the GitHub repository.
"""

import os
import sys
import subprocess
from pathlib import Path


def run_cmd(cmd: list, cwd: str = None) -> tuple[int, str, str]:
    """Run command and return (exit_code, stdout, stderr)"""
    try:
        result = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=120,
        )
        return result.returncode, result.stdout, result.stderr
    except subprocess.TimeoutExpired:
        return -1, "", "Command timed out"
    except Exception as e:
        return -1, "", str(e)


def main():
    """Push to GitHub"""
    repo_path = Path(__file__).parent
    print(f"📁 Working in: {repo_path}")

    # GitHub repo details
    repo_url = "https://github.com/vikassangwal/jarvis-omega"
    pat = os.getenv("GITHUB_TOKEN") or os.getenv("GITHUB_PAT") or ""

    # Authenticated URL
    if pat:
        auth_url = f"https://{pat}@github.com/vikassangwal/jarvis-omega"
    else:
        auth_url = repo_url

    print("🔧 Initializing git repository...")

    # Initialize git
    code, out, err = run_cmd(["git", "init"], cwd=repo_path)
    if code != 0 and "already exists" not in err:
        print(f"❌ git init failed: {err}")
        return 1
    print(f"   {out.strip()}")

    # Configure git
    run_cmd(["git", "config", "user.name", "JARVIS-OMEGA Bot"], cwd=repo_path)
    run_cmd(["git", "config", "user.email", "jarvis-omega@bot.local"], cwd=repo_path)

    # Add all files
    print("📦 Adding files...")
    code, out, err = run_cmd(["git", "add", "."], cwd=repo_path)
    if code != 0:
        print(f"❌ git add failed: {err}")
        return 1
    print(f"   Added files")

    # Check status
    code, out, err = run_cmd(["git", "status", "--short"], cwd=repo_path)
    print(f"   Files to commit: {len(out.strip().split(chr(10))) if out.strip() else 0}")

    # Commit
    print("💾 Committing...")
    commit_msg = "feat: Complete JARVIS-OMEGA Phase 1 & 2 implementation\n\n" \
                 "- Phase 1: LLM clients (Ollama/OpenAI/Anthropic), Docker sandbox, GitHub integration, 7 agents\n" \
                 "- Phase 2 Week 4: Code Memory (CODE_MEMORY tier) with semantic search via ChromaDB\n" \
                 "- Phase 2 Week 5: AST Analysis + Dependency Graphs (import/call/inheritance)\n" \
                 "- 30+ tools, FastAPI + WebSocket, CLI, Docker Compose, monitoring"

    code, out, err = run_cmd(["git", "commit", "-m", commit_msg], cwd=repo_path)
    if code != 0:
        if "nothing to commit" in err:
            print("   Nothing to commit")
        else:
            print(f"❌ git commit failed: {err}")
            return 1
    print(f"   {out.strip()}")

    # Add remote
    print("🔗 Adding remote...")
    code, out, err = run_cmd(["git", "remote", "add", "origin", auth_url], cwd=repo_path)
    if code != 0 and "already exists" not in err:
        print(f"❌ git remote add failed: {err}")
        return 1

    # Push
    print("🚀 Pushing to GitHub...")
    code, out, err = run_cmd(["git", "push", "-u", "origin", "main"], cwd=repo_path)
    if code != 0:
        # Try master branch
        print("   Trying master branch...")
        code, out, err = run_cmd(["git", "push", "-u", "origin", "master"], cwd=repo_path)
        if code != 0:
            print(f"❌ git push failed: {err}")
            return 1

    print(f"   {out.strip()}")
    print("\n✅ Successfully pushed to GitHub!")
    print(f"   Repository: {repo_url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())