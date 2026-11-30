"""
GitHub API Client
=================
Wrapper around PyGithub for GitHub operations.
"""

import os
import base64
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
from datetime import datetime

try:
    from github import Github, GithubIntegration, Auth
    from github.Repository import Repository
    from github.Issue import Issue
    from github.PullRequest import PullRequest
    from github.Commit import Commit
    from github.ContentFile import ContentFile
    PYGITHUB_AVAILABLE = True
except ImportError:
    PYGITHUB_AVAILABLE = False
    Github = None
    GithubIntegration = None
    Auth = None

from backend.config import get_github_config


@dataclass
class GitHubIssue:
    """GitHub Issue representation"""
    number: int
    title: str
    body: str
    state: str
    labels: List[str]
    assignees: List[str]
    created_at: datetime
    updated_at: datetime
    url: str
    repository: str


@dataclass
class GitHubPullRequest:
    """GitHub Pull Request representation"""
    number: int
    title: str
    body: str
    state: str
    head_branch: str
    base_branch: str
    draft: bool
    created_at: datetime
    updated_at: datetime
    url: str
    repository: str
    files_changed: int
    additions: int
    deletions: int


@dataclass
class GitHubCommit:
    """GitHub Commit representation"""
    sha: str
    message: str
    author: str
    date: datetime
    url: str
    files: List[Dict[str, Any]]


@dataclass
class GitHubRepository:
    """GitHub Repository representation"""
    name: str
    full_name: str
    description: str
    private: bool
    html_url: str
    clone_url: str
    default_branch: str
    stars: int
    forks: int
    language: str
    updated_at: datetime


@dataclass
class GitHubFile:
    """GitHub File representation"""
    path: str
    content: str
    sha: str
    size: int
    encoding: str = "utf-8"


