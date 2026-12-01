"""
JARVIS OMEGA - GitHub Webhook Handler
Handles GitHub webhook events for auto-sync and automation
"""

from __future__ import annotations

import asyncio
import json
import hmac
import hashlib
from typing import Optional, Any, Callable
from dataclasses import dataclass
from enum import Enum
try:
    from aiohttp import web
except ImportError:
    web = None  # type: ignore[assignment]

from .auth import GitHubAuth, AuthType, create_auth_from_env
from .client import GitHubAPIClient
from .models import (
    GitHubRepository,
    GitHubIssue,
    GitHubPullRequest,
    GitHubCommit,
    GitHubUser,
    IssueState,
    PRState,
)


class WebhookEvent(str, Enum):
    """GitHub webhook event types"""
    # Repository events
    REPOSITORY = "repository"
    REPOSITORY_DISPATCH = "repository_dispatch"

    # Issue events
    ISSUES = "issues"
    ISSUE_COMMENT = "issue_comment"

    # Pull Request events
    PULL_REQUEST = "pull_request"
    PULL_REQUEST_REVIEW = "pull_request_review"
    PULL_REQUEST_REVIEW_COMMENT = "pull_request_review_comment"
    PULL_REQUEST_REVIEW_THREAD = "pull_request_review_thread"

    # Push events
    PUSH = "push"
    CREATE = "create"
    DELETE = "delete"

    # Release events
    RELEASE = "release"

    # Workflow events
    WORKFLOW_RUN = "workflow_run"
    WORKFLOW_JOB = "workflow_job"
    CHECK_RUN = "check_run"
    CHECK_SUITE = "check_suite"

    # Other
    STAR = "star"
    FORK = "fork"
    WATCH = "watch"
    MEMBER = "member"
    TEAM = "team"
    ORGANIZATION = "organization"
    INSTALLATION = "installation"
    INSTALLATION_REPOSITORIES = "installation_repositories"
    REPOSITORY_IMPORT = "repository_import"
    PUBLIC = "public"
    PACKAGE = "package"
    PROJECT = "project"
    PROJECT_CARD = "project_card"
    PROJECT_COLUMN = "project_column"
    LABEL = "label"
    MILESTONE = "milestone"
    DEPLOYMENT = "deployment"
    DEPLOYMENT_STATUS = "deployment_status"
    PAGE_BUILD = "page_build"
    PING = "ping"


@dataclass
class WebhookPayload:
    """Parsed webhook payload"""
    event: WebhookEvent
    action: Optional[str]
    repository: Optional[GitHubRepository]
    sender: Optional[GitHubUser]
    installation: Optional[dict]
    issue: Optional[GitHubIssue] = None
    pull_request: Optional[GitHubPullRequest] = None
    commits: list[GitHubCommit] = None
    ref: Optional[str] = None
    ref_type: Optional[str] = None
    release: Optional[dict] = None
    workflow_run: Optional[dict] = None
    raw: dict = None


