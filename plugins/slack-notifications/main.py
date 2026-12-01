"""Slack Notifications Plugin for JARVIS OMEGA."""
from __future__ import annotations

import os
from typing import Any

import httpx


async def slack_send_message(text: str, webhook_url: str | None = None, channel: str | None = None) -> dict[str, Any]:
    """Post a message to Slack via an incoming webhook URL."""
    url = (webhook_url or os.getenv("SLACK_WEBHOOK_URL", "")).strip()
    if not url:
        return {"ok": False, "error": "SLACK_WEBHOOK_URL is not configured"}

    payload: dict[str, Any] = {"text": text}
    if channel:
        payload["channel"] = channel

    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(url, json=payload)
        return {"ok": resp.status_code < 400, "status_code": resp.status_code, "body": resp.text}


async def slack_send_alert(title: str, message: str, level: str = "info", webhook_url: str | None = None) -> dict[str, Any]:
    """Send a formatted severity alert to Slack."""
    prefix = {"warning": "[WARNING]", "error": "[ERROR]", "success": "[OK]"}.get(level.lower(), "[INFO]")
    return await slack_send_message(f"{prefix} *{title}*\n{message}", webhook_url=webhook_url)
