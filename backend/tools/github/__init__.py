"""
GitHub Tools Package
====================
GitHub integration tools for JARVIS-OMEGA.
"""

from backend.tools.github.client import GitHubClient
from backend.tools.github.tools import register_github_tools
from backend.tools.github.models import (
    GitHubIssue,
    GitHubPullRequest,
    GitHubCommit,
    GitHubRepository,
    GitHubFile,
)

__all__ = [
    "GitHubClient",
    "register_github_tools",
    "GitHubIssue",
    "GitHubPullRequest",
    "GitHubCommit",
    "GitHubRepository",
    "GitHubFile",
]