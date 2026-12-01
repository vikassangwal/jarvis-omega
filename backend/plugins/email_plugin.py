"""
JARVIS OMEGA - Email Plugin
============================
Email integration for Gmail, Outlook, and IMAP/SMTP servers.
Supports sending, reading, searching, and managing emails.
"""

from __future__ import annotations

import asyncio
import base64
import email
import imaplib
import logging
import re
import smtplib
import ssl
import time
from dataclasses import dataclass
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Optional

from .plugin_loader import BasePlugin, PluginManifest, PluginToolMixin
from tools.tool_registry import ToolRegistry, ToolMetadata, ToolParameter

logger = logging.getLogger("jarvis.plugins.email")


# =============================================================================
# EMAIL CLIENT
# =============================================================================

@dataclass
class EmailConfig:
    """Email server configuration."""
    provider: str = "custom"  # gmail, outlook, custom
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    imap_host: str = "imap.gmail.com"
    imap_port: int = 993
    username: str = ""
    password: str = ""
    use_tls: bool = True
    use_ssl: bool = False


class EmailClient:
    """Email client supporting multiple providers."""

    def __init__(self, config: EmailConfig):
        self.config = config
        self._smtp: smtplib.SMTP | None = None
        self._imap: imaplib.IMAP4 | None = None
        self._connected = False

    def _get_smtp(self) -> smtplib.SMTP:
        """Get or create SMTP connection."""
        if self._smtp is None:
            if self.config.use_ssl:
                self._smtp = smtplib.SMTP_SSL(self.config.smtp_host, self.config.smtp_port)
            else:
                self._smtp = smtplib.SMTP(self.config.smtp_host, self.config.smtp_port)
                if self.config.use_tls:
                    self._smtp.starttls(context=ssl.create_default_context())
            self._smtp.login(self.config.username, self.config.password)
        return self._smtp

    def _get_imap(self) -> imaplib.IMAP4:
        """Get or create IMAP connection."""
        if self._imap is None:
            if self.config.use_ssl or self.config.imap_port == 993:
                self._imap = imaplib.IMAP4_SSL(self.config.imap_host, self.config.imap_port)
            else:
                self._imap = imaplib.IMAP4(self.config.imap_host, self.config.imap_port)
            self._imap.login(self.config.username, self.config.password)
        return self._imap

    def connect(self) -> bool:
        """Test connection."""
        try:
            self._get_smtp()
            self._get_imap()
            self._connected = True
            return True
        except Exception as e:
            logger.error(f"Email connection failed: {e}")
            return False

    def disconnect(self) -> None:
        """Close connections."""
        if self._smtp:
            try:
                self._smtp.quit()
            except Exception:
                pass
            self._smtp = None
        if self._imap:
            try:
                self._imap.close()
                self._imap.logout()
            except Exception:
                pass
            self._imap = None
        self._connected = False

    # -------------------------------------------------------------------------
    # SEND EMAIL
    # -------------------------------------------------------------------------

    def send_email(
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
        """Send email."""
        try:
            smtp = self._get_smtp()

            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"{from_name} <{self.config.username}>" if from_name else self.config.username
            msg["To"] = ", ".join(to)
            if cc:
                msg["Cc"] = ", ".join(cc)

            # Plain text part
            msg.attach(MIMEText(body, "plain", "utf-8"))

            # HTML part
            if body_html:
                msg.attach(MIMEText(body_html, "html", "utf-8"))

            # Attachments
            if attachments:
                for att in attachments:
                    part = MIMEApplication(att["content"], Name=att["filename"])
                    part["Content-Disposition"] = f'attachment; filename="{att["filename"]}"'
                    msg.attach(part)

            all_recipients = to + (cc or []) + (bcc or [])
            smtp.sendmail(self.config.username, all_recipients, msg.as_string())

            return {"success": True, "recipients": all_recipients, "message_id": msg.get("Message-ID")}

        except Exception as e:
            logger.error(f"Email send failed: {e}")
            return {"success": False, "error": str(e)}

    # -------------------------------------------------------------------------
    # RECEIVE EMAIL
    # -------------------------------------------------------------------------

    def search_emails(
        self,
        folder: str = "INBOX",
        criteria: str = "ALL",
        limit: int = 50,
        since_days: int | None = None,
    ) -> list[dict]:
        """Search emails."""
        try:
            imap = self._get_imap()
            imap.select(folder)

            # Build search criteria
            search_criteria = [criteria]
            if since_days:
                since_date = time.strftime("%d-%b-%Y", time.gmtime(time.time() - since_days * 86400))
                search_criteria.append(f'SINCE "{since_date}"')

            status, messages = imap.search(None, " ".join(search_criteria))
            if status != "OK":
                return []

            message_ids = messages[0].split()
            message_ids = message_ids[-limit:]  # Get latest

            emails = []
            for msg_id in reversed(message_ids):
                status, msg_data = imap.fetch(msg_id, "(RFC822)")
                if status != "OK":
                    continue

                raw_email = msg_data[0][1]
                msg = email.message_from_bytes(raw_email)

                emails.append({
                    "id": msg_id.decode(),
                    "subject": self._decode_header(msg.get("Subject", "")),
                    "from": self._decode_header(msg.get("From", "")),
                    "to": self._decode_header(msg.get("To", "")),
                    "date": msg.get("Date"),
                    "body": self._get_body(msg),
                    "has_attachments": bool(self._get_attachments(msg)),
                })

            return emails

        except Exception as e:
            logger.error(f"Email search failed: {e}")
            return []

    def get_email(self, email_id: str, folder: str = "INBOX") -> dict | None:
        """Get full email by ID."""
        try:
            imap = self._get_imap()
            imap.select(folder)

            status, msg_data = imap.fetch(email_id.encode(), "(RFC822)")
            if status != "OK":
                return None

            raw_email = msg_data[0][1]
            msg = email.message_from_bytes(raw_email)

            return {
                "id": email_id,
                "subject": self._decode_header(msg.get("Subject", "")),
                "from": self._decode_header(msg.get("From", "")),
                "to": self._decode_header(msg.get("To", "")),
                "cc": self._decode_header(msg.get("Cc", "")),
                "date": msg.get("Date"),
                "body": self._get_body(msg),
                "body_html": self._get_html_body(msg),
                "attachments": self._get_attachments(msg),
                "headers": dict(msg.items()),
            }

        except Exception as e:
            logger.error(f"Get email failed: {e}")
            return None

    def mark_as_read(self, email_id: str, folder: str = "INBOX", read: bool = True) -> bool:
        """Mark email as read/unread."""
        try:
            imap = self._get_imap()
            imap.select(folder)
            flag = "\\Seen" if read else "\\Unseen"
            imap.store(email_id.encode(), "+FLAGS" if read else "-FLAGS", flag)
            return True
        except Exception as e:
            logger.error(f"Mark read failed: {e}")
            return False

    def move_email(self, email_id: str, target_folder: str, folder: str = "INBOX") -> bool:
        """Move email to folder."""
        try:
            imap = self._get_imap()
            imap.select(folder)
            imap.copy(email_id.encode(), target_folder)
            imap.store(email_id.encode(), "+FLAGS", "\\Deleted")
            imap.expunge()
            return True
        except Exception as e:
            logger.error(f"Move email failed: {e}")
            return False

    def delete_email(self, email_id: str, folder: str = "INBOX") -> bool:
        """Delete email."""
        try:
            imap = self._get_imap()
            imap.select(folder)
            imap.store(email_id.encode(), "+FLAGS", "\\Deleted")
            imap.expunge()
            return True
        except Exception as e:
            logger.error(f"Delete email failed: {e}")
            return False

    # -------------------------------------------------------------------------
    # FOLDER MANAGEMENT
    # -------------------------------------------------------------------------

    def list_folders(self) -> list[str]:
        """List all folders."""
        try:
            imap = self._get_imap()
            status, folders = imap.list()
            if status != "OK":
                return []
            return [f.split(' "/" ')[-1].strip('"') for f in folders]
        except Exception as e:
            logger.error(f"List folders failed: {e}")
            return []

    def create_folder(self, folder_name: str) -> bool:
        """Create folder."""
        try:
            imap = self._get_imap()
            imap.create(folder_name)
            return True
        except Exception as e:
            logger.error(f"Create folder failed: {e}")
            return False

    def delete_folder(self, folder_name: str) -> bool:
        """Delete folder."""
        try:
            imap = self._get_imap()
            imap.delete(folder_name)
            return True
        except Exception as e:
            logger.error(f"Delete folder failed: {e}")
            return False

    # -------------------------------------------------------------------------
    # HELPER METHODS
    # -------------------------------------------------------------------------

    def _decode_header(self, header: str) -> str:
        """Decode email header."""
        if not header:
            return ""
        try:
            decoded = email.header.decode_header(header)
            parts = []
            for part, encoding in decoded:
                if isinstance(part, bytes):
                    parts.append(part.decode(encoding or "utf-8", errors="replace"))
                else:
                    parts.append(part)
            return "".join(parts)
        except Exception:
            return header

    def _get_body(self, msg: email.message.Message) -> str:
        """Get plain text body."""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    return part.get_payload(decode=True).decode("utf-8", errors="replace")
        else:
            if msg.get_content_type() == "text/plain":
                return msg.get_payload(decode=True).decode("utf-8", errors="replace")
        return ""

    def _get_html_body(self, msg: email.message.Message) -> str:
        """Get HTML body."""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/html":
                    return part.get_payload(decode=True).decode("utf-8", errors="replace")
        else:
            if msg.get_content_type() == "text/html":
                return msg.get_payload(decode=True).decode("utf-8", errors="replace")
        return ""

    def _get_attachments(self, msg: email.message.Message) -> list[dict]:
        """Get email attachments."""
        attachments = []
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_disposition() == "attachment":
                    filename = part.get_filename()
                    if filename:
                        attachments.append({
                            "filename": filename,
                            "content_type": part.get_content_type(),
                            "size": len(part.get_payload(decode=True) or b""),
                            "content": base64.b64encode(part.get_payload(decode=True) or b"").decode(),
                        })
        return attachments


# =============================================================================
# EMAIL PLUGIN
# =============================================================================

class EmailPlugin(BasePlugin, PluginToolMixin):
    """Email integration plugin."""

    def __init__(self, config: dict | None = None, tool_registry: ToolRegistry | None = None):
        super().__init__(config, tool_registry)
        self.client = EmailClient(EmailConfig(
            provider=self.config.get("provider", "custom"),
            smtp_host=self.config.get("smtp_host", "smtp.gmail.com"),
            smtp_port=self.config.get("smtp_port", 587),
            imap_host=self.config.get("imap_host", "imap.gmail.com"),
            imap_port=self.config.get("imap_port", 993),
            username=self.config.get("username", ""),
            password=self.config.get("password", ""),
            use_tls=self.config.get("use_tls", True),
            use_ssl=self.config.get("use_ssl", False),
        ))

    def get_manifest(self) -> PluginManifest:
        return PluginManifest(
            name="email",
            version="1.0.0",
            description="Email integration for Gmail, Outlook, and IMAP/SMTP servers",
            author="JARVIS OMEGA Team",
            keywords=["email", "gmail", "outlook", "imap", "smtp", "mail"],
            config_schema={
                "type": "object",
                "properties": {
                    "provider": {"type": "string", "default": "custom"},
                    "smtp_host": {"type": "string", "default": "smtp.gmail.com"},
                    "smtp_port": {"type": "integer", "default": 587},
                    "imap_host": {"type": "string", "default": "imap.gmail.com"},
                    "imap_port": {"type": "integer", "default": 993},
                    "username": {"type": "string", "description": "Email address"},
                    "password": {"type": "string", "description": "App password or account password"},
                    "use_tls": {"type": "boolean", "default": True},
                    "use_ssl": {"type": "boolean", "default": False},
                },
                "required": ["username", "password"],
            },
            required_permissions=["network", "email"],
        )

    async def initialize(self) -> bool:
        if not self.config.get("username") or not self.config.get("password"):
            self.logger.warning("Email credentials not configured")
            return False
        return self.client.connect()

    async def shutdown(self) -> None:
        self.client.disconnect()

    def register_tools(self, registry: ToolRegistry) -> None:
        """Register email tools."""

        async def email_send(params: dict) -> dict:
            to = params.get("to", [])
            subject = params.get("subject", "")
            body = params.get("body", "")
            body_html = params.get("body_html")
            cc = params.get("cc")
            bcc = params.get("bcc")
            attachments = params.get("attachments")
            from_name = params.get("from_name")

            if not to or not subject or not body:
                return {"success": False, "error": "to, subject, and body required"}

            return self.client.send_email(to, subject, body, body_html, cc, bcc, attachments, from_name)

        async def email_send_template(params: dict) -> dict:
            template = params.get("template", "")
            variables = params.get("variables", {})
            to = params.get("to", [])
            subject = params.get("subject", "")
            cc = params.get("cc")
            bcc = params.get("bcc")

            if not template or not to:
                return {"success": False, "error": "template and to required"}

            # Simple template rendering
            body = template
            for key, value in variables.items():
                body = body.replace(f"{{{{{key}}}}}", str(value))

            return self.client.send_email(to, subject, body, cc=cc, bcc=bcc)

        async def email_search(params: dict) -> dict:
            folder = params.get("folder", "INBOX")
            criteria = params.get("criteria", "ALL")
            limit = params.get("limit", 50)
            since_days = params.get("since_days")
            emails = self.client.search_emails(folder, criteria, limit, since_days)
            return {"success": True, "emails": emails, "count": len(emails)}

        async def email_get(params: dict) -> dict:
            email_id = params.get("email_id", "")
            folder = params.get("folder", "INBOX")
            if not email_id:
                return {"success": False, "error": "email_id required"}
            email = self.client.get_email(email_id, folder)
            return {"success": True, "email": email} if email else {"success": False, "error": "Not found"}

        async def email_mark_read(params: dict) -> dict:
            email_id = params.get("email_id", "")
            folder = params.get("folder", "INBOX")
            read = params.get("read", True)
            if not email_id:
                return {"success": False, "error": "email_id required"}
            return {"success": self.client.mark_as_read(email_id, folder, read)}

        async def email_move(params: dict) -> dict:
            email_id = params.get("email_id", "")
            target_folder = params.get("target_folder", "")
            folder = params.get("folder", "INBOX")
            if not email_id or not target_folder:
                return {"success": False, "error": "email_id and target_folder required"}
            return {"success": self.client.move_email(email_id, target_folder, folder)}

        async def email_delete(params: dict) -> dict:
            email_id = params.get("email_id", "")
            folder = params.get("folder", "INBOX")
            if not email_id:
                return {"success": False, "error": "email_id required"}
            return {"success": self.client.delete_email(email_id, folder)}

        async def email_folders(params: dict) -> dict:
            folders = self.client.list_folders()
            return {"success": True, "folders": folders}

        async def email_create_folder(params: dict) -> dict:
            folder_name = params.get("folder_name", "")
            if not folder_name:
                return {"success": False, "error": "folder_name required"}
            return {"success": self.client.create_folder(folder_name)}

        async def email_delete_folder(params: dict) -> dict:
            folder_name = params.get("folder_name", "")
            if not folder_name:
                return {"success": False, "error": "folder_name required"}
            return {"success": self.client.delete_folder(folder_name)}

        tools = [
            ("email_send", email_send, "Send email", [
                ToolParameter("to", "array", "Recipient emails", required=True),
                ToolParameter("subject", "string", "Email subject", required=True),
                ToolParameter("body", "string", "Plain text body", required=True),
                ToolParameter("body_html", "string", "HTML body"),
                ToolParameter("cc", "array", "CC recipients"),
                ToolParameter("bcc", "array", "BCC recipients"),
                ToolParameter("attachments", "array", "Attachments: [{filename, content}]"),
                ToolParameter("from_name", "string", "Sender name"),
            ]),
            ("email_send_template", email_send_template, "Send templated email", [
                ToolParameter("template", "string", "Email template with {{variable}} placeholders", required=True),
                ToolParameter("variables", "object", "Template variables"),
                ToolParameter("to", "array", "Recipients", required=True),
                ToolParameter("subject", "string", "Subject", required=True),
                ToolParameter("cc", "array", "CC recipients"),
                ToolParameter("bcc", "array", "BCC recipients"),
            ]),
            ("email_search", email_search, "Search emails", [
                ToolParameter("folder", "string", "Folder to search", default="INBOX"),
                ToolParameter("criteria", "string", "IMAP search criteria", default="ALL"),
                ToolParameter("limit", "integer", "Max results", default=50),
                ToolParameter("since_days", "integer", "Days back to search"),
            ]),
            ("email_get", email_get, "Get email by ID", [
                ToolParameter("email_id", "string", "Email ID", required=True),
                ToolParameter("folder", "string", "Folder name", default="INBOX"),
            ]),
            ("email_mark_read", email_mark_read, "Mark email as read/unread", [
                ToolParameter("email_id", "string", "Email ID", required=True),
                ToolParameter("folder", "string", "Folder name", default="INBOX"),
                ToolParameter("read", "boolean", "Mark as read", default=True),
            ]),
            ("email_move", email_move, "Move email to folder", [
                ToolParameter("email_id", "string", "Email ID", required=True),
                ToolParameter("target_folder", "string", "Target folder", required=True),
                ToolParameter("folder", "string", "Source folder", default="INBOX"),
            ]),
            ("email_delete", email_delete, "Delete email", [
                ToolParameter("email_id", "string", "Email ID", required=True),
                ToolParameter("folder", "string", "Folder name", default="INBOX"),
            ]),
            ("email_folders", email_folders, "List folders", []),
            ("email_create_folder", email_create_folder, "Create folder", [
                ToolParameter("folder_name", "string", "Folder name", required=True),
            ]),
            ("email_delete_folder", email_delete_folder, "Delete folder", [
                ToolParameter("folder_name", "string", "Folder name", required=True),
            ]),
        ]

        for name, func, desc, params in tools:
            metadata = ToolMetadata(
                name=name,
                description=desc,
                category="email",
                parameters=params,
                returns={"type": "object"},
                sandboxed=True,
                requires_approval=True,
                tags=["email", "mail", "imap", "smtp"],
            )
            registry.register(name, func, metadata)


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "EmailPlugin",
    "EmailClient",
    "EmailConfig",
    "register_email_plugin",
]