"""
GitHub Tools
============
Tool registry integration for GitHub operations.
"""

from typing import Optional, List
from backend.tools.base import Tool, ToolResult, register_tool, get_tool_registry
from backend.tools.github.client import get_github_client, GitHubClient


class GitHubGetIssueTool(Tool):
    """Get GitHub issue"""

    def __init__(self):
        super().__init__()
        self.name = "github_get_issue"
        self.description = "Get a GitHub issue by number"

    async def execute(self, repo: str, issue_number: int, _context: Any = None) -> ToolResult:
        try:
            client = get_github_client()
            issue = client.get_issue(repo, issue_number)
            return ToolResult.success_result({
                "number": issue.number,
                "title": issue.title,
                "body": issue.body,
                "state": issue.state,
                "labels": issue.labels,
                "assignees": issue.assignees,
                "url": issue.url,
                "created_at": issue.created_at.isoformat(),
                "updated_at": issue.updated_at.isoformat(),
            })
        except Exception as e:
            return ToolResult.error_result(f"Failed to get issue: {e}")


class GitHubListIssuesTool(Tool):
    """List GitHub issues"""

    def __init__(self):
        super().__init__()
        self.name = "github_list_issues"
        self.description = "List GitHub issues with filters"

    async def execute(
        self,
        repo: str,
        state: str = "open",
        labels: Optional[List[str]] = None,
        assignee: Optional[str] = None,
        limit: int = 30,
        _context: Any = None
    ) -> ToolResult:
        try:
            client = get_github_client()
            issues = client.list_issues(repo, state, labels, assignee, limit)
            return ToolResult.success_result([
                {
                    "number": i.number,
                    "title": i.title,
                    "state": i.state,
                    "labels": i.labels,
                    "assignees": i.assignees,
                    "url": i.url,
                }
                for i in issues
            ])
        except Exception as e:
            return ToolResult.error_result(f"Failed to list issues: {e}")


class GitHubCreateIssueTool(Tool):
    """Create GitHub issue"""

    def __init__(self):
        super().__init__()
        self.name = "github_create_issue"
        self.description = "Create a new GitHub issue"

    async def execute(
        self,
        repo: str,
        title: str,
        body: str = "",
        labels: Optional[List[str]] = None,
        assignees: Optional[List[str]] = None,
        _context: Any = None
    ) -> ToolResult:
        try:
            client = get_github_client()
            issue = client.create_issue(repo, title, body, labels, assignees)
            return ToolResult.success_result({
                "number": issue.number,
                "title": issue.title,
                "url": issue.url,
            })
        except Exception as e:
            return ToolResult.error_result(f"Failed to create issue: {e}")


class GitHubGetPRTool(Tool):
    """Get GitHub pull request"""

    def __init__(self):
        super().__init__()
        self.name = "github_get_pr"
        self.description = "Get a GitHub pull request by number"

    async def execute(self, repo: str, pr_number: int, _context: Any = None) -> ToolResult:
        try:
            client = get_github_client()
            pr = client.get_pull_request(repo, pr_number)
            return ToolResult.success_result({
                "number": pr.number,
                "title": pr.title,
                "body": pr.body,
                "state": pr.state,
                "head_branch": pr.head_branch,
                "base_branch": pr.base_branch,
                "draft": pr.draft,
                "url": pr.url,
                "files_changed": pr.files_changed,
                "additions": pr.additions,
                "deletions": pr.deletions,
            })
        except Exception as e:
            return ToolResult.error_result(f"Failed to get PR: {e}")


class GitHubCreatePRTool(Tool):
    """Create GitHub pull request"""

    def __init__(self):
        super().__init__()
        self.name = "github_create_pr"
        self.description = "Create a new GitHub pull request"

    async def execute(
        self,
        repo: str,
        title: str,
        body: str,
        head: str,
        base: str,
        draft: bool = False,
        _context: Any = None
    ) -> ToolResult:
        try:
            client = get_github_client()
            pr = client.create_pull_request(repo, title, body, head, base, draft)
            return ToolResult.success_result({
                "number": pr.number,
                "title": pr.title,
                "url": pr.url,
            })
        except Exception as e:
            return ToolResult.error_result(f"Failed to create PR: {e}")


class GitHubGetFileTool(Tool):
    """Get file from GitHub repository"""

    def __init__(self):
        super().__init__()
        self.name = "github_get_file"
        self.description = "Get file content from GitHub repository"

    async def execute(self, repo: str, path: str, ref: Optional[str] = None, _context: Any = None) -> ToolResult:
        try:
            client = get_github_client()
            file = client.get_file(repo, path, ref)
            return ToolResult.success_result({
                "path": file.path,
                "content": file.content,
                "sha": file.sha,
                "size": file.size,
            })
        except Exception as e:
            return ToolResult.error_result(f"Failed to get file: {e}")


class GitHubCreateFileTool(Tool):
    """Create file in GitHub repository"""

    def __init__(self):
        super().__init__()
        self.name = "github_create_file"
        self.description = "Create or update file in GitHub repository"

    async def execute(
        self,
        repo: str,
        path: str,
        content: str,
        message: str,
        branch: Optional[str] = None,
        _context: Any = None
    ) -> ToolResult:
        try:
            client = get_github_client()
            result = client.create_file(repo, path, content, message, branch)
            return ToolResult.success_result(result)
        except Exception as e:
            return ToolResult.error_result(f"Failed to create file: {e}")