class GitHubClient:
    """GitHub API client wrapper"""

    def __init__(
        self,
        token: Optional[str] = None,
        app_id: Optional[str] = None,
        app_private_key: Optional[str] = None,
    ):
        if not PYGITHUB_AVAILABLE:
            raise ImportError("PyGithub not installed. Run: pip install pygithub")

        self.config = get_github_config()
        self.token = token or self.config.token
        self.app_id = app_id or self.config.app_id
        self.app_private_key = app_private_key or self.config.app_private_key

        self._client: Optional[Github] = None
        self._installation_client: Optional[Github] = None

    def _get_client(self) -> Github:
        """Get or create GitHub client"""
        if self._client is None:
            if self.token:
                auth = Auth.Token(self.token)
                self._client = Github(auth=auth)
            elif self.app_id and self.app_private_key:
                auth = Auth.AppAuth(self.app_id, self.app_private_key)
                self._client = GithubIntegration(auth=auth)
            else:
                # Try environment
                env_token = os.getenv("GITHUB_TOKEN")
                if env_token:
                    auth = Auth.Token(env_token)
                    self._client = Github(auth=auth)
                else:
                    raise ValueError("No GitHub authentication configured")

        return self._client

    def _get_repo(self, repo_name: str) -> Repository:
        """Get repository by name (owner/repo)"""
        client = self._get_client()
        return client.get_repo(repo_name)

    # Repository operations
    def get_repository(self, repo_name: str) -> GitHubRepository:
        """Get repository info"""
        repo = self._get_repo(repo_name)
        return GitHubRepository(
            name=repo.name,
            full_name=repo.full_name,
            description=repo.description or "",
            private=repo.private,
            html_url=repo.html_url,
            clone_url=repo.clone_url,
            default_branch=repo.default_branch,
            stars=repo.stargazers_count,
            forks=repo.forks_count,
            language=repo.language or "",
            updated_at=repo.updated_at,
        )

    def list_repositories(self, org: Optional[str] = None) -> List[GitHubRepository]:
        """List repositories for user or organization"""
        client = self._get_client()
        if org:
            org_obj = client.get_organization(org)
            repos = org_obj.get_repos()
        else:
            repos = client.get_user().get_repos()

        return [
            GitHubRepository(
                name=r.name,
                full_name=r.full_name,
                description=r.description or "",
                private=r.private,
                html_url=r.html_url,
                clone_url=r.clone_url,
                default_branch=r.default_branch,
                stars=r.stargazers_count,
                forks=r.forks_count,
                language=r.language or "",
                updated_at=r.updated_at,
            )
            for r in repos
        ]

    # Issue operations
    def get_issue(self, repo_name: str, issue_number: int) -> GitHubIssue:
        """Get issue by number"""
        repo = self._get_repo(repo_name)
        issue = repo.get_issue(issue_number)
        return self._issue_to_model(issue, repo_name)

    def list_issues(
        self,
        repo_name: str,
        state: str = "open",
        labels: Optional[List[str]] = None,
        assignee: Optional[str] = None,
        limit: int = 30,
    ) -> List[GitHubIssue]:
        """List issues"""
        repo = self._get_repo(repo_name)
        issues = repo.get_issues(state=state, labels=labels, assignee=assignee)
        return [self._issue_to_model(i, repo_name) for i in list(issues)[:limit]]

    def create_issue(
        self,
        repo_name: str,
        title: str,
        body: str = "",
        labels: Optional[List[str]] = None,
        assignees: Optional[List[str]] = None,
    ) -> GitHubIssue:
        """Create new issue"""
        repo = self._get_repo(repo_name)
        issue = repo.create_issue(
            title=title,
            body=body,
            labels=labels or [],
            assignees=assignees or [],
        )
        return self._issue_to_model(issue, repo_name)

    def update_issue(
        self,
        repo_name: str,
        issue_number: int,
        title: Optional[str] = None,
        body: Optional[str] = None,
        state: Optional[str] = None,
        labels: Optional[List[str]] = None,
    ) -> GitHubIssue:
        """Update issue"""
        repo = self._get_repo(repo_name)
        issue = repo.get_issue(issue_number)

        if title is not None:
            issue.edit(title=title)
        if body is not None:
            issue.edit(body=body)
        if state is not None:
            issue.edit(state=state)
        if labels is not None:
            issue.edit(labels=labels)

        return self._issue_to_model(issue, repo_name)

    def comment_issue(self, repo_name: str, issue_number: int, body: str) -> Dict[str, Any]:
        """Comment on issue"""
        repo = self._get_repo(repo_name)
        issue = repo.get_issue(issue_number)
        comment = issue.create_comment(body)
        return {
            "id": comment.id,
            "body": comment.body,
            "created_at": comment.created_at,
            "author": comment.user.login,
        }

    # Pull Request operations
    def get_pull_request(self, repo_name: str, pr_number: int) -> GitHubPullRequest:
        """Get pull request by number"""
        repo = self._get_repo(repo_name)
        pr = repo.get_pull(pr_number)
        return self._pr_to_model(pr, repo_name)

    def list_pull_requests(
        self,
        repo_name: str,
        state: str = "open",
        head: Optional[str] = None,
        base: Optional[str] = None,
        limit: int = 30,
    ) -> List[GitHubPullRequest]:
        """List pull requests"""
        repo = self._get_repo(repo_name)
        prs = repo.get_pulls(state=state, head=head, base=base)
        return [self._pr_to_model(pr, repo_name) for pr in list(prs)[:limit]]

    def create_pull_request(
        self,
        repo_name: str,
        title: str,
        body: str,
        head: str,
        base: str,
        draft: bool = False,
    ) -> GitHubPullRequest:
        """Create pull request"""
        repo = self._get_repo(repo_name)
        pr = repo.create_pull(
            title=title,
            body=body,
            head=head,
            base=base,
            draft=draft,
        )
        return self._pr_to_model(pr, repo_name)

    def update_pull_request(
        self,
        repo_name: str,
        pr_number: int,
        title: Optional[str] = None,
        body: Optional[str] = None,
        state: Optional[str] = None,
        base: Optional[str] = None,
    ) -> GitHubPullRequest:
        """Update pull request"""
        repo = self._get_repo(repo_name)
        pr = repo.get_pull(pr_number)

        if title is not None or body is not None or state is not None:
            pr.edit(title=title, body=body, state=state)
        if base is not None:
            pr.edit(base=base)

        return self._pr_to_model(pr, repo_name)

    def merge_pull_request(
        self,
        repo_name: str,
        pr_number: int,
        commit_title: Optional[str] = None,
        commit_message: Optional[str] = None,
        merge_method: str = "merge",
    ) -> Dict[str, Any]:
        """Merge pull request"""
        repo = self._get_repo(repo_name)
        pr = repo.get_pull(pr_number)
        result = pr.merge(
            commit_title=commit_title,
            commit_message=commit_message,
            merge_method=merge_method,
        )
        return {
            "merged": result.merged,
            "sha": result.sha,
            "message": result.message,
        }

    # File operations
    def get_file(self, repo_name: str, path: str, ref: Optional[str] = None) -> GitHubFile:
        """Get file content"""
        repo = self._get_repo(repo_name)
        content = repo.get_contents(path, ref=ref)
        if isinstance(content, list):
            raise ValueError(f"Path {path} is a directory")

        decoded = base64.b64decode(content.content).decode("utf-8")
        return GitHubFile(
            path=content.path,
            content=decoded,
            sha=content.sha,
            size=content.size,
        )

    def get_directory(self, repo_name: str, path: str = "", ref: Optional[str] = None) -> List[GitHubFile]:
        """Get directory contents"""
        repo = self._get_repo(repo_name)
        contents = repo.get_contents(path, ref=ref)
        if not isinstance(contents, list):
            contents = [contents]

        files = []
        for item in contents:
            if item.type == "file":
                decoded = base64.b64decode(item.content).decode("utf-8") if item.content else ""
                files.append(GitHubFile(
                    path=item.path,
                    content=decoded,
                    sha=item.sha,
                    size=item.size,
                ))
            else:
                files.append(GitHubFile(
                    path=item.path,
                    content="",
                    sha=item.sha,
                    size=0,
                ))
        return files

    def create_file(
        self,
        repo_name: str,
        path: str,
        content: str,
        message: str,
        branch: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create or update file"""
        repo = self._get_repo(repo_name)
        result = repo.create_file(
            path=path,
            message=message,
            content=content,
            branch=branch,
        )
        return {
            "commit": result["commit"].sha,
            "content": {"path": result["content"].path, "sha": result["content"].sha},
        }

    def update_file(
        self,
        repo_name: str,
        path: str,
        content: str,
        message: str,
        sha: str,
        branch: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Update existing file"""
        repo = self._get_repo(repo_name)
        result = repo.update_file(
            path=path,
            message=message,
            content=content,
            sha=sha,
            branch=branch,
        )
        return {
            "commit": result["commit"].sha,
            "content": {"path": result["content"].path, "sha": result["content"].sha},
        }

    def delete_file(
        self,
        repo_name: str,
        path: str,
        message: str,
        sha: str,
        branch: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Delete file"""
        repo = self._get_repo(repo_name)
        result = repo.delete_file(
            path=path,
            message=message,
            sha=sha,
            branch=branch,
        )
        return {"commit": result["commit"].sha}

    # Commit operations
    def get_commits(
        self,
        repo_name: str,
        sha: Optional[str] = None,
        path: Optional[str] = None,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
        limit: int = 30,
    ) -> List[GitHubCommit]:
        """Get commits"""
        repo = self._get_repo(repo_name)
        commits = repo.get_commits(sha=sha, path=path, since=since, until=until)
        return [self._commit_to_model(c) for c in list(commits)[:limit]]

    def get_diff(self, repo_name: str, base: str, head: str) -> str:
        """Get diff between two branches/commits"""
        repo = self._get_repo(repo_name)
        comparison = repo.compare(base, head)
        return self._format_diff(comparison)

    # Branch operations
    def list_branches(self, repo_name: str, limit: int = 100) -> List[Dict[str, Any]]:
        """List branches"""
        repo = self._get_repo(repo_name)
        branches = repo.get_branches()
        return [
            {
                "name": b.name,
                "commit": b.commit.sha,
                "protected": b.protected,
            }
            for b in list(branches)[:limit]
        ]

    def create_branch(self, repo_name: str, branch_name: str, from_branch: str) -> Dict[str, Any]:
        """Create new branch"""
        repo = self._get_repo(repo_name)
        source = repo.get_branch(from_branch)
        ref = repo.create_git_ref(f"refs/heads/{branch_name}", source.commit.sha)
        return {"ref": ref.ref, "sha": ref.object.sha}

    # Git operations (using shell via sandbox)
    async def git_clone(self, repo_url: str, target_dir: str) -> str:
        """Clone repository (requires sandbox)"""
        from backend.sandbox import get_sandbox
        sandbox = get_sandbox()
        result = await sandbox.execute("shell", f"git clone {repo_url} {target_dir}")
        return result.output

    async def git_status(self, repo_path: str) -> str:
        """Get git status"""
        from backend.sandbox import get_sandbox
        sandbox = get_sandbox()
        result = await sandbox.execute("shell", f"cd {repo_path} && git status")
        return result.output

    async def git_diff(self, repo_path: str, staged: bool = False) -> str:
        """Get git diff"""
        from backend.sandbox import get_sandbox
        sandbox = get_sandbox()
        cmd = f"cd {repo_path} && git diff"
        if staged:
            cmd += " --staged"
        result = await sandbox.execute("shell", cmd)
        return result.output

    async def git_commit(self, repo_path: str, message: str, add_all: bool = True) -> str:
        """Commit changes"""
        from backend.sandbox import get_sandbox
        sandbox = get_sandbox()
        cmd = f"cd {repo_path} && "
        if add_all:
            cmd += "git add -A && "
        cmd += f'git commit -m "{message}"'
        result = await sandbox.execute("shell", cmd)
        return result.output

    async def git_push(self, repo_path: str, remote: str = "origin", branch: Optional[str] = None) -> str:
        """Push changes"""
        from backend.sandbox import get_sandbox
        sandbox = get_sandbox()
        cmd = f"cd {repo_path} && git push {remote}"
        if branch:
            cmd += f" {branch}"
        result = await sandbox.execute("shell", cmd)
        return result.output

    # Helper methods
    def _issue_to_model(self, issue: Issue, repo_name: str) -> GitHubIssue:
        return GitHubIssue(
            number=issue.number,
            title=issue.title,
            body=issue.body or "",
            state=issue.state,
            labels=[l.name for l in issue.labels],
            assignees=[a.login for a in issue.assignees] if issue.assignees else [],
            created_at=issue.created_at,
            updated_at=issue.updated_at,
            url=issue.html_url,
            repository=repo_name,
        )

    def _pr_to_model(self, pr: PullRequest, repo_name: str) -> GitHubPullRequest:
        return GitHubPullRequest(
            number=pr.number,
            title=pr.title,
            body=pr.body or "",
            state=pr.state,
            head_branch=pr.head.ref,
            base_branch=pr.base.ref,
            draft=pr.draft,
            created_at=pr.created_at,
            updated_at=pr.updated_at,
            url=pr.html_url,
            repository=repo_name,
            files_changed=pr.changed_files,
            additions=pr.additions,
            deletions=pr.deletions,
        )

    def _commit_to_model(self, commit: Commit) -> GitHubCommit:
        files = []
        for f in commit.files:
            files.append({
                "filename": f.filename,
                "status": f.status,
                "additions": f.additions,
                "deletions": f.deletions,
                "changes": f.changes,
                "patch": f.patch,
            })
        return GitHubCommit(
            sha=commit.sha,
            message=commit.commit.message,
            author=commit.commit.author.name,
            date=commit.commit.author.date,
            url=commit.html_url,
            files=files,
        )

    def _format_diff(self, comparison) -> str:
        """Format comparison as diff"""
        lines = []
        for file in comparison.files:
            lines.append(f"diff --git a/{file.filename} b/{file.filename}")
            lines.append(f"--- a/{file.filename}")
            lines.append(f"+++ b/{file.filename}")
            if file.patch:
                lines.append(file.patch)
        return "\n".join(lines)

    def close(self):
        """Close client"""
        if self._client:
            self._client.close()
            self._client = None


# Global client instance
_client: Optional[GitHubClient] = None


def get_github_client() -> GitHubClient:
    """Get global GitHub client"""
    global _client
    if _client is None:
        _client = GitHubClient()
    return _client