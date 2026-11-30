"""
GitHub Models
=============
Data models for GitHub integration.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional, List, Dict, Any


@dataclass
class GitHubIssue:
    """GitHub Issue"""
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
    """GitHub Pull Request"""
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
    """GitHub Commit"""
    sha: str
    message: str
    author: str
    date: datetime
    url: str
    files: List[Dict[str, Any]]


@dataclass
class GitHubRepository:
    """GitHub Repository"""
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
    """GitHub File"""
    path: str
    content: str
    sha: str
    size: int
    encoding: str = "utf-8"


@dataclass
class GitHubWebhookEvent:
    """GitHub Webhook Event"""
    event_type: str
    action: str
    repository: str
    payload: Dict[str, Any]
    timestamp: datetime
    delivery_id: str


@dataclass
class GitHubWorkflowRun:
    """GitHub Actions Workflow Run"""
    id: int
    name: str
    status: str
    conclusion: Optional[str]
    head_branch: str
    head_sha: str
    run_number: int
    event: str
    created_at: datetime
    updated_at: datetime
    url: str


@dataclass
class GitHubCheckRun:
    """GitHub Check Run"""
    id: int
    name: str
    status: str
    conclusion: Optional[str]
    head_sha: str
    started_at: datetime
    completed_at: Optional[datetime]
    url: str
    output: Optional[Dict[str, Any]]