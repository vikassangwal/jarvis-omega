"""
JARVIS OMEGA - GitHub API Client
PyGithub wrapper with async support and tool integration
"""

import os
import asyncio
from typing import Optional, Any
try:
    from github import Github, GithubIntegration, Auth
    from github.Repository import Repository
    from github.Issue import Issue
    from github.PullRequest import PullRequest
    from github.Commit import Commit
    from github.Branch import Branch
    from github.ContentFile import ContentFile
    GITHUB_AVAILABLE = True
except ImportError:
    GITHUB_AVAILABLE = False
    Github = GithubIntegration = Auth = Any  # type: ignore[assignment,misc]
    Repository = Issue = PullRequest = Commit = Branch = ContentFile = Any  # type: ignore[assignment,misc]

from .auth import GitHubAuth, AuthType, create_auth_from_env
from .models import (
    GitHubRepository,
    GitHubIssue,
    GitHubPullRequest,
    GitHubCommit,
    GitHubFile,
    GitHubBranch,
    GitHubUser,
    GitHubDiff,
    GitHubRelease,
    GitHubWorkflowRun,
    IssueState,
    PRState,
    MergeMethod,
)


class GitHubAPIClient:
    """Async GitHub API client"""

    def __init__(self, auth: Optional[GitHubAuth] = None):
        self.auth = auth or create_auth_from_env()
        self._client: Optional[Github] = None
        self._integration: Optional[GithubIntegration] = None
        self._installation_token: Optional[str] = None

    async def _get_client(self) -> Github:
        """Get or create PyGithub client"""
        if self._client is None:
            token = self.auth.get_github_token()
            if token:
                self._client = Github(auth=Auth.Token(token))
            else:
                self._client = Github()  # Anonymous (rate limited)
        return self._client

    async def _get_integration_client(self) -> Github:
        """Get client for GitHub App installation"""
        if self.auth.type != AuthType.APP:
            return await self._get_client()

        if self._installation_token is None:
            # Generate installation token
            integration = GithubIntegration(
                self.auth.app_id,
                self.auth.private_key,
            )
            self._installation_token = integration.get_access_token(
                int(self.auth.installation_id)
            ).token

        return Github(auth=Auth.Token(self._installation_token))

    async def close(self):
        """Close client connections"""
        if self._client:
            self._client.close()
            self._client = None

    # Repository operations

    async def get_repo(self, full_name: str) -> Optional[GitHubRepository]:
        """Get repository by full name (owner/repo)"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            return GitHubRepository.from_github(repo)
        except Exception:
            return None

    async def list_repos(
        self,
        username: Optional[str] = None,
        org: Optional[str] = None,
        type: str = "all",
        sort: str = "updated",
    ) -> list[GitHubRepository]:
        """List repositories"""
        client = await self._get_integration_client()
        try:
            if org:
                org_obj = await asyncio.get_event_loop().run_in_executor(
                    None, client.get_organization, org
                )
                repos = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: list(org_obj.get_repos(type=type, sort=sort))
                )
            elif username:
                user = await asyncio.get_event_loop().run_in_executor(
                    None, client.get_user, username
                )
                repos = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: list(user.get_repos(type=type, sort=sort))
                )
            else:
                user = await asyncio.get_event_loop().run_in_executor(
                    None, client.get_user
                )
                repos = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: list(user.get_repos(type=type, sort=sort))
                )

            return [GitHubRepository.from_github(r) for r in repos]
        except Exception:
            return []

    async def create_repo(
        self,
        name: str,
        description: str = "",
        private: bool = False,
        auto_init: bool = True,
        org: Optional[str] = None,
    ) -> Optional[GitHubRepository]:
        """Create a new repository"""
        client = await self._get_integration_client()
        try:
            if org:
                org_obj = await asyncio.get_event_loop().run_in_executor(
                    None, client.get_organization, org
                )
                repo = await asyncio.get_event_loop().run_in_executor(
                    None,
                    org_obj.create_repo,
                    name,
                    description,
                    private,
                    auto_init,
                )
            else:
                user = await asyncio.get_event_loop().run_in_executor(
                    None, client.get_user
                )
                repo = await asyncio.get_event_loop().run_in_executor(
                    None,
                    user.create_repo,
                    name,
                    description,
                    private,
                    auto_init,
                )
            return GitHubRepository.from_github(repo)
        except Exception:
            return None

    async def fork_repo(self, full_name: str, org: Optional[str] = None) -> Optional[GitHubRepository]:
        """Fork a repository"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            if org:
                org_obj = await asyncio.get_event_loop().run_in_executor(
                    None, client.get_organization, org
                )
                fork = await asyncio.get_event_loop().run_in_executor(
                    None, repo.create_fork, org_obj
                )
            else:
                fork = await asyncio.get_event_loop().run_in_executor(
                    None, repo.create_fork
                )
            return GitHubRepository.from_github(fork)
        except Exception:
            return None

    # Issue operations

    async def get_issue(self, full_name: str, number: int) -> Optional[GitHubIssue]:
        """Get issue by number"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            issue = await asyncio.get_event_loop().run_in_executor(
                None, repo.get_issue, number
            )
            return GitHubIssue.from_github(issue, GitHubRepository.from_github(repo))
        except Exception:
            return None

    async def list_issues(
        self,
        full_name: str,
        state: IssueState = IssueState.OPEN,
        labels: Optional[list[str]] = None,
        assignee: Optional[str] = None,
        sort: str = "created",
        direction: str = "desc",
    ) -> list[GitHubIssue]:
        """List issues"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            issues = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: list(repo.get_issues(
                    state=state.value,
                    labels=labels,
                    assignee=assignee,
                    sort=sort,
                    direction=direction,
                ))
            )
            repo_model = GitHubRepository.from_github(repo)
            return [GitHubIssue.from_github(i, repo_model) for i in issues]
        except Exception:
            return []

    async def create_issue(
        self,
        full_name: str,
        title: str,
        body: str = "",
        assignees: Optional[list[str]] = None,
        labels: Optional[list[str]] = None,
        milestone: Optional[int] = None,
    ) -> Optional[GitHubIssue]:
        """Create an issue"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            issue = await asyncio.get_event_loop().run_in_executor(
                None,
                repo.create_issue,
                title,
                body,
                assignees,
                labels,
                milestone,
            )
            return GitHubIssue.from_github(issue, GitHubRepository.from_github(repo))
        except Exception:
            return None

    async def update_issue(
        self,
        full_name: str,
        number: int,
        title: Optional[str] = None,
        body: Optional[str] = None,
        state: Optional[IssueState] = None,
        assignees: Optional[list[str]] = None,
        labels: Optional[list[str]] = None,
    ) -> Optional[GitHubIssue]:
        """Update an issue"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            issue = await asyncio.get_event_loop().run_in_executor(
                None, repo.get_issue, number
            )

            if title is not None:
                issue.edit(title=title)
            if body is not None:
                issue.edit(body=body)
            if state is not None:
                issue.edit(state=state.value)
            if assignees is not None:
                issue.edit(assignees=assignees)
            if labels is not None:
                issue.edit(labels=labels)

            updated = await asyncio.get_event_loop().run_in_executor(
                None, repo.get_issue, number
            )
            return GitHubIssue.from_github(updated, GitHubRepository.from_github(repo))
        except Exception:
            return None

    async def comment_issue(
        self,
        full_name: str,
        number: int,
        body: str,
    ) -> Optional[dict]:
        """Add comment to issue"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            issue = await asyncio.get_event_loop().run_in_executor(
                None, repo.get_issue, number
            )
            comment = await asyncio.get_event_loop().run_in_executor(
                None, issue.create_comment, body
            )
            return {
                "id": comment.id,
                "body": comment.body,
                "user": GitHubUser.from_github(comment.user),
                "created_at": comment.created_at,
            }
        except Exception:
            return None

    # Pull Request operations

    async def get_pr(self, full_name: str, number: int) -> Optional[GitHubPullRequest]:
        """Get pull request by number"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            pr = await asyncio.get_event_loop().run_in_executor(
                None, repo.get_pull, number
            )
            return GitHubPullRequest.from_github(pr, GitHubRepository.from_github(repo))
        except Exception:
            return None

    async def list_prs(
        self,
        full_name: str,
        state: PRState = PRState.OPEN,
        head: Optional[str] = None,
        base: Optional[str] = None,
        sort: str = "created",
        direction: str = "desc",
    ) -> list[GitHubPullRequest]:
        """List pull requests"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            prs = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: list(repo.get_pulls(
                    state=state.value,
                    head=head,
                    base=base,
                    sort=sort,
                    direction=direction,
                ))
            )
            repo_model = GitHubRepository.from_github(repo)
            return [GitHubPullRequest.from_github(pr, repo_model) for pr in prs]
        except Exception:
            return []

    async def create_pr(
        self,
        full_name: str,
        title: str,
        head: str,
        base: str,
        body: str = "",
        draft: bool = False,
    ) -> Optional[GitHubPullRequest]:
        """Create a pull request"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            pr = await asyncio.get_event_loop().run_in_executor(
                None,
                repo.create_pull,
                title,
                body,
                head,
                base,
                draft,
            )
            return GitHubPullRequest.from_github(pr, GitHubRepository.from_github(repo))
        except Exception:
            return None

    async def update_pr(
        self,
        full_name: str,
        number: int,
        title: Optional[str] = None,
        body: Optional[str] = None,
        state: Optional[PRState] = None,
        base: Optional[str] = None,
    ) -> Optional[GitHubPullRequest]:
        """Update a pull request"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            pr = await asyncio.get_event_loop().run_in_executor(
                None, repo.get_pull, number
            )

            if title is not None:
                pr.edit(title=title)
            if body is not None:
                pr.edit(body=body)
            if state is not None:
                if state == PRState.CLOSED:
                    pr.edit(state="closed")
                elif state == PRState.OPEN:
                    pr.edit(state="open")
            if base is not None:
                pr.edit(base=base)

            updated = await asyncio.get_event_loop().run_in_executor(
                None, repo.get_pull, number
            )
            return GitHubPullRequest.from_github(updated, GitHubRepository.from_github(repo))
        except Exception:
            return None

    async def merge_pr(
        self,
        full_name: str,
        number: int,
        commit_title: str = "",
        commit_message: str = "",
        method: MergeMethod = MergeMethod.MERGE,
    ) -> Optional[dict]:
        """Merge a pull request"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            pr = await asyncio.get_event_loop().run_in_executor(
                None, repo.get_pull, number
            )
            result = await asyncio.get_event_loop().run_in_executor(
                None,
                pr.merge,
                commit_title,
                commit_message,
                method.value,
            )
            return {
                "merged": result.merged,
                "sha": result.sha,
                "message": result.message,
            }
        except Exception:
            return None

    async def get_pr_files(self, full_name: str, number: int) -> list[GitHubFile]:
        """Get files changed in PR"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            pr = await asyncio.get_event_loop().run_in_executor(
                None, repo.get_pull, number
            )
            files = await asyncio.get_event_loop().run_in_executor(
                None, lambda: list(pr.get_files())
            )
            return [GitHubFile.from_github(f) for f in files]
        except Exception:
            return []

    async def get_pr_diff(self, full_name: str, number: int) -> Optional[GitHubDiff]:
        """Get PR diff"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            pr = await asyncio.get_event_loop().run_in_executor(
                None, repo.get_pull, number
            )
            files = await asyncio.get_event_loop().run_in_executor(
                None, lambda: list(pr.get_files())
            )
            diff = GitHubDiff()
            for f in files:
                file_model = GitHubFile.from_github(f)
                diff.files.append(file_model)
                diff.total_additions += file_model.additions
                diff.total_deletions += file_model.deletions
                diff.total_changes += file_model.changes
            return diff
        except Exception:
            return None

    # Git operations

    async def get_commits(
        self,
        full_name: str,
        sha: Optional[str] = None,
        path: Optional[str] = None,
        since: Optional[str] = None,
        until: Optional[str] = None,
        author: Optional[str] = None,
    ) -> list[GitHubCommit]:
        """Get commits"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            commits = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: list(repo.get_commits(
                    sha=sha,
                    path=path,
                    since=since,
                    until=until,
                    author=author,
                ))
            )
            return [GitHubCommit.from_github(c) for c in commits]
        except Exception:
            return []

    async def get_branch(self, full_name: str, branch_name: str) -> Optional[GitHubBranch]:
        """Get branch"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            branch = await asyncio.get_event_loop().run_in_executor(
                None, repo.get_branch, branch_name
            )
            return GitHubBranch.from_github(branch, GitHubRepository.from_github(repo))
        except Exception:
            return None

    async def list_branches(self, full_name: str) -> list[GitHubBranch]:
        """List branches"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            branches = await asyncio.get_event_loop().run_in_executor(
                None, lambda: list(repo.get_branches())
            )
            repo_model = GitHubRepository.from_github(repo)
            return [GitHubBranch.from_github(b, repo_model) for b in branches]
        except Exception:
            return []

    async def create_branch(
        self,
        full_name: str,
        branch_name: str,
        from_branch: str = "main",
    ) -> Optional[GitHubBranch]:
        """Create a new branch"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            source = await asyncio.get_event_loop().run_in_executor(
                None, repo.get_branch, from_branch
            )
            new_branch = await asyncio.get_event_loop().run_in_executor(
                None,
                repo.create_git_ref,
                f"refs/heads/{branch_name}",
                source.commit.sha,
            )
            return GitHubBranch.from_github(new_branch, GitHubRepository.from_github(repo))
        except Exception:
            return None

    async def delete_branch(self, full_name: str, branch_name: str) -> bool:
        """Delete a branch"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            ref = await asyncio.get_event_loop().run_in_executor(
                None, repo.get_git_ref, f"heads/{branch_name}"
            )
            await asyncio.get_event_loop().run_in_executor(None, ref.delete)
            return True
        except Exception:
            return False

    # File operations

    async def get_file(
        self,
        full_name: str,
        path: str,
        ref: Optional[str] = None,
    ) -> Optional[GitHubFile]:
        """Get file content"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            content = await asyncio.get_event_loop().run_in_executor(
                None, repo.get_contents, path, ref
            )
            if isinstance(content, list):
                content = content[0]
            return GitHubFile(
                filename=content.path,
                status="",
                additions=0,
                deletions=0,
                changes=0,
                blob_url=content.html_url,
                raw_url=content.download_url,
                contents_url=content.url,
            )
        except Exception:
            return None

    async def create_file(
        self,
        full_name: str,
        path: str,
        content: str,
        message: str,
        branch: Optional[str] = None,
    ) -> Optional[dict]:
        """Create a file"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            result = await asyncio.get_event_loop().run_in_executor(
                None,
                repo.create_file,
                path,
                message,
                content,
                branch,
            )
            return {
                "commit": result["commit"].sha,
                "content": result["content"].path,
            }
        except Exception:
            return None

    async def update_file(
        self,
        full_name: str,
        path: str,
        content: str,
        message: str,
        sha: str,
        branch: Optional[str] = None,
    ) -> Optional[dict]:
        """Update a file"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            result = await asyncio.get_event_loop().run_in_executor(
                None,
                repo.update_file,
                path,
                message,
                content,
                sha,
                branch,
            )
            return {
                "commit": result["commit"].sha,
                "content": result["content"].path,
            }
        except Exception:
            return None

    async def delete_file(
        self,
        full_name: str,
        path: str,
        message: str,
        sha: str,
        branch: Optional[str] = None,
    ) -> Optional[dict]:
        """Delete a file"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            result = await asyncio.get_event_loop().run_in_executor(
                None,
                repo.delete_file,
                path,
                message,
                sha,
                branch,
            )
            return {"commit": result["commit"].sha}
        except Exception:
            return None

    # Workflow/Action operations

    async def get_workflow_runs(
        self,
        full_name: str,
        workflow_id: Optional[int] = None,
        status: Optional[str] = None,
    ) -> list[GitHubWorkflowRun]:
        """Get workflow runs"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            if workflow_id:
                workflow = await asyncio.get_event_loop().run_in_executor(
                    None, repo.get_workflow, workflow_id
                )
                runs = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: list(workflow.get_runs(status=status))
                )
            else:
                runs = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: list(repo.get_workflow_runs(status=status))
                )
            return [
                GitHubWorkflowRun(
                    id=r.id,
                    name=r.name,
                    head_branch=r.head_branch,
                    head_sha=r.head_sha,
                    status=r.status,
                    conclusion=r.conclusion,
                    workflow_id=r.workflow_id,
                    run_number=r.run_number,
                    run_attempt=r.run_attempt,
                    html_url=r.html_url,
                    created_at=r.created_at,
                    updated_at=r.updated_at,
                )
                for r in runs
            ]
        except Exception:
            return []

    async def trigger_workflow(
        self,
        full_name: str,
        workflow_id: int,
        ref: str,
        inputs: Optional[dict] = None,
    ) -> bool:
        """Trigger a workflow"""
        client = await self._get_integration_client()
        try:
            repo = await asyncio.get_event_loop().run_in_executor(
                None, client.get_repo, full_name
            )
            workflow = await asyncio.get_event_loop().run_in_executor(
                None, repo.get_workflow, workflow_id
            )
            await asyncio.get_event_loop().run_in_executor(
                None, workflow.create_dispatch, ref, inputs
            )
            return True
        except Exception:
            return False

    # User operations

    async def get_user(self, username: Optional[str] = None) -> Optional[GitHubUser]:
        """Get user"""
        client = await self._get_integration_client()
        try:
            if username:
                user = await asyncio.get_event_loop().run_in_executor(
                    None, client.get_user, username
                )
            else:
                user = await asyncio.get_event_loop().run_in_executor(
                    None, client.get_user
                )
            return GitHubUser.from_github(user)
        except Exception:
            return None


# Global client instance
_github_client: Optional[GitHubAPIClient] = None


def get_github_client(auth: Optional[GitHubAuth] = None) -> GitHubAPIClient:
    """Get or create global GitHub client"""
    global _github_client
    if _github_client is None:
        _github_client = GitHubAPIClient(auth)
    return _github_client