"""
JARVIS OMEGA - GitHub Integration Package
Complete GitHub API integration with tools for issues, PRs, repos, and webhooks
"""

from .client import GitHubAPIClient
from .auth import GitHubAuth, AuthType
from .tools import register_github_tools
from .models import (
    GitHubIssue,
    GitHubPullRequest,
    GitHubCommit,
    GitHubRepository,
    GitHubUser,
    GitHubFile,
    GitHubDiff,
    GitHubBranch,
)
from .webhook import GitHubWebhookHandler, WebhookEvent

__all__ = [
    "GitHubAPIClient",
    "GitHubAuth",
    "AuthType",
    "register_github_tools",
    "GitHubIssue",
    "GitHubPullRequest",
    "GitHubCommit",
    "GitHubRepository",
    "GitHubUser",
    "GitHubFile",
    "GitHubDiff",
    "GitHubBranch",
    "GitHubWebhookHandler",
    "WebhookEvent",
]