class GitHubWebhookHandler:
    """
    Handles GitHub webhook events.
    Supports signature verification and event routing.
    """

    def __init__(
        self,
        auth: Optional[GitHubAuth] = None,
        client: Optional[GitHubAPIClient] = None,
        secret: Optional[str] = None,
    ):
        self.auth = auth or create_auth_from_env()
        self.client = client
        self.secret = secret or self.auth.client_secret
        self._handlers: dict[WebhookEvent, list[Callable]] = {}
        self._global_handlers: list[Callable] = []

    def register_handler(
        self,
        event: WebhookEvent,
        handler: Callable[[WebhookPayload], Any],
    ):
        """Register a handler for a specific event"""
        if event not in self._handlers:
            self._handlers[event] = []
        self._handlers[event].append(handler)

    def register_global_handler(self, handler: Callable[[WebhookPayload], Any]):
        """Register a handler for all events"""
        self._global_handlers.append(handler)

    def verify_signature(self, payload: bytes, signature: str) -> bool:
        """Verify webhook signature"""
        if not self.secret:
            return False  # Fail closed when webhook secret is not configured

        expected = "sha256=" + hmac.new(
            self.secret.encode(),
            payload,
            hashlib.sha256
        ).hexdigest()

        return hmac.compare_digest(expected, signature)

    def parse_payload(self, event: str, payload: dict) -> WebhookPayload:
        """Parse raw webhook payload into structured data"""
        webhook_event = WebhookEvent(event) if event in [e.value for e in WebhookEvent] else WebhookEvent(event)
        action = payload.get("action")

        # Parse repository
        repo = None
        if "repository" in payload:
            repo = GitHubRepository.from_github(type("obj", (object,), payload["repository"])())

        # Parse sender
        sender = None
        if "sender" in payload:
            sender = GitHubUser.from_github(type("obj", (object,), payload["sender"])())

        # Parse issue
        issue = None
        if "issue" in payload:
            issue = GitHubIssue.from_github(
                type("obj", (object,), payload["issue"])(),
                repo,
            )

        # Parse pull request
        pull_request = None
        if "pull_request" in payload:
            pull_request = GitHubPullRequest.from_github(
                type("obj", (object,), payload["pull_request"])(),
                repo,
            )

        # Parse commits
        commits = []
        if "commits" in payload:
            for c in payload["commits"]:
                commits.append(GitHubCommit.from_github(
                    type("obj", (object,), c)()
                ))

        return WebhookPayload(
            event=webhook_event,
            action=action,
            repository=repo,
            sender=sender,
            installation=payload.get("installation"),
            issue=issue,
            pull_request=pull_request,
            commits=commits,
            ref=payload.get("ref"),
            ref_type=payload.get("ref_type"),
            release=payload.get("release"),
            workflow_run=payload.get("workflow_run"),
            raw=payload,
        )

    async def handle(self, event: str, payload: dict) -> list[Any]:
        """Handle a webhook event"""
        webhook_payload = self.parse_payload(event, payload)

        results = []

        # Call global handlers
        for handler in self._global_handlers:
            try:
                if asyncio.iscoroutinefunction(handler):
                    result = await handler(webhook_payload)
                else:
                    result = handler(webhook_payload)
                results.append(result)
            except Exception as e:
                results.append({"error": str(e), "handler": handler.__name__})

        # Call event-specific handlers
        handlers = self._handlers.get(webhook_payload.event, [])
        for handler in handlers:
            try:
                if asyncio.iscoroutinefunction(handler):
                    result = await handler(webhook_payload)
                else:
                    result = handler(webhook_payload)
                results.append(result)
            except Exception as e:
                results.append({"error": str(e), "handler": handler.__name__})

        return results

    # Aiohttp integration

    def create_webhook_app(self, path: str = "/webhook/github") -> web.Application:
        """Create aiohttp app with webhook endpoint"""
        app = web.Application()
        app.router.add_post(path, self._handle_request)
        app.router.add_get(path, self._handle_ping)
        return app

    async def _handle_request(self, request: web.Request) -> web.Response:
        """Handle incoming webhook request"""
        # Get headers
        signature = request.headers.get("X-Hub-Signature-256", "")
        event = request.headers.get("X-GitHub-Event", "")

        # Read payload
        payload_bytes = await request.read()

        # Verify signature
        if not self.verify_signature(payload_bytes, signature):
            return web.Response(status=401, text="Invalid signature")

        # Parse JSON
        try:
            payload = json.loads(payload_bytes)
        except json.JSONDecodeError:
            return web.Response(status=400, text="Invalid JSON")

        # Handle event
        try:
            await self.handle(event, payload)
        except Exception as e:
            return web.Response(status=500, text=f"Handler error: {str(e)}")

        return web.Response(status=200, text="OK")

    async def _handle_ping(self, request: web.Request) -> web.Response:
        """Handle ping/health check"""
        return web.Response(status=200, text="pong")


# Built-in handlers for common automation