class GitHubUpdateFileTool(Tool):
    """Update file in GitHub repository"""

    def __init__(self):
        super().__init__()
        self.name = "github_update_file"
        self.description = "Update existing file in GitHub repository"

    async def execute(
        self,
        repo: str,
        path: str,
        content: str,
        message: str,
        sha: str,
        branch: Optional[str] = None,
        _context: Any = None
    ) -> ToolResult:
        try:
            client = get_github_client()
            result = client.update_file(repo, path, content, message, sha, branch)
            return ToolResult.success_result(result)
        except Exception as e:
            return ToolResult.error_result(f"Failed to update file: {e}")


class GitHubGetDiffTool(Tool):
    """Get diff between branches/commits"""

    def __init__(self):
        super().__init__()
        self.name = "github_get_diff"
        self.description = "Get diff between two branches or commits"

    async def execute(self, repo: str, base: str, head: str, _context: Any = None) -> ToolResult:
        try:
            client = get_github_client()
            diff = client.get_diff(repo, base, head)
            return ToolResult.success_result({"diff": diff})
        except Exception as e:
            return ToolResult.error_result(f"Failed to get diff: {e}")


class GitHubListBranchesTool(Tool):
    """List repository branches"""

    def __init__(self):
        super().__init__()
        self.name = "github_list_branches"
        self.description = "List branches in a GitHub repository"

    async def execute(self, repo: str, limit: int = 100, _context: Any = None) -> ToolResult:
        try:
            client = get_github_client()
            branches = client.list_branches(repo, limit)
            return ToolResult.success_result(branches)
        except Exception as e:
            return ToolResult.error_result(f"Failed to list branches: {e}")


class GitHubCreateBranchTool(Tool):
    """Create new branch"""

    def __init__(self):
        super().__init__()
        self.name = "github_create_branch"
        self.description = "Create a new branch in GitHub repository"

    async def execute(self, repo: str, branch_name: str, from_branch: str, _context: Any = None) -> ToolResult:
        try:
            client = get_github_client()
            result = client.create_branch(repo, branch_name, from_branch)
            return ToolResult.success_result(result)
        except Exception as e:
            return ToolResult.error_result(f"Failed to create branch: {e}")


class GitHubGetRepoTool(Tool):
    """Get repository info"""

    def __init__(self):
        super().__init__()
        self.name = "github_get_repo"
        self.description = "Get GitHub repository information"

    async def execute(self, repo: str, _context: Any = None) -> ToolResult:
        try:
            client = get_github_client()
            repo_info = client.get_repository(repo)
            return ToolResult.success_result({
                "name": repo_info.name,
                "full_name": repo_info.full_name,
                "description": repo_info.description,
                "private": repo_info.private,
                "html_url": repo_info.html_url,
                "clone_url": repo_info.clone_url,
                "default_branch": repo_info.default_branch,
                "stars": repo_info.stars,
                "forks": repo_info.forks,
                "language": repo_info.language,
            })
        except Exception as e:
            return ToolResult.error_result(f"Failed to get repo: {e}")


class GitHubListReposTool(Tool):
    """List repositories"""

    def __init__(self):
        super().__init__()
        self.name = "github_list_repos"
        self.description = "List repositories for user or organization"

    async def execute(self, org: Optional[str] = None, _context: Any = None) -> ToolResult:
        try:
            client = get_github_client()
            repos = client.list_repositories(org)
            return ToolResult.success_result([
                {
                    "name": r.name,
                    "full_name": r.full_name,
                    "description": r.description,
                    "private": r.private,
                    "html_url": r.html_url,
                    "language": r.language,
                    "stars": r.stars,
                }
                for r in repos
            ])
        except Exception as e:
            return ToolResult.error_result(f"Failed to list repos: {e}")


class GitHubCommitAndPushTool(Tool):
    """Commit and push changes via git"""

    def __init__(self):
        super().__init__()
        self.name = "github_commit_and_push"
        self.description = "Commit changes and push to GitHub (requires local repo)"

    async def execute(
        self,
        repo_path: str,
        message: str,
        branch: Optional[str] = None,
        remote: str = "origin",
        _context: Any = None
    ) -> ToolResult:
        try:
            client = get_github_client()

            # Get status
            status = await client.git_status(repo_path)

            # Commit
            commit_result = await client.git_commit(repo_path, message)

            # Push
            push_result = await client.git_push(repo_path, remote, branch)

            return ToolResult.success_result({
                "status": status,
                "commit": commit_result,
                "push": push_result,
            })
        except Exception as e:
            return ToolResult.error_result(f"Failed to commit and push: {e}")


class GitHubGetDiffLocalTool(Tool):
    """Get local git diff"""

    def __init__(self):
        super().__init__()
        self.name = "github_get_diff_local"
        self.description = "Get git diff from local repository"

    async def execute(self, repo_path: str, staged: bool = False, _context: Any = None) -> ToolResult:
        try:
            client = get_github_client()
            diff = await client.git_diff(repo_path, staged)
            return ToolResult.success_result({"diff": diff})
        except Exception as e:
            return ToolResult.error_result(f"Failed to get local diff: {e}")


def register_github_tools():
    """Register all GitHub tools"""
    registry = get_tool_registry()

    tools = [
        GitHubGetIssueTool(),
        GitHubListIssuesTool(),
        GitHubCreateIssueTool(),
        GitHubGetPRTool(),
        GitHubCreatePRTool(),
        GitHubGetFileTool(),
        GitHubCreateFileTool(),
        GitHubUpdateFileTool(),
        GitHubGetDiffTool(),
        GitHubListBranchesTool(),
        GitHubCreateBranchTool(),
        GitHubGetRepoTool(),
        GitHubListReposTool(),
        GitHubCommitAndPushTool(),
        GitHubGetDiffLocalTool(),
    ]

    for tool in tools:
        registry.register(tool, category="github")