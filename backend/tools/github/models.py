"""
JARVIS OMEGA - GitHub Models
Data models for GitHub API entities
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime
from enum import Enum


class IssueState(str, Enum):
    OPEN = "open"
    CLOSED = "closed"


class PRState(str, Enum):
    OPEN = "open"
    CLOSED = "closed"
    MERGED = "merged"


class MergeMethod(str, Enum):
    MERGE = "merge"
    SQUASH = "squash"
    REBASE = "rebase"


@dataclass
class GitHubUser:
    """GitHub user"""
    login: str
    id: int
    name: Optional[str] = None
    email: Optional[str] = None
    avatar_url: str = ""
    html_url: str = ""
    type: str = "User"

    @classmethod
    def from_github(cls, user) -> "GitHubUser":
        return cls(
            login=user.login,
            id=user.id,
            name=user.name,
            email=user.email,
            avatar_url=user.avatar_url,
            html_url=user.html_url,
            type=user.type,
        )


@dataclass
class GitHubRepository:
    """GitHub repository"""
    id: int
    name: str
    full_name: str
    owner: GitHubUser
    description: Optional[str] = None
    private: bool = False
    html_url: str = ""
    clone_url: str = ""
    ssh_url: str = ""
    default_branch: str = "main"
    language: Optional[str] = None
    stars: int = 0
    forks: int = 0
    open_issues: int = 0
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    pushed_at: Optional[datetime] = None

    @classmethod
    def from_github(cls, repo) -> "GitHubRepository":
        owner = GitHubUser.from_github(repo.owner) if repo.owner else None
        return cls(
            id=repo.id,
            name=repo.name,
            full_name=repo.full_name,
            owner=owner,
            description=repo.description,
            private=repo.private,
            html_url=repo.html_url,
            clone_url=repo.clone_url,
            ssh_url=repo.ssh_url,
            default_branch=repo.default_branch,
            language=repo.language,
            stars=repo.stargazers_count,
            forks=repo.forks_count,
            open_issues=repo.open_issues_count,
            created_at=repo.created_at,
            updated_at=repo.updated_at,
            pushed_at=repo.pushed_at,
        )


@dataclass
class GitHubIssue:
    """GitHub issue"""
    id: int
    number: int
    title: str
    body: Optional[str] = None
    state: IssueState = IssueState.OPEN
    user: Optional[GitHubUser] = None
    assignees: list[GitHubUser] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    milestone: Optional[str] = None
    comments: int = 0
    html_url: str = ""
    repository: Optional[GitHubRepository] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None

    @classmethod
    def from_github(cls, issue, repo: Optional[GitHubRepository] = None) -> "GitHubIssue":
        user = GitHubUser.from_github(issue.user) if issue.user else None
        assignees = [GitHubUser.from_github(a) for a in issue.assignees] if issue.assignees else []
        labels = [l.name for l in issue.labels] if issue.labels else []
        milestone = issue.milestone.title if issue.milestone else None

        return cls(
            id=issue.id,
            number=issue.number,
            title=issue.title,
            body=issue.body,
            state=IssueState(issue.state),
            user=user,
            assignees=assignees,
            labels=labels,
            milestone=milestone,
            comments=issue.comments,
            html_url=issue.html_url,
            repository=repo,
            created_at=issue.created_at,
            updated_at=issue.updated_at,
            closed_at=issue.closed_at,
        )


@dataclass
class GitHubPullRequest:
    """GitHub pull request"""
    id: int
    number: int
    title: str
    body: Optional[str] = None
    state: PRState = PRState.OPEN
    user: Optional[GitHubUser] = None
    head: Optional[GitHubBranch] = None
    base: Optional[GitHubBranch] = None
    draft: bool = False
    mergeable: Optional[bool] = None
    merged: bool = False
    mergeable_state: Optional[str] = None
    commits: int = 0
    additions: int = 0
    deletions: int = 0
    changed_files: int = 0
    html_url: str = ""
    diff_url: str = ""
    patch_url: str = ""
    repository: Optional[GitHubRepository] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    merged_at: Optional[datetime] = None

    @classmethod
    def from_github(cls, pr, repo: Optional[GitHubRepository] = None) -> "GitHubPullRequest":
        user = GitHubUser.from_github(pr.user) if pr.user else None
        head = GitHubBranch.from_github(pr.head) if pr.head else None
        base = GitHubBranch.from_github(pr.base) if pr.base else None

        return cls(
            id=pr.id,
            number=pr.number,
            title=pr.title,
            body=pr.body,
            state=PRState(pr.state) if pr.state != "merged" else PRState.MERGED,
            user=user,
            head=head,
            base=base,
            draft=pr.draft,
            mergeable=pr.mergeable,
            merged=pr.merged,
            mergeable_state=pr.mergeable_state,
            commits=pr.commits,
            additions=pr.additions,
            deletions=pr.deletions,
            changed_files=pr.changed_files,
            html_url=pr.html_url,
            diff_url=pr.diff_url,
            patch_url=pr.patch_url,
            repository=repo,
            created_at=pr.created_at,
            updated_at=pr.updated_at,
            closed_at=pr.closed_at,
            merged_at=pr.merged_at,
        )


@dataclass
class GitHubCommit:
    """GitHub commit"""
    sha: str
    message: str
    author: Optional[GitHubUser] = None
    committer: Optional[GitHubUser] = None
    parents: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    files: list["GitHubFile"] = field(default_factory=list)
    html_url: str = ""
    created_at: Optional[datetime] = None

    @classmethod
    def from_github(cls, commit) -> "GitHubCommit":
        author = GitHubUser.from_github(commit.author) if commit.author else None
        committer = GitHubUser.from_github(commit.committer) if commit.committer else None
        parents = [p.sha for p in commit.parents] if commit.parents else []

        return cls(
            sha=commit.sha,
            message=commit.commit.message,
            author=author,
            committer=committer,
            parents=parents,
            stats={
                "additions": commit.stats.additions if commit.stats else 0,
                "deletions": commit.stats.deletions if commit.stats else 0,
                "total": commit.stats.total if commit.stats else 0,
            },
            html_url=commit.html_url,
            created_at=commit.commit.author.date if commit.commit.author else None,
        )


@dataclass
class GitHubFile:
    """GitHub file in a commit/PR"""
    filename: str
    status: str  # added, modified, removed, renamed
    additions: int = 0
    deletions: int = 0
    changes: int = 0
    blob_url: str = ""
    raw_url: str = ""
    contents_url: str = ""
    patch: Optional[str] = None
    previous_filename: Optional[str] = None

    @classmethod
    def from_github(cls, file) -> "GitHubFile":
        return cls(
            filename=file.filename,
            status=file.status,
            additions=file.additions,
            deletions=file.deletions,
            changes=file.changes,
            blob_url=file.blob_url,
            raw_url=file.raw_url,
            contents_url=file.contents_url,
            patch=getattr(file, "patch", None),
            previous_filename=getattr(file, "previous_filename", None),
        )


@dataclass
class GitHubDiff:
    """GitHub diff/patch"""
    files: list[GitHubFile] = field(default_factory=list)
    total_additions: int = 0
    total_deletions: int = 0
    total_changes: int = 0

    def to_unified_diff(self) -> str:
        """Convert to unified diff format"""
        diffs = []
        for file in self.files:
            if file.patch:
                diffs.append(file.patch)
        return "\n".join(diffs)


@dataclass
class GitHubBranch:
    """GitHub branch"""
    name: str
    commit_sha: str
    protected: bool = False
    repository: Optional[GitHubRepository] = None

    @classmethod
    def from_github(cls, branch, repo: Optional[GitHubRepository] = None) -> "GitHubBranch":
        return cls(
            name=branch.name,
            commit_sha=branch.commit.sha,
            protected=getattr(branch, "protected", False),
            repository=repo,
        )


@dataclass
class GitHubRelease:
    """GitHub release"""
    id: int
    tag_name: str
    name: Optional[str] = None
    body: Optional[str] = None
    draft: bool = False
    prerelease: bool = False
    author: Optional[GitHubUser] = None
    assets: list[dict] = field(default_factory=list)
    html_url: str = ""
    created_at: Optional[datetime] = None
    published_at: Optional[datetime] = None


@dataclass
class GitHubWorkflowRun:
    """GitHub Actions workflow run"""
    id: int
    name: str
    head_branch: str
    head_sha: str
    status: str  # queued, in_progress, completed
    conclusion: Optional[str] = None  # success, failure, cancelled, etc.
    workflow_id: int = 0
    run_number: int = 0
    run_attempt: int = 1
    html_url: str = ""
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None