"""
JARVIS OMEGA - GitHub Tools Registration
ToolRegistry integration for GitHub operations
"""

from typing import Any, Optional

from .client import GitHubAPIClient, get_github_client
from .models import (
    GitHubRepository,
    GitHubIssue,
    GitHubPullRequest,
    GitHubCommit,
    GitHubFile,
    GitHubBranch,
    GitHubDiff,
    GitHubWorkflowRun,
    IssueState,
    PRState,
    MergeMethod,
)


# Global client
_github_client: Optional[GitHubAPIClient] = None


def get_client() -> GitHubAPIClient:
    """Get global GitHub client"""
    global _github_client
    if _github_client is None:
        _github_client = get_github_client()
    return _github_client


# Repository tools

async def github_repo_get(full_name: str) -> Optional[GitHubRepository]:
    """Get repository by full name (owner/repo)"""
    client = get_client()
    return await client.get_repo(full_name)


async def github_repo_list(
    username: Optional[str] = None,
    org: Optional[str] = None,
    type: str = "all",
    sort: str = "updated",
) -> list[GitHubRepository]:
    """List repositories"""
    client = get_client()
    return await client.list_repos(username, org, type, sort)


async def github_repo_create(
    name: str,
    description: str = "",
    private: bool = False,
    auto_init: bool = True,
    org: Optional[str] = None,
) -> Optional[GitHubRepository]:
    """Create a new repository"""
    client = get_client()
    return await client.create_repo(name, description, private, auto_init, org)


async def github_repo_fork(full_name: str, org: Optional[str] = None) -> Optional[GitHubRepository]:
    """Fork a repository"""
    client = get_client()
    return await client.fork_repo(full_name, org)


# Issue tools

async def github_issue_get(full_name: str, number: int) -> Optional[GitHubIssue]:
    """Get issue by number"""
    client = get_client()
    return await client.get_issue(full_name, number)


async def github_issue_list(
    full_name: str,
    state: str = "open",
    labels: Optional[list[str]] = None,
    assignee: Optional[str] = None,
    sort: str = "created",
    direction: str = "desc",
) -> list[GitHubIssue]:
    """List issues"""
    client = get_client()
    return await client.list_issues(full_name, IssueState(state), labels, assignee, sort, direction)


async def github_issue_create(
    full_name: str,
    title: str,
    body: str = "",
    assignees: Optional[list[str]] = None,
    labels: Optional[list[str]] = None,
    milestone: Optional[int] = None,
) -> Optional[GitHubIssue]:
    """Create an issue"""
    client = get_client()
    return await client.create_issue(full_name, title, body, assignees, labels, milestone)


async def github_issue_update(
    full_name: str,
    number: int,
    title: Optional[str] = None,
    body: Optional[str] = None,
    state: Optional[str] = None,
    assignees: Optional[list[str]] = None,
    labels: Optional[list[str]] = None,
) -> Optional[GitHubIssue]:
    """Update an issue"""
    client = get_client()
    return await client.update_issue(full_name, number, title, body, IssueState(state) if state else None, assignees, labels)


async def github_issue_comment(
    full_name: str,
    number: int,
    body: str,
) -> Optional[dict]:
    """Add comment to issue"""
    client = get_client()
    return await client.comment_issue(full_name, number, body)


async def github_issue_close(full_name: str, number: int) -> Optional[GitHubIssue]:
    """Close an issue"""
    client = get_client()
    return await client.update_issue(full_name, number, state=IssueState.CLOSED)


async def github_issue_reopen(full_name: str, number: int) -> Optional[GitHubIssue]:
    """Reopen an issue"""
    client = get_client()
    return await client.update_issue(full_name, number, state=IssueState.OPEN)


# Pull Request tools

async def github_pr_get(full_name: str, number: int) -> Optional[GitHubPullRequest]:
    """Get pull request by number"""
    client = get_client()
    return await client.get_pr(full_name, number)


async def github_pr_list(
    full_name: str,
    state: str = "open",
    head: Optional[str] = None,
    base: Optional[str] = None,
    sort: str = "created",
    direction: str = "desc",
) -> list[GitHubPullRequest]:
    """List pull requests"""
    client = get_client()
    return await client.list_prs(full_name, PRState(state), head, base, sort, direction)


async def github_pr_create(
    full_name: str,
    title: str,
    head: str,
    base: str,
    body: str = "",
    draft: bool = False,
) -> Optional[GitHubPullRequest]:
    """Create a pull request"""
    client = get_client()
    return await client.create_pr(full_name, title, head, base, body, draft)