async def auto_label_pr(handler: GitHubWebhookHandler, labels: list[str] = None):
    """Auto-label PRs based on files changed"""
    async def _handler(payload: WebhookPayload):
        if payload.event != WebhookEvent.PULL_REQUEST:
            return

        pr = payload.pull_request
        if not pr or not pr.repository:
            return

        if labels is None:
            return

        # Get PR files
        client = handler.client or GitHubAPIClient(handler.auth)
        files = await client.get_pr_files(pr.repository.full_name, pr.number)

        # Simple labeling logic
        file_paths = [f.filename for f in files]
        pr_labels = []

        for label in labels:
            if label == "frontend" and any(f.startswith(("src/", "frontend/", "ui/")) for f in file_paths):
                pr_labels.append(label)
            elif label == "backend" and any(f.startswith(("backend/", "api/", "server/")) for f in file_paths):
                pr_labels.append(label)
            elif label == "docs" and any(f.endswith((".md", ".rst", ".txt")) for f in file_paths):
                pr_labels.append(label)
            elif label == "test" and any("test" in f.lower() for f in file_paths):
                pr_labels.append(label)
            elif label == "config" and any(f.endswith((".yml", ".yaml", ".json", ".toml", ".ini")) for f in file_paths):
                pr_labels.append(label)

        if pr_labels:
            await client.update_issue(pr.repository.full_name, pr.number, labels=pr_labels)

    handler.register_handler(WebhookEvent.PULL_REQUEST, _handler)


async def auto_assign_reviewer(handler: GitHubWebhookHandler, reviewers: list[str]):
    """Auto-assign reviewers to PRs"""
    async def _handler(payload: WebhookPayload):
        if payload.event != WebhookEvent.PULL_REQUEST:
            return

        pr = payload.pull_request
        if not pr or pr.state != PRState.OPEN or pr.draft:
            return

        if pr.repository:
            client = handler.client or GitHubAPIClient(handler.auth)
            await client.update_issue(pr.repository.full_name, pr.number, assignees=reviewers)

    handler.register_handler(WebhookEvent.PULL_REQUEST, _handler)


async def close_stale_issues(handler: GitHubWebhookHandler, days: int = 30, label: str = "stale"):
    """Close stale issues (run periodically)"""
    from datetime import datetime, timedelta

    async def _handler(payload: WebhookPayload):
        # This would be called by a scheduler, not a webhook
        pass

    handler.register_global_handler(_handler)


async def sync_labels(handler: GitHubWebhookHandler, label_config: dict):
    """Sync repository labels to match config"""
    async def _handler(payload: WebhookPayload):
        if payload.event != WebhookEvent.REPOSITORY:
            return

        repo = payload.repository
        if not repo:
            return

        client = handler.client or GitHubAPIClient(handler.auth)
        # Would need to implement label sync via GitHub API
        # This is a placeholder

    handler.register_handler(WebhookEvent.REPOSITORY, _handler)


async def on_issue_opened(handler: GitHubWebhookHandler, callback: Callable):
    """Trigger when issue is opened"""
    async def _handler(payload: WebhookPayload):
        if payload.event == WebhookEvent.ISSUES and payload.action == "opened":
            await callback(payload.issue)

    handler.register_handler(WebhookEvent.ISSUES, _handler)


async def on_pr_merged(handler: GitHubWebhookHandler, callback: Callable):
    """Trigger when PR is merged"""
    async def _handler(payload: WebhookPayload):
        if payload.event == WebhookEvent.PULL_REQUEST and payload.action == "closed":
            pr = payload.pull_request
            if pr and pr.merged:
                await callback(pr)

    handler.register_handler(WebhookEvent.PULL_REQUEST, _handler)


async def on_push_to_main(handler: GitHubWebhookHandler, branch: str = "main", callback: Callable = None):
    """Trigger on push to specific branch"""
    async def _handler(payload: WebhookPayload):
        if payload.event == WebhookEvent.PUSH:
            ref = payload.ref or ""
            if ref == f"refs/heads/{branch}":
                if callback:
                    await callback(payload.commits, payload.repository)

    handler.register_handler(WebhookEvent.PUSH, _handler)


# Convenience function to create handler with common automations
def create_webhook_handler(
    auth: Optional[GitHubAuth] = None,
    secret: Optional[str] = None,
    auto_label_prs: bool = True,
    auto_assign: list[str] = None,
) -> GitHubWebhookHandler:
    """Create webhook handler with common automations"""
    handler = GitHubWebhookHandler(auth, secret=secret)

    if auto_label_prs:
        # This would be set up with actual client
        pass

    if auto_assign:
        pass

    return handler