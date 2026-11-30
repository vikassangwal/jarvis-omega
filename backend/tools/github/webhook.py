"""
GitHub Webhook Handler
======================
Handle GitHub webhook events for auto-sync.
"""

import hmac
import hashlib
import json
from typing import Callable, Dict, Any, Optional
from dataclasses import dataclass
from datetime import datetime

from fastapi import Request, HTTPException, Header
from backend.tools.github.client import get_github_client
from backend.tools.github.models import GitHubWebhookEvent


@dataclass
class WebhookHandler:
    """Handle GitHub webhook events"""

    secret: str
    handlers: Dict[str, Callable] = None

    def __post_init__(self):
        if self.handlers is None:
            self.handlers = {}

    def verify_signature(self, payload: bytes, signature: str) -> bool:
        """Verify webhook signature"""
        if not self.secret:
            return True  # Skip verification if no secret

        expected = hmac.new(
            self.secret.encode(),
            payload,
            hashlib.sha256
        ).hexdigest()

        return hmac.compare_digest(f"sha256={expected}", signature)

    def register(self, event_type: str, handler: Callable):
        """Register event handler"""
        self.handlers[event_type] = handler

    async def handle(self, request: Request, x_hub_signature_256: str = Header(None)) -> Dict[str, Any]:
        """Handle incoming webhook"""
        payload = await request.body()

        # Verify signature
        if not self.verify_signature(payload, x_hub_signature_256 or ""):
            raise HTTPException(status_code=401, detail="Invalid signature")

        # Parse event
        event_type = request.headers.get("X-GitHub-Event", "unknown")
        delivery_id = request.headers.get("X-GitHub-Delivery", "")

        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid JSON")

        # Create event object
        event = GitHubWebhookEvent(
            event_type=event_type,
            action=data.get("action", ""),
            repository=data.get("repository", {}).get("full_name", ""),
            payload=data,
            timestamp=datetime.utcnow(),
            delivery_id=delivery_id,
        )

        # Call handler
        handler = self.handlers.get(event_type)
        if handler:
            try:
                await handler(event)
            except Exception as e:
                # Log error but don't fail webhook
                print(f"Webhook handler error for {event_type}: {e}")

        return {"status": "ok", "event": event_type}


# Default webhook handler instance
_webhook_handler: Optional[WebhookHandler] = None


def get_webhook_handler() -> WebhookHandler:
    """Get global webhook handler"""
    global _webhook_handler
    if _webhook_handler is None:
        from backend.config import get_github_config
        config = get_github_config()
        _webhook_handler = WebhookHandler(secret=config.webhook_secret or "")
    return _webhook_handler


# Default handlers for common events
async def default_push_handler(event: GitHubWebhookEvent):
    """Handle push events"""
    print(f"Push to {event.repository}: {event.payload.get('ref', '')}")
    # Could trigger: run tests, deploy, update docs, etc.


async def default_pr_handler(event: GitHubWebhookEvent):
    """Handle PR events"""
    action = event.action
    pr = event.payload.get("pull_request", {})
    print(f"PR {action}: #{pr.get('number')} - {pr.get('title')}")

    if action in ("opened", "synchronize", "reopened"):
        # Could trigger: run CI, code review, etc.
        pass


async def default_issue_handler(event: GitHubWebhookEvent):
    """Handle issue events"""
    action = event.action
    issue = event.payload.get("issue", {})
    print(f"Issue {action}: #{issue.get('number')} - {issue.get('title')}")


async def default_workflow_handler(event: GitHubWebhookEvent):
    """Handle workflow run events"""
    workflow = event.payload.get("workflow_run", {})
    print(f"Workflow {workflow.get('name')}: {workflow.get('status')} - {workflow.get('conclusion')}")


def setup_default_handlers(handler: WebhookHandler):
    """Setup default webhook handlers"""
    handler.register("push", default_push_handler)
    handler.register("pull_request", default_pr_handler)
    handler.register("issues", default_issue_handler)
    handler.register("workflow_run", default_workflow_handler)
    handler.register("check_run", default_workflow_handler)