async def github_pr_update(
    full_name: str,
    number: int,
    title: Optional[str] = None,
    body: Optional[str] = None,
    state: Optional[str] = None,
    base: Optional[str] = None,
) -> Optional[GitHubPullRequest]:
    """Update a pull request"""
    client = get_client()
    return await client.update_pr(full_name, number, title, body, PRState(state) if state else None, base)


async def github_pr_merge(
    full_name: str,
    number: int,
    commit_title: str = "",
    commit_message: str = "",
    method: str = "merge",
) -> Optional[dict]:
    """Merge a pull request"""
    client = get_client()
    return await client.merge_pr(full_name, number, commit_title, commit_message, MergeMethod(method))


async def github_pr_files(full_name: str, number: int) -> list[GitHubFile]:
    """Get files changed in PR"""
    client = get_client()
    return await client.get_pr_files(full_name, number)


async def github_pr_diff(full_name: str, number: int) -> Optional[GitHubDiff]:
    """Get PR diff"""
    client = get_client()
    return await client.get_pr_diff(full_name, number)


async def github_pr_close(full_name: str, number: int) -> Optional[GitHubPullRequest]:
    """Close a pull request"""
    client = get_client()
    return await client.update_pr(full_name, number, state=PRState.CLOSED)


async def github_pr_reopen(full_name: str, number: int) -> Optional[GitHubPullRequest]:
    """Reopen a pull request"""
    client = get_client()
    return await client.update_pr(full_name, number, state=PRState.OPEN)


async def github_pr_ready_for_review(full_name: str, number: int) -> Optional[GitHubPullRequest]:
    """Mark draft PR as ready for review"""
    client = get_client()
    return await client.update_pr(full_name, number, state=PRState.OPEN)


# Git/Commit tools

async def github_commit_list(
    full_name: str,
    sha: Optional[str] = None,
    path: Optional[str] = None,
    since: Optional[str] = None,
    until: Optional[str] = None,
    author: Optional[str] = None,
) -> list[GitHubCommit]:
    """Get commits"""
    client = get_client()
    return await client.get_commits(full_name, sha, path, since, until, author)


async def github_commit_get(full_name: str, sha: str) -> Optional[GitHubCommit]:
    """Get a specific commit"""
    client = get_client()
    commits = await client.get_commits(full_name, sha=sha)
    return commits[0] if commits else None


# Branch tools

async def github_branch_get(full_name: str, branch_name: str) -> Optional[GitHubBranch]:
    """Get branch"""
    client = get_client()
    return await client.get_branch(full_name, branch_name)


async def github_branch_list(full_name: str) -> list[GitHubBranch]:
    """List branches"""
    client = get_client()
    return await client.list_branches(full_name)


async def github_branch_create(
    full_name: str,
    branch_name: str,
    from_branch: str = "main",
) -> Optional[GitHubBranch]:
    """Create a new branch"""
    client = get_client()
    return await client.create_branch(full_name, branch_name, from_branch)


async def github_branch_delete(full_name: str, branch_name: str) -> bool:
    """Delete a branch"""
    client = get_client()
    return await client.delete_branch(full_name, branch_name)


# File tools

async def github_file_get(
    full_name: str,
    path: str,
    ref: Optional[str] = None,
) -> Optional[GitHubFile]:
    """Get file content"""
    client = get_client()
    return await client.get_file(full_name, path, ref)


async def github_file_create(
    full_name: str,
    path: str,
    content: str,
    message: str,
    branch: Optional[str] = None,
) -> Optional[dict]:
    """Create a file"""
    client = get_client()
    return await client.create_file(full_name, path, content, message, branch)


async def github_file_update(
    full_name: str,
    path: str,
    content: str,
    message: str,
    sha: str,
    branch: Optional[str] = None,
) -> Optional[dict]:
    """Update a file"""
    client = get_client()
    return await client.update_file(full_name, path, content, message, sha, branch)


async def github_file_delete(
    full_name: str,
    path: str,
    message: str,
    sha: str,
    branch: Optional[str] = None,
) -> Optional[dict]:
    """Delete a file"""
    client = get_client()
    return await client.delete_file(full_name, path, message, sha, branch)


# Workflow/CI tools

async def github_workflow_runs(
    full_name: str,
    workflow_id: Optional[int] = None,
    status: Optional[str] = None,
) -> list[GitHubWorkflowRun]:
    """Get workflow runs"""
    client = get_client()
    return await client.get_workflow_runs(full_name, workflow_id, status)


async def github_workflow_trigger(
    full_name: str,
    workflow_id: int,
    ref: str,
    inputs: Optional[dict] = None,
) -> bool:
    """Trigger a workflow"""
    client = get_client()
    return await client.trigger_workflow(full_name, workflow_id, ref, inputs)


# User tools

