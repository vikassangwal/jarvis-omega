"""
JARVIS OMEGA - Communication Tools
===================================
Built-in tools for communication:
- Email: send, receive, search, manage
- SMS: send via Twilio/Plivo/email-to-SMS
- Push notifications: Firebase/APNs/FCM
- Webhooks: send/receive
- Chat: Discord/Slack/Telegram/Matrix
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import smtplib
import ssl
import time
from dataclasses import dataclass
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any, Optional

try:
    import aiohttp
except ImportError:
    aiohttp = None  # type: ignore[assignment]

from tools.tool_registry import ToolRegistry, ToolMetadata, ToolParameter

logger = logging.getLogger("vega.tools.communication")


# =============================================================================
# EMAIL TOOLS
# =============================================================================

class EmailClient:
    """Email client for sending/receiving."""

    def __init__(self):
        self._smtp_config = None
        self._imap_config = None

    def configure_smtp(
        self,
        host: str,
        port: int,
        username: str,
        password: str,
        use_tls: bool = True,
        use_ssl: bool = False,
    ) -> None:
        self._smtp_config = {
            "host": host,
            "port": port,
            "username": username,
            "password": password,
            "use_tls": use_tls,
            "use_ssl": use_ssl,
        }

    def configure_imap(
        self,
        host: str,
        port: int,
        username: str,
        password: str,
        use_ssl: bool = True,
    ) -> None:
        self._imap_config = {
            "host": host,
            "port": port,
            "username": username,
            "password": password,
            "use_ssl": use_ssl,
        }

    async def send_email(
        self,
        to: list[str],
        subject: str,
        body: str,
        body_html: str | None = None,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        attachments: list[dict] | None = None,
        from_name: str | None = None,
    ) -> dict:
        if not self._smtp_config:
            return {"success": False, "error": "SMTP not configured"}

        try:
            def _clean_header(val: str) -> str:
                return str(val or "").replace("\r", " ").replace("\n", " ").strip()

            max_email_recipients = 25
            all_recipients = [_clean_header(r) for r in (list(to) + list(cc or []) + list(bcc or [])) if _clean_header(r)]
            if len(all_recipients) > max_email_recipients:
                return {"success": False, "error": f"Too many recipients ({len(all_recipients)} > {max_email_recipients})"}

            msg = MIMEMultipart("alternative")
            msg["Subject"] = _clean_header(subject)
            msg["From"] = f"{_clean_header(from_name)} <{self._smtp_config['username']}>" if from_name else self._smtp_config["username"]
            msg["To"] = ", ".join(_clean_header(x) for x in to)
            if cc:
                msg["Cc"] = ", ".join(_clean_header(x) for x in cc)

            # Plain text part
            msg.attach(MIMEText(body, "plain", "utf-8"))

            # HTML part
            if body_html:
                msg.attach(MIMEText(body_html, "html", "utf-8"))

            # Attachments
            if attachments:
                import os as _os
                for att in attachments:
                    safe_name = _os.path.basename(_clean_header(str(att.get("filename", "attachment")))).replace('"', "_")
                    part = MIMEApplication(att["content"], Name=safe_name)
                    part["Content-Disposition"] = f'attachment; filename="{safe_name}"'
                    msg.attach(part)

            if self._smtp_config["use_ssl"]:
                context = ssl.create_default_context()
                server = smtplib.SMTP_SSL(
                    self._smtp_config["host"],
                    self._smtp_config["port"],
                    context=context,
                    timeout=30,
                )
            else:
                server = smtplib.SMTP(
                    self._smtp_config["host"],
                    self._smtp_config["port"],
                    timeout=30,
                )
                if self._smtp_config["use_tls"]:
                    server.starttls(context=ssl.create_default_context())

            server.login(self._smtp_config["username"], self._smtp_config["password"])
            server.sendmail(
                self._smtp_config["username"],
                all_recipients,
                msg.as_string(),
            )
            server.quit()

            return {"success": True, "recipients": all_recipients}

        except Exception as e:
            from security.network_guard import redact_secrets
            safe_err = redact_secrets(str(e))
            logger.error(f"Email send failed: {safe_err}")
            return {"success": False, "error": safe_err}


_email_client = EmailClient()


async def email_configure(params: dict) -> dict:
    """Configure email client."""
    smtp = params.get("smtp")
    imap = params.get("imap")

    if smtp:
        _email_client.configure_smtp(
            host=smtp["host"],
            port=smtp["port"],
            username=smtp["username"],
            password=smtp["password"],
            use_tls=smtp.get("use_tls", True),
            use_ssl=smtp.get("use_ssl", False),
        )

    if imap:
        _email_client.configure_imap(
            host=imap["host"],
            port=imap["port"],
            username=imap["username"],
            password=imap["password"],
            use_ssl=imap.get("use_ssl", True),
        )

    return {"success": True, "configured": True}


async def email_send(params: dict) -> dict:
    """Send email."""
    to = params.get("to", [])
    subject = params.get("subject", "")
    body = params.get("body", "")
    body_html = params.get("body_html")
    cc = params.get("cc")
    bcc = params.get("bcc")
    attachments = params.get("attachments")
    from_name = params.get("from_name")

    if not to:
        return {"success": False, "error": "Recipient required"}
    if not subject:
        return {"success": False, "error": "Subject required"}
    if not body:
        return {"success": False, "error": "Body required"}

    return await _email_client.send_email(
        to=to,
        subject=subject,
        body=body,
        body_html=body_html,
        cc=cc,
        bcc=bcc,
        attachments=attachments,
        from_name=from_name,
    )


async def email_send_template(params: dict) -> dict:
    """Send email from template."""
    template = params.get("template", "")
    variables = params.get("variables", {})
    to = params.get("to", [])
    subject = params.get("subject", "")
    cc = params.get("cc")
    bcc = params.get("bcc")

    if not template:
        return {"success": False, "error": "Template required"}

    # Simple template rendering
    body = template
    for key, value in variables.items():
        body = body.replace(f"{{{{{key}}}}}", str(value))

    return await _email_client.send_email(
        to=to,
        subject=subject,
        body=body,
        cc=cc,
        bcc=bcc,
    )


# =============================================================================
# SMS TOOLS
# =============================================================================

class SMSClient:
    """SMS client supporting multiple providers."""

    def __init__(self):
        self._providers = {}

    def configure_twilio(self, account_sid: str, auth_token: str, from_number: str) -> None:
        self._providers["twilio"] = {
            "account_sid": account_sid,
            "auth_token": auth_token,
            "from_number": from_number,
        }

    def configure_plivo(self, auth_id: str, auth_token: str, from_number: str) -> None:
        self._providers["plivo"] = {
            "auth_id": auth_id,
            "auth_token": auth_token,
            "from_number": from_number,
        }

    def configure_email_gateway(self, provider: str, gateway: str) -> None:
        """Configure email-to-SMS gateway (e.g., number@carrier.com)."""
        self._providers["email_gateway"] = {
            "provider": provider,
            "gateway": gateway,
        }

    async def send_sms(
        self,
        to: str,
        message: str,
        provider: str = "twilio",
    ) -> dict:
        if provider == "twilio":
            return await self._send_twilio(to, message)
        elif provider == "plivo":
            return await self._send_plivo(to, message)
        elif provider == "email_gateway":
            return await self._send_email_gateway(to, message)
        else:
            return {"success": False, "error": f"Unknown provider: {provider}"}

    async def _send_twilio(self, to: str, message: str) -> dict:
        config = self._providers.get("twilio")
        if not config:
            return {"success": False, "error": "Twilio not configured"}

        try:
            from twilio.rest import Client
            client = Client(config["account_sid"], config["auth_token"])
            msg = client.messages.create(
                body=message,
                from_=config["from_number"],
                to=to,
            )
            return {"success": True, "sid": msg.sid, "status": msg.status}
        except Exception as e:
            from security.network_guard import redact_secrets
            return {"success": False, "error": redact_secrets(str(e))}

    async def _send_plivo(self, to: str, message: str) -> dict:
        config = self._providers.get("plivo")
        if not config:
            return {"success": False, "error": "Plivo not configured"}

        try:
            import plivo
            client = plivo.RestClient(config["auth_id"], config["auth_token"])
            response = client.messages.create(
                src=config["from_number"],
                dst=to,
                text=message,
            )
            return {"success": True, "uuid": response.message_uuid}
        except Exception as e:
            from security.network_guard import redact_secrets
            return {"success": False, "error": redact_secrets(str(e))}

    async def _send_email_gateway(self, to: str, message: str) -> dict:
        config = self._providers.get("email_gateway")
        if not config or not _email_client._smtp_config:
            return {"success": False, "error": "Email gateway not configured"}

        # Convert phone number to email gateway address
        # e.g., 5551234567@txt.att.net
        gateway = config["gateway"]
        if "@" not in gateway:
            gateway = f"{to}@{gateway}"

        return await _email_client.send_email(
            to=[gateway],
            subject="",
            body=message,
        )


_sms_client = SMSClient()


async def sms_configure(params: dict) -> dict:
    """Configure SMS client."""
    provider = params.get("provider")
    config = params.get("config", {})

    if provider == "twilio":
        _sms_client.configure_twilio(
            config["account_sid"],
            config["auth_token"],
            config["from_number"],
        )
    elif provider == "plivo":
        _sms_client.configure_plivo(
            config["auth_id"],
            config["auth_token"],
            config["from_number"],
        )
    elif provider == "email_gateway":
        _sms_client.configure_email_gateway(
            config.get("provider", "generic"),
            config["gateway"],
        )
    else:
        return {"success": False, "error": f"Unknown provider: {provider}"}

    return {"success": True, "provider": provider}


async def sms_send(params: dict) -> dict:
    """Send SMS."""
    to = params.get("to", "")
    message = params.get("message", "")
    provider = params.get("provider", "twilio")

    if not to or not message:
        return {"success": False, "error": "Phone number and message required"}

    return await _sms_client.send_sms(to, message, provider)


async def sms_send_bulk(params: dict) -> dict:
    """Send bulk SMS."""
    recipients = params.get("recipients", [])
    message = params.get("message", "")
    provider = params.get("provider", "twilio")
    delay = params.get("delay", 1)

    if not recipients or not message:
        return {"success": False, "error": "Recipients and message required"}
    if len(recipients) > 25:
        return {"success": False, "error": "Bulk SMS recipient limit is 25 per batch"}

    results = []
    for to in recipients:
        result = await _sms_client.send_sms(to, message, provider)
        results.append({"to": to, **result})
        if delay > 0:
            await asyncio.sleep(delay)

    return {"success": True, "results": results, "sent": sum(1 for r in results if r.get("success"))}


# =============================================================================
# PUSH NOTIFICATION TOOLS
# =============================================================================

class PushNotificationClient:
    """Push notification client for FCM/APNs."""

    def __init__(self):
        self._fcm_key = None
        self._apns_config = None

    def configure_fcm(self, server_key: str) -> None:
        self._fcm_key = server_key

    def configure_apns(self, key_id: str, team_id: str, bundle_id: str, private_key: str, use_sandbox: bool = False) -> None:
        self._apns_config = {
            "key_id": key_id,
            "team_id": team_id,
            "bundle_id": bundle_id,
            "private_key": private_key,
            "use_sandbox": use_sandbox,
        }

    async def send_fcm(
        self,
        tokens: list[str] | str,
        title: str,
        body: str,
        data: dict | None = None,
        priority: str = "high",
    ) -> dict:
        if not self._fcm_key:
            return {"success": False, "error": "FCM not configured"}

        if isinstance(tokens, str):
            tokens = [tokens]
        if len(tokens) > 25:
            return {"success": False, "error": "FCM batch recipient limit is 25 tokens"}

        try:
            import firebase_admin
            from firebase_admin import messaging

            # Initialize if needed
            if not firebase_admin._apps:
                firebase_admin.initialize_app()

            messages = []
            for token in tokens:
                msg = messaging.Message(
                    notification=messaging.Notification(title=title, body=body),
                    data=data or {},
                    token=token,
                    android=messaging.AndroidConfig(priority=priority),
                    apns=messaging.APNSConfig(
                        payload=messaging.APNSPayload(
                            aps=messaging.Aps(alert=messaging.ApsAlert(title=title, body=body))
                        )
                    ),
                )
                messages.append(msg)

            response = messaging.send_all(messages)
            return {
                "success": True,
                "success_count": response.success_count,
                "failure_count": response.failure_count,
                "responses": [r.message_id if r.success else r.exception for r in response.responses],
            }
        except Exception as e:
            from security.network_guard import redact_secrets
            return {"success": False, "error": redact_secrets(str(e))}

    async def send_apns(
        self,
        device_token: str,
        title: str,
        body: str,
        payload: dict | None = None,
    ) -> dict:
        if not self._apns_config:
            return {"success": False, "error": "APNs not configured"}

        try:
            import jwt
            import http2

            # Generate JWT token
            now = int(time.time())
            token = jwt.encode(
                {
                    "iss": self._apns_config["team_id"],
                    "iat": now,
                },
                self._apns_config["private_key"],
                algorithm="ES256",
                headers={"kid": self._apns_config["key_id"]},
            )

            # Build payload
            aps = {"alert": {"title": title, "body": body}}
            if payload:
                aps.update(payload)

            payload_data = {"aps": aps}

            # Send via HTTP/2
            url = "https://api.sandbox.push.apple.com" if self._apns_config["use_sandbox"] else "https://api.push.apple.com"
            endpoint = f"{url}/3/device/{device_token}"

            headers = {
                "authorization": f"bearer {token}",
                "apns-topic": self._apns_config["bundle_id"],
                "content-type": "application/json",
            }

            async with aiohttp.ClientSession() as session:
                async with session.post(endpoint, json=payload_data, headers=headers) as resp:
                    if resp.status == 200:
                        return {"success": True, "status": "sent"}
                    else:
                        text = await resp.text()
                        return {"success": False, "error": f"APNs error: {resp.status} - {text}"}

        except Exception as e:
            from security.network_guard import redact_secrets
            return {"success": False, "error": redact_secrets(str(e))}


_push_client = PushNotificationClient()


async def push_configure(params: dict) -> dict:
    """Configure push notification client."""
    fcm = params.get("fcm")
    apns = params.get("apns")

    if fcm:
        _push_client.configure_fcm(fcm["server_key"])

    if apns:
        _push_client.configure_apns(
            apns["key_id"],
            apns["team_id"],
            apns["bundle_id"],
            apns["private_key"],
            apns.get("use_sandbox", False),
        )

    return {"success": True}


async def push_send_fcm(params: dict) -> dict:
    """Send FCM push notification."""
    tokens = params.get("tokens", [])
    title = params.get("title", "")
    body = params.get("body", "")
    data = params.get("data")
    priority = params.get("priority", "high")

    if not tokens:
        return {"success": False, "error": "Device tokens required"}
    if not title or not body:
        return {"success": False, "error": "Title and body required"}

    if isinstance(tokens, str):
        tokens = [tokens]

    return await _push_client.send_fcm(tokens, title, body, data, priority)


async def push_send_apns(params: dict) -> dict:
    """Send APNs push notification."""
    device_token = params.get("device_token", "")
    title = params.get("title", "")
    body = params.get("body", "")
    payload = params.get("payload")

    if not device_token:
        return {"success": False, "error": "Device token required"}
    if not title or not body:
        return {"success": False, "error": "Title and body required"}

    return await _push_client.send_apns(device_token, title, body, payload)


# =============================================================================
# WEBHOOK TOOLS
# =============================================================================

async def webhook_send(params: dict) -> dict:
    """Send webhook after SSRF/redirect validation and header redaction."""
    from security.network_guard import SSRFBlockedError, redact_secrets, validate_outbound_url

    url = params.get("url", "")
    payload = params.get("payload", {})
    headers = dict(params.get("headers", {}) or {})
    method = str(params.get("method", "POST")).upper()
    timeout = min(max(int(params.get("timeout", 30)), 1), 120)
    auth = params.get("auth")

    if not url:
        return {"success": False, "error": "URL required"}
    if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
        return {"success": False, "error": f"Unsupported HTTP method: {method}"}

    if auth:
        if auth.get("type") == "bearer":
            headers["Authorization"] = f"Bearer {auth['token']}"
        elif auth.get("type") == "basic":
            import base64
            creds = base64.b64encode(f"{auth['username']}:{auth['password']}".encode()).decode()
            headers["Authorization"] = f"Basic {creds}"

    if "Content-Type" not in headers:
        headers["Content-Type"] = "application/json"

    try:
        allow_local = False
        try:
            from security.security_governance import (
                PermissionCategory,
                PermissionDecision,
                get_security_governance,
            )

            rule = get_security_governance().get_rule(PermissionCategory.LOCAL_NETWORK)
            allow_local = rule.decision in (
                PermissionDecision.ALLOW,
                PermissionDecision.ALLOW_SESSION,
                PermissionDecision.ALLOW_TIMED,
            )
        except Exception:
            allow_local = False

        validated = validate_outbound_url(url, allow_local=allow_local)

        async with aiohttp.ClientSession() as session:
            async with session.request(
                method,
                validated.url,
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=timeout),
                allow_redirects=False,
            ) as resp:
                response_text = await resp.text()
                try:
                    response_json = json.loads(response_text)
                except json.JSONDecodeError:
                    response_json = response_text

                return {
                    "success": resp.status < 400,
                    "status": resp.status,
                    "response": response_json,
                }
    except SSRFBlockedError as e:
        return {"success": False, "error": f"SSRF blocked: {e}"}
    except Exception as e:
        return {"success": False, "error": redact_secrets(str(e))}


async def webhook_send_batch(params: dict) -> dict:
    """Send multiple webhooks (capped to prevent bulk abuse)."""
    webhooks = params.get("webhooks", [])
    delay = params.get("delay", 0)

    if not webhooks:
        return {"success": False, "error": "Webhooks required"}
    if len(webhooks) > 25:
        return {"success": False, "error": "Batch size exceeds maximum limit of 25 webhooks"}

    results = []
    for wh in webhooks:
        result = await webhook_send(wh)
        results.append(result)
        if delay > 0:
            await asyncio.sleep(delay)

    return {"success": True, "results": results}


# =============================================================================
# CHAT PLATFORM TOOLS
# =============================================================================

class ChatPlatformClient:
    """Chat platform integrations."""

    def __init__(self):
        self._discord_token = None
        self._slack_token = None
        self._telegram_token = None
        self._matrix_config = None

    def configure_discord(self, token: str) -> None:
        self._discord_token = token

    def configure_slack(self, token: str) -> None:
        self._slack_token = token

    def configure_telegram(self, token: str) -> None:
        self._telegram_token = token

    def configure_matrix(self, homeserver: str, user_id: str, access_token: str) -> None:
        self._matrix_config = {
            "homeserver": homeserver,
            "user_id": user_id,
            "access_token": access_token,
        }

    async def discord_send(
        self,
        channel_id: str,
        content: str,
        embeds: list[dict] | None = None,
    ) -> dict:
        if not self._discord_token:
            return {"success": False, "error": "Discord not configured"}

        try:
            headers = {
                "Authorization": f"Bot {self._discord_token}",
                "Content-Type": "application/json",
            }

            payload = {"content": content}
            if embeds:
                payload["embeds"] = embeds

            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"https://discord.com/api/v10/channels/{channel_id}/messages",
                    json=payload,
                    headers=headers,
                ) as resp:
                    if resp.status < 400:
                        return {"success": True, "message": await resp.json()}
                    return {"success": False, "error": f"Discord API error: {resp.status}"}
        except Exception as e:
            from security.network_guard import redact_secrets
            return {"success": False, "error": redact_secrets(str(e))}

    async def slack_send(
        self,
        channel: str,
        text: str,
        blocks: list[dict] | None = None,
    ) -> dict:
        if not self._slack_token:
            return {"success": False, "error": "Slack not configured"}

        try:
            headers = {
                "Authorization": f"Bearer {self._slack_token}",
                "Content-Type": "application/json",
            }

            payload = {"channel": channel, "text": text}
            if blocks:
                payload["blocks"] = blocks

            async with aiohttp.ClientSession() as session:
                async with session.post(
                    "https://slack.com/api/chat.postMessage",
                    json=payload,
                    headers=headers,
                ) as resp:
                    data = await resp.json()
                    if data.get("ok"):
                        return {"success": True, "message": data}
                    return {"success": False, "error": data.get("error", "Unknown error")}
        except Exception as e:
            from security.network_guard import redact_secrets
            return {"success": False, "error": redact_secrets(str(e))}

    async def telegram_send(
        self,
        chat_id: str,
        text: str,
        parse_mode: str = "HTML",
    ) -> dict:
        if not self._telegram_token:
            return {"success": False, "error": "Telegram not configured"}

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"https://api.telegram.org/bot{self._telegram_token}/sendMessage",
                    json={"chat_id": chat_id, "text": text, "parse_mode": parse_mode},
                ) as resp:
                    data = await resp.json()
                    if data.get("ok"):
                        return {"success": True, "message": data}
                    return {"success": False, "error": data.get("description", "Unknown error")}
        except Exception as e:
            from security.network_guard import redact_secrets
            return {"success": False, "error": redact_secrets(str(e))}


_chat_client = ChatPlatformClient()


async def chat_configure(params: dict) -> dict:
    """Configure chat platforms."""
    discord = params.get("discord")
    slack = params.get("slack")
    telegram = params.get("telegram")
    matrix = params.get("matrix")

    if discord:
        _chat_client.configure_discord(discord["token"])
    if slack:
        _chat_client.configure_slack(slack["token"])
    if telegram:
        _chat_client.configure_telegram(telegram["token"])
    if matrix:
        _chat_client.configure_matrix(
            matrix["homeserver"],
            matrix["user_id"],
            matrix["access_token"],
        )

    return {"success": True}


async def discord_send(params: dict) -> dict:
    """Send Discord message."""
    channel_id = params.get("channel_id", "")
    content = params.get("content", "")
    embeds = params.get("embeds")

    if not channel_id or not content:
        return {"success": False, "error": "Channel ID and content required"}

    return await _chat_client.discord_send(channel_id, content, embeds)


async def slack_send(params: dict) -> dict:
    """Send Slack message."""
    channel = params.get("channel", "")
    text = params.get("text", "")
    blocks = params.get("blocks")

    if not channel or not text:
        return {"success": False, "error": "Channel and text required"}

    return await _chat_client.slack_send(channel, text, blocks)


async def telegram_send(params: dict) -> dict:
    """Send Telegram message."""
    chat_id = params.get("chat_id", "")
    text = params.get("text", "")
    parse_mode = params.get("parse_mode", "HTML")

    if not chat_id or not text:
        return {"success": False, "error": "Chat ID and text required"}

    return await _chat_client.telegram_send(chat_id, text, parse_mode)


# =============================================================================
# REGISTRATION
# =============================================================================

def register_communication_tools(registry: ToolRegistry) -> None:
    tools = [
        # Email
        ("email_configure", email_configure, "Configure email client", [
            ToolParameter("smtp", "object", "SMTP config: host, port, username, password, use_tls, use_ssl"),
            ToolParameter("imap", "object", "IMAP config: host, port, username, password, use_ssl"),
        ], {"requires_approval": True, "sandboxed": True}),

        ("email_send", email_send, "Send email", [
            ToolParameter("to", "array", "Recipient emails", required=True),
            ToolParameter("subject", "string", "Email subject", required=True),
            ToolParameter("body", "string", "Plain text body", required=True),
            ToolParameter("body_html", "string", "HTML body"),
            ToolParameter("cc", "array", "CC recipients"),
            ToolParameter("bcc", "array", "BCC recipients"),
            ToolParameter("attachments", "array", "Attachments: [{filename, content}]"),
            ToolParameter("from_name", "string", "Sender name"),
        ], {"requires_approval": True, "sandboxed": True}),

        ("email_send_template", email_send_template, "Send templated email", [
            ToolParameter("template", "string", "Email template with {{variable}} placeholders", required=True),
            ToolParameter("variables", "object", "Template variables"),
            ToolParameter("to", "array", "Recipients", required=True),
            ToolParameter("subject", "string", "Subject", required=True),
            ToolParameter("cc", "array", "CC recipients"),
            ToolParameter("bcc", "array", "BCC recipients"),
        ], {"requires_approval": True, "sandboxed": True}),

        # SMS
        ("sms_configure", sms_configure, "Configure SMS client", [
            ToolParameter("provider", "string", "Provider: twilio, plivo, email_gateway", required=True),
            ToolParameter("config", "object", "Provider config", required=True),
        ], {"requires_approval": True, "sandboxed": True}),

        ("sms_send", sms_send, "Send SMS", [
            ToolParameter("to", "string", "Phone number", required=True),
            ToolParameter("message", "string", "Message text", required=True),
            ToolParameter("provider", "string", "Provider: twilio, plivo, email_gateway", default="twilio"),
        ], {"requires_approval": True, "sandboxed": True}),

        ("sms_send_bulk", sms_send_bulk, "Send bulk SMS", [
            ToolParameter("recipients", "array", "Phone numbers", required=True),
            ToolParameter("message", "string", "Message text", required=True),
            ToolParameter("provider", "string", "Provider", default="twilio"),
            ToolParameter("delay", "number", "Delay between messages (seconds)", default=1),
        ], {"requires_approval": True, "sandboxed": True}),

        # Push Notifications
        ("push_configure", push_configure, "Configure push notifications", [
            ToolParameter("fcm", "object", "FCM config: server_key"),
            ToolParameter("apns", "object", "APNs config: key_id, team_id, bundle_id, private_key, use_sandbox"),
        ], {"requires_approval": True, "sandboxed": True}),

        ("push_send_fcm", push_send_fcm, "Send FCM push notification", [
            ToolParameter("tokens", "array", "Device tokens", required=True),
            ToolParameter("title", "string", "Notification title", required=True),
            ToolParameter("body", "string", "Notification body", required=True),
            ToolParameter("data", "object", "Custom data payload"),
            ToolParameter("priority", "string", "Priority: high, normal", default="high"),
        ], {"requires_approval": True, "sandboxed": True}),

        ("push_send_apns", push_send_apns, "Send APNs push notification", [
            ToolParameter("device_token", "string", "Device token", required=True),
            ToolParameter("title", "string", "Notification title", required=True),
            ToolParameter("body", "string", "Notification body", required=True),
            ToolParameter("payload", "object", "Custom payload"),
        ], {"requires_approval": True, "sandboxed": True}),

        # Webhooks
        ("webhook_send", webhook_send, "Send webhook", [
            ToolParameter("url", "string", "Webhook URL", required=True),
            ToolParameter("payload", "object", "Request payload", default={}),
            ToolParameter("headers", "object", "Custom headers"),
            ToolParameter("method", "string", "HTTP method", default="POST"),
            ToolParameter("timeout", "integer", "Timeout in seconds", default=30),
            ToolParameter("auth", "object", "Auth config: type (bearer/basic), token/username/password"),
        ], {"requires_approval": True, "sandboxed": True}),

        ("webhook_send_batch", webhook_send_batch, "Send multiple webhooks", [
            ToolParameter("webhooks", "array", "Webhook configs", required=True),
            ToolParameter("delay", "number", "Delay between webhooks (seconds)", default=0),
        ], {"requires_approval": True, "sandboxed": True}),

        # Chat Platforms
        ("chat_configure", chat_configure, "Configure chat platforms", [
            ToolParameter("discord", "object", "Discord config: token"),
            ToolParameter("slack", "object", "Slack config: token"),
            ToolParameter("telegram", "object", "Telegram config: token"),
            ToolParameter("matrix", "object", "Matrix config: homeserver, user_id, access_token"),
        ], {"requires_approval": True, "sandboxed": True}),

        ("discord_send", discord_send, "Send Discord message", [
            ToolParameter("channel_id", "string", "Channel ID", required=True),
            ToolParameter("content", "string", "Message content", required=True),
            ToolParameter("embeds", "array", "Discord embeds"),
        ], {"requires_approval": True, "sandboxed": True}),

        ("slack_send", slack_send, "Send Slack message", [
            ToolParameter("channel", "string", "Channel ID or name", required=True),
            ToolParameter("text", "string", "Message text", required=True),
            ToolParameter("blocks", "array", "Slack blocks"),
        ], {"requires_approval": True, "sandboxed": True}),

        ("telegram_send", telegram_send, "Send Telegram message", [
            ToolParameter("chat_id", "string", "Chat ID", required=True),
            ToolParameter("text", "string", "Message text", required=True),
            ToolParameter("parse_mode", "string", "Parse mode: HTML, Markdown", default="HTML"),
        ], {"requires_approval": True, "sandboxed": True}),
    ]

    for name, func, desc, params, extra in tools:
        metadata = ToolMetadata(
            name=name,
            description=desc,
            category="communication",
            parameters=params,
            returns={"type": "object"},
            sandboxed=extra.get("sandboxed", True),
            requires_approval=extra.get("requires_approval", False),
            tags=["communication", "email", "sms", "push", "webhook", "chat"],
        )
        registry.register(name, func, metadata)

    logger.info("Registered communication tools")


__all__ = [
    "register_communication_tools",
    "EmailClient",
    "SMSClient",
    "PushNotificationClient",
    "ChatPlatformClient",
]