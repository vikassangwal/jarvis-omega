"""
JARVIS OMEGA - Browser Session Manager
Persistent browser sessions with state save/restore
"""

import asyncio
import json
import os
import pickle
import re
import uuid
from datetime import datetime
from typing import Optional, Any

try:
    from playwright.async_api import BrowserContext
except ImportError:
    BrowserContext = Any  # type: ignore

from pathlib import Path
from dataclasses import asdict

from .client import PlaywrightBrowserClient
from .models import BrowserConfig, BrowserSession, BrowserAction, BrowserActionType, WaitCondition


class BrowserSessionManager:
    """
    Manages persistent browser sessions.
    Supports save/restore, multiple sessions, and session pooling.
    """

    def __init__(
        self,
        sessions_dir: str = "./browser_sessions",
        default_config: Optional[BrowserConfig] = None,
    ):
        self.sessions_dir = Path(sessions_dir)
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        self.default_config = default_config or BrowserConfig()
        self._sessions: dict[str, PlaywrightBrowserClient] = {}
        self._active_session_id: Optional[str] = None

    async def create_session(
        self,
        session_id: Optional[str] = None,
        config: Optional[BrowserConfig] = None,
        restore_from: Optional[str] = None,
    ) -> BrowserSession:
        """Create a new browser session"""
        session_id = session_id or str(uuid.uuid4())[:8]
        config = config or self.default_config

        client = PlaywrightBrowserClient(config)
        session = await client.initialize()

        if restore_from:
            await self._restore_session(client, restore_from)

        self._sessions[session_id] = client
        self._active_session_id = session_id

        # Save initial state
        await self.save_session(session_id)

        return session

    async def get_session(self, session_id: Optional[str] = None) -> Optional[PlaywrightBrowserClient]:
        """Get session by ID (or active session)"""
        session_id = session_id or self._active_session_id
        if session_id and session_id in self._sessions:
            return self._sessions[session_id]
        return None

    async def switch_session(self, session_id: str) -> bool:
        """Switch to a different session"""
        if session_id in self._sessions:
            self._active_session_id = session_id
            return True
        return False

    async def close_session(self, session_id: Optional[str] = None, save: bool = True):
        """Close a session"""
        session_id = session_id or self._active_session_id
        if session_id and session_id in self._sessions:
            client = self._sessions[session_id]
            if save:
                await self.save_session(session_id)
            await client.close()
            del self._sessions[session_id]

            if self._active_session_id == session_id:
                self._active_session_id = next(iter(self._sessions)) if self._sessions else None

    async def close_all(self, save: bool = True):
        """Close all sessions"""
        for session_id in list(self._sessions.keys()):
            await self.close_session(session_id, save=save)

    async def save_session(self, session_id: str) -> bool:
        """Save session state to disk"""
        client = self._sessions.get(session_id)
        if not client:
            return False

        try:
            session = client.session
            if not session:
                return False

            # Get cookies
            cookies = await client.context.cookies()

            # Get local storage
            local_storage = await client.page.evaluate("() => JSON.stringify(localStorage)")

            # Get session storage
            session_storage = await client.page.evaluate("() => JSON.stringify(sessionStorage)")

            # Update session object
            session.cookies = cookies
            session.local_storage = json.loads(local_storage) if local_storage else {}
            session.session_storage = json.loads(session_storage) if session_storage else {}
            session.last_activity = datetime.now()

            # Save to file
            session_file = self._safe_session_path(session_id)
            with open(session_file, "w") as f:
                json.dump(session.to_dict(), f, indent=2)

            return True
        except Exception as e:
            print(f"Failed to save session {session_id}: {e}")
            return False

    async def _restore_session(self, client: PlaywrightBrowserClient, session_id: str):
        """Restore session state from disk"""
        session_file = self._safe_session_path(session_id)
        if not session_file.exists():
            return

        try:
            with open(session_file) as f:
                data = json.load(f)

            # Restore cookies
            if data.get("cookies"):
                await client.context.add_cookies(data["cookies"])

            # Navigate to last URL first so origin matches storage
            last_url = data.get("url", "about:blank")
            if last_url != "about:blank":
                await client.page.goto(last_url, wait_until="domcontentloaded")

            # Restore local storage safely via argument passing
            if data.get("local_storage") and client.page.url != "about:blank":
                for key, value in data["local_storage"].items():
                    await client.page.evaluate(
                        "([k, v]) => localStorage.setItem(k, v)",
                        [str(key), json.dumps(value)],
                    )

            # Restore session storage safely via argument passing
            if data.get("session_storage") and client.page.url != "about:blank":
                for key, value in data["session_storage"].items():
                    await client.page.evaluate(
                        "([k, v]) => sessionStorage.setItem(k, v)",
                        [str(key), json.dumps(value)],
                    )

        except Exception as e:
            print(f"Failed to restore session {session_id}: {e}")

    def list_sessions(self) -> list[dict]:
        """List all saved sessions"""
        sessions = []
        for file in self.sessions_dir.glob("*.json"):
            try:
                with open(file) as f:
                    data = json.load(f)
                sessions.append({
                    "id": file.stem,
                    "url": data.get("url", ""),
                    "title": data.get("title", ""),
                    "created_at": data.get("created_at", ""),
                    "last_activity": data.get("last_activity", ""),
                    "browser_type": data.get("browser_type", ""),
                })
            except Exception:
                continue
        return sorted(sessions, key=lambda s: s["last_activity"], reverse=True)

    def delete_session(self, session_id: str) -> bool:
        """Delete saved session file"""
        session_file = self._safe_session_path(session_id)
        if session_file.exists():
            session_file.unlink()
            return True
        return False

    async def execute_in_session(
        self,
        action: BrowserAction,
        session_id: Optional[str] = None,
    ) -> Any:
        """Execute action in specific session"""
        client = await self.get_session(session_id)
        if not client:
            raise ValueError(f"Session not found: {session_id or self._active_session_id}")
        return await client.execute(action)

    async def get_page_info(self, session_id: Optional[str] = None) -> dict:
        """Get current page info for session"""
        client = await self.get_session(session_id)
        if not client:
            raise ValueError(f"Session not found: {session_id or self._active_session_id}")

        return {
            "url": client.page.url,
            "title": await client.page.title(),
            "session": client.session.to_dict() if client.session else None,
        }

    async def create_context(self, session_id: Optional[str] = None) -> BrowserContext:
        """Create a new isolated context within a session"""
        client = await self.get_session(session_id)
        if not client or not getattr(client, "_browser", None):
            raise ValueError(f"Session not found: {session_id or self._active_session_id}")
        return await client._browser.new_context()

    @property
    def active_session_id(self) -> Optional[str]:
        return self._active_session_id

    @property
    def active_client(self) -> Optional[PlaywrightBrowserClient]:
        if self._active_session_id:
            return self._sessions.get(self._active_session_id)
        return None


# Global session manager
_session_manager: Optional[BrowserSessionManager] = None


def get_session_manager(
    sessions_dir: str = "./browser_sessions",
    default_config: Optional[BrowserConfig] = None,
) -> BrowserSessionManager:
    """Get or create global session manager"""
    global _session_manager
    if _session_manager is None:
        _session_manager = BrowserSessionManager(sessions_dir, default_config)
    return _session_manager


# Convenience functions
async def browser_session_create(
    session_id: Optional[str] = None,
    config: Optional[BrowserConfig] = None,
    restore_from: Optional[str] = None,
) -> BrowserSession:
    """Create a new browser session"""
    manager = get_session_manager()
    return await manager.create_session(session_id, config, restore_from)


async def browser_session_get(
    session_id: Optional[str] = None,
) -> Optional[PlaywrightBrowserClient]:
    """Get browser session client"""
    manager = get_session_manager()
    return await manager.get_session(session_id)


async def browser_session_switch(session_id: str) -> bool:
    """Switch active session"""
    manager = get_session_manager()
    return await manager.switch_session(session_id)


async def browser_session_close(
    session_id: Optional[str] = None,
    save: bool = True,
):
    """Close a session"""
    manager = get_session_manager()
    await manager.close_session(session_id, save)


async def browser_session_list() -> list[dict]:
    """List all sessions"""
    manager = get_session_manager()
    return manager.list_sessions()


async def browser_session_delete(session_id: str) -> bool:
    """Delete a session"""
    manager = get_session_manager()
    return manager.delete_session(session_id)


async def browser_session_execute(
    action: BrowserAction,
    session_id: Optional[str] = None,
) -> Any:
    """Execute action in session"""
    manager = get_session_manager()
    return await manager.execute_in_session(action, session_id)


async def browser_session_save(session_id: Optional[str] = None) -> bool:
    """Save session state"""
    manager = get_session_manager()
    session_id = session_id or manager.active_session_id
    if session_id:
        return await manager.save_session(session_id)
    return False