async def github_user_get(username: Optional[str] = None) -> Optional[dict]:
    """Get user info"""
    client = get_client()
    user = await client.get_user(username)
    if user:
        return {
            "login": user.login,
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "avatar_url": user.avatar_url,
            "html_url": user.html_url,
        }
    return None


# High-level workflow tools

async def github_issue_to_pr(
    full_name: str,
    issue_number: int,
    title: Optional[str] = None,
    body: Optional[str] = None,
    base_branch: str = "main",
    new_branch: Optional[str] = None,
) -> Optional[GitHubPullRequest]:
    """
    Create PR from issue (Issue → PR pipeline).
    Creates branch, commits fix, opens PR referencing issue.
    """
    client = get_client()

    # Get issue
    issue = await client.get_issue(full_name, issue_number)
    if not issue:
        return None

    # Create branch name
    branch_name = new_branch or f"fix/issue-{issue_number}-{issue.title.lower().replace(' ', '-')[:30]}"

    # Create branch from base
    branch = await client.create_branch(full_name, branch_name, base_branch)
    if not branch:
        return None

    # Create PR
    pr_title = title or f"Fix #{issue_number}: {issue.title}"
    pr_body = body or f"Fixes #{issue_number}\n\n{issue.body or ''}"

    pr = await client.create_pr(full_name, pr_title, branch_name, base_branch, pr_body)
    return pr


async def github_sync_fork(full_name: str, upstream: str, branch: str = "main") -> bool:
    """Sync fork with upstream"""
    # This would require more complex git operations
    # Placeholder for now
    return False


def register_github_tools(tool_registry):
    """Register all GitHub tools with the ToolRegistry"""
    tools = [
        # Repository tools
        ("github_repo_get", github_repo_get, "Get repository by full name (owner/repo)"),
        ("github_repo_list", github_repo_list, "List repositories for user/org"),
        ("github_repo_create", github_repo_create, "Create a new repository"),
        ("github_repo_fork", github_repo_fork, "Fork a repository"),

        # Issue tools
        ("github_issue_get", github_issue_get, "Get issue by number"),
        ("github_issue_list", github_issue_list, "List issues with filters"),
        ("github_issue_create", github_issue_create, "Create a new issue"),
        ("github_issue_update", github_issue_update, "Update an issue"),
        ("github_issue_comment", github_issue_comment, "Add comment to issue"),
        ("github_issue_close", github_issue_close, "Close an issue"),
        ("github_issue_reopen", github_issue_reopen, "Reopen an issue"),

        # Pull Request tools
        ("github_pr_get", github_pr_get, "Get pull request by number"),
        ("github_pr_list", github_pr_list, "List pull requests with filters"),
        ("github_pr_create", github_pr_create, "Create a pull request"),
        ("github_pr_update", github_pr_update, "Update a pull request"),
        ("github_pr_merge", github_pr_merge, "Merge a pull request"),
        ("github_pr_files", github_pr_files, "Get files changed in PR"),
        ("github_pr_diff", github_pr_diff, "Get PR diff"),
        ("github_pr_close", github_pr_close, "Close a pull request"),
        ("github_pr_reopen", github_pr_reopen, "Reopen a pull request"),
        ("github_pr_ready_for_review", github_pr_ready_for_review, "Mark draft PR as ready for review"),

        # Git/Commit tools
        ("github_commit_list", github_commit_list, "List commits with filters"),
        ("github_commit_get", github_commit_get, "Get a specific commit"),

        # Branch tools
        ("github_branch_get", github_branch_get, "Get branch info"),
        ("github_branch_list", github_branch_list, "List all branches"),
        ("github_branch_create", github_branch_create, "Create a new branch"),
        ("github_branch_delete", github_branch_delete, "Delete a branch"),

        # File tools
        ("github_file_get", github_file_get, "Get file content"),
        ("github_file_create", github_file_create, "Create a file"),
        ("github_file_update", github_file_update, "Update a file"),
        ("github_file_delete", github_file_delete, "Delete a file"),

        # Workflow/CI tools
        ("github_workflow_runs", github_workflow_runs, "Get workflow runs"),
        ("github_workflow_trigger", github_workflow_trigger, "Trigger a workflow"),

        # User tools
        ("github_user_get", github_user_get, "Get user info"),

        # High-level workflow
        ("github_issue_to_pr", github_issue_to_pr, "Create PR from issue (Issue→PR pipeline)"),
        ("github_sync_fork", github_sync_fork, "Sync fork with upstream"),
    ]

    from tools.tool_registry import ToolMetadata

    for name, func, description in tools:
        tool_registry.register(
            name,
            func,
            ToolMetadata(name=name, description=description, category="github"),
        )

    return tools