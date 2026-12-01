"""
JARVIS OMEGA - Calendar Plugin
===============================
Calendar integration for Google Calendar, Outlook, and CalDAV.
Supports events, reminders, scheduling, and availability checking.
"""

from __future__ import annotations

import asyncio
import datetime
import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Any, Optional

try:
    import aiohttp
except ImportError:
    aiohttp = None  # type: ignore[assignment]

from .plugin_loader import BasePlugin, PluginManifest, PluginToolMixin
from tools.tool_registry import ToolRegistry, ToolMetadata, ToolParameter

logger = logging.getLogger("jarvis.plugins.calendar")


# =============================================================================
# CALENDAR CLIENTS
# =============================================================================

@dataclass
class CalendarConfig:
    """Calendar provider configuration."""
    provider: str = "google"  # google, outlook, caldav
    credentials_file: str = ""
    token_file: str = ""
    caldav_url: str = ""
    caldav_username: str = ""
    caldav_password: str = ""


class CalendarEvent:
    """Calendar event representation."""
    def __init__(
        self,
        id: str = "",
        summary: str = "",
        description: str = "",
        location: str = "",
        start: datetime.datetime | None = None,
        end: datetime.datetime | None = None,
        all_day: bool = False,
        recurrence: list[str] | None = None,
        attendees: list[str] | None = None,
        reminders: list[dict] | None = None,
        calendar_id: str = "",
        status: str = "confirmed",
        transparency: str = "opaque",
        color_id: str = "",
    ):
        self.id = id
        self.summary = summary
        self.description = description
        self.location = location
        self.start = start
        self.end = end
        self.all_day = all_day
        self.recurrence = recurrence or []
        self.attendees = attendees or []
        self.reminders = reminders or []
        self.calendar_id = calendar_id
        self.status = status
        self.transparency = transparency
        self.color_id = color_id

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "summary": self.summary,
            "description": self.description,
            "location": self.location,
            "start": self.start.isoformat() if self.start else None,
            "end": self.end.isoformat() if self.end else None,
            "all_day": self.all_day,
            "recurrence": self.recurrence,
            "attendees": self.attendees,
            "reminders": self.reminders,
            "calendar_id": self.calendar_id,
            "status": self.status,
            "transparency": self.transparency,
            "color_id": self.color_id,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CalendarEvent":
        start = data.get("start")
        end = data.get("end")
        if isinstance(start, str):
            start = datetime.datetime.fromisoformat(start.replace("Z", "+00:00"))
        if isinstance(end, str):
            end = datetime.datetime.fromisoformat(end.replace("Z", "+00:00"))
        return cls(
            id=data.get("id", ""),
            summary=data.get("summary", ""),
            description=data.get("description", ""),
            location=data.get("location", ""),
            start=start,
            end=end,
            all_day=data.get("all_day", False),
            recurrence=data.get("recurrence", []),
            attendees=data.get("attendees", []),
            reminders=data.get("reminders", []),
            calendar_id=data.get("calendar_id", ""),
            status=data.get("status", "confirmed"),
            transparency=data.get("transparency", "opaque"),
            color_id=data.get("color_id", ""),
        )


class GoogleCalendarClient:
    """Google Calendar API client."""

    def __init__(self, credentials_file: str = "", token_file: str = ""):
        self.credentials_file = credentials_file
        self.token_file = token_file
        self._service = None
        self._credentials = None

    async def initialize(self) -> bool:
        """Initialize Google Calendar service."""
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build

            SCOPES = ["https://www.googleapis.com/auth/calendar"]

            # Load credentials
            if os.path.exists(self.token_file):
                self._credentials = Credentials.from_authorized_user_file(self.token_file, SCOPES)

            # Refresh or get new credentials
            if not self._credentials or not self._credentials.valid:
                if self._credentials and self._credentials.expired and self._credentials.refresh_token:
                    self._credentials.refresh(Request())
                else:
                    if not os.path.exists(self.credentials_file):
                        logger.error("Google credentials file not found")
                        return False
                    flow = InstalledAppFlow.from_client_secrets_file(self.credentials_file, SCOPES)
                    self._credentials = flow.run_local_server(port=0)

                # Save token
                with open(self.token_file, "w") as token:
                    token.write(self._credentials.to_json())

            # Build service
            self._service = build("calendar", "v3", credentials=self._credentials)
            return True

        except ImportError:
            logger.warning("google-api-python-client not installed")
            return False
        except Exception as e:
            logger.error(f"Google Calendar init failed: {e}")
            return False

    async def list_calendars(self) -> list[dict]:
        """List all calendars."""
        if not self._service:
            return []
        try:
            result = self._service.calendarList().list().execute()
            return result.get("items", [])
        except Exception as e:
            logger.error(f"List calendars failed: {e}")
            return []

    async def list_events(
        self,
        calendar_id: str = "primary",
        time_min: datetime.datetime | None = None,
        time_max: datetime.datetime | None = None,
        max_results: int = 50,
        query: str | None = None,
    ) -> list[CalendarEvent]:
        """List events."""
        if not self._service:
            return []

        time_min = time_min or datetime.datetime.now(datetime.timezone.utc)
        time_max = time_max or (time_min + datetime.timedelta(days=30))

        try:
            events_result = self._service.events().list(
                calendarId=calendar_id,
                timeMin=time_min.isoformat(),
                timeMax=time_max.isoformat(),
                maxResults=max_results,
                singleEvents=True,
                orderBy="startTime",
                q=query,
            ).execute()

            events = []
            for item in events_result.get("items", []):
                events.append(self._parse_event(item))
            return events

        except Exception as e:
            logger.error(f"List events failed: {e}")
            return []

    def _parse_event(self, item: dict) -> CalendarEvent:
        start = item["start"].get("dateTime", item["start"].get("date"))
        end = item["end"].get("dateTime", item["end"].get("date"))

        if "T" in start:
            start_dt = datetime.datetime.fromisoformat(start.replace("Z", "+00:00"))
            end_dt = datetime.datetime.fromisoformat(end.replace("Z", "+00:00"))
            all_day = False
        else:
            start_dt = datetime.datetime.fromisoformat(start)
            end_dt = datetime.datetime.fromisoformat(end)
            all_day = True

        return CalendarEvent(
            id=item.get("id", ""),
            summary=item.get("summary", ""),
            description=item.get("description", ""),
            location=item.get("location", ""),
            start=start_dt,
            end=end_dt,
            all_day=all_day,
            recurrence=item.get("recurrence", []),
            attendees=[a.get("email") for a in item.get("attendees", [])],
            reminders=item.get("reminders", {}).get("overrides", []),
            calendar_id=item.get("calendar_id", ""),
            status=item.get("status", "confirmed"),
            transparency=item.get("transparency", "opaque"),
            color_id=item.get("colorId", ""),
        )

    async def get_event(self, event_id: str, calendar_id: str = "primary") -> CalendarEvent | None:
        """Get single event."""
        if not self._service:
            return None
        try:
            item = self._service.events().get(calendarId=calendar_id, eventId=event_id).execute()
            return self._parse_event(item)
        except Exception:
            return None

    async def create_event(self, event: CalendarEvent, calendar_id: str = "primary") -> CalendarEvent | None:
        """Create event."""
        if not self._service:
            return None

        body = {
            "summary": event.summary,
            "description": event.description,
            "location": event.location,
            "start": {"dateTime": event.start.isoformat(), "timeZone": "UTC"} if not event.all_day else {"date": event.start.date().isoformat()},
            "end": {"dateTime": event.end.isoformat(), "timeZone": "UTC"} if not event.all_day else {"date": event.end.date().isoformat()},
            "recurrence": event.recurrence,
            "attendees": [{"email": a} for a in event.attendees],
            "reminders": {"overrides": event.reminders, "useDefault": False} if event.reminders else {"useDefault": True},
            "status": event.status,
            "transparency": event.transparency,
            "colorId": event.color_id,
        }

        try:
            created = self._service.events().insert(calendarId=calendar_id, body=body).execute()
            return self._parse_event(created)
        except Exception as e:
            logger.error(f"Create event failed: {e}")
            return None

    async def update_event(self, event: CalendarEvent, calendar_id: str = "primary") -> CalendarEvent | None:
        """Update event."""
        if not self._service:
            return None

        body = {
            "summary": event.summary,
            "description": event.description,
            "location": event.location,
            "start": {"dateTime": event.start.isoformat(), "timeZone": "UTC"} if not event.all_day else {"date": event.start.date().isoformat()},
            "end": {"dateTime": event.end.isoformat(), "timeZone": "UTC"} if not event.all_day else {"date": event.end.date().isoformat()},
            "recurrence": event.recurrence,
            "attendees": [{"email": a} for a in event.attendees],
            "reminders": {"overrides": event.reminders, "useDefault": False} if event.reminders else {"useDefault": True},
        }

        try:
            updated = self._service.events().update(calendarId=calendar_id, eventId=event.id, body=body).execute()
            return self._parse_event(updated)
        except Exception as e:
            logger.error(f"Update event failed: {e}")
            return None

    async def delete_event(self, event_id: str, calendar_id: str = "primary") -> bool:
        """Delete event."""
        if not self._service:
            return False
        try:
            self._service.events().delete(calendarId=calendar_id, eventId=event_id).execute()
            return True
        except Exception as e:
            logger.error(f"Delete event failed: {e}")
            return False

    async def get_free_busy(
        self,
        time_min: datetime.datetime,
        time_max: datetime.datetime,
        calendars: list[str] | None = None,
    ) -> dict:
        """Get free/busy information."""
        if not self._service:
            return {}

        calendars = calendars or ["primary"]
        body = {
            "timeMin": time_min.isoformat(),
            "timeMax": time_max.isoformat(),
            "items": [{"id": cal} for cal in calendars],
        }

        try:
            result = self._service.freebusy().query(body=body).execute()
            return result.get("calendars", {})
        except Exception as e:
            logger.error(f"Free/busy failed: {e}")
            return {}


class OutlookCalendarClient:
    """Microsoft Outlook/Graph API calendar client."""

    def __init__(self, client_id: str = "", client_secret: str = "", tenant_id: str = "", token_file: str = ""):
        self.client_id = client_id
        self.client_secret = client_secret
        self.tenant_id = tenant_id
        self.token_file = token_file
        self._token = None
        self._session: aiohttp.ClientSession | None = None
        self.GRAPH_URL = "https://graph.microsoft.com/v1.0"

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def initialize(self) -> bool:
        """Initialize with token."""
        if os.path.exists(self.token_file):
            with open(self.token_file) as f:
                self._token = json.load(f)
        return self._token is not None

    async def _ensure_token(self) -> bool:
        if not self._token or time.time() >= self._token.get("expires_at", 0):
            return await self._refresh_token()
        return True

    async def _refresh_token(self) -> bool:
        if not self.client_id or not self.client_secret:
            return False
        try:
            session = await self._get_session()
            data = {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "grant_type": "refresh_token",
                "refresh_token": self._token.get("refresh_token"),
                "scope": "https://graph.microsoft.com/Calendars.ReadWrite",
            }
            async with session.post(
                f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/token",
                data=data,
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    self._token["access_token"] = data["access_token"]
                    self._token["expires_at"] = time.time() + data["expires_in"] - 60
                    with open(self.token_file, "w") as f:
                        json.dump(self._token, f)
                    return True
        except Exception as e:
            logger.error(f"Token refresh failed: {e}")
        return False

    async def _request(self, method: str, endpoint: str, json: dict | None = None) -> dict:
        if not await self._ensure_token():
            return {"success": False, "error": "No valid token"}

        session = await self._get_session()
        headers = {
            "Authorization": f"Bearer {self._token['access_token']}",
            "Content-Type": "application/json",
        }

        async with session.request(method, f"{self.GRAPH_URL}{endpoint}", headers=headers, json=json) as resp:
            if resp.status >= 400:
                return {"success": False, "error": await resp.text()}
            return await resp.json()

    async def list_calendars(self) -> list[dict]:
        result = await self._request("GET", "/me/calendars")
        return result.get("value", [])

    async def list_events(
        self,
        calendar_id: str = "primary",
        start: datetime.datetime | None = None,
        end: datetime.datetime | None = None,
        max_results: int = 50,
    ) -> list[CalendarEvent]:
        start = start or datetime.datetime.now(datetime.timezone.utc)
        end = end or (start + datetime.timedelta(days=30))

        params = {
            "$filter": f"start/dateTime ge '{start.isoformat()}' and end/dateTime le '{end.isoformat()}'",
            "$orderby": "start/dateTime",
            "$top": max_results,
        }
        query = "&".join(f"{k}={v}" for k, v in params.items())
        result = await self._request("GET", f"/me/calendars/{calendar_id}/events?{query}")

        events = []
        for item in result.get("value", []):
            events.append(CalendarEvent(
                id=item.get("id", ""),
                summary=item.get("subject", ""),
                description=item.get("bodyPreview", ""),
                location=item.get("location", {}).get("displayName", ""),
                start=datetime.datetime.fromisoformat(item["start"]["dateTime"].replace("Z", "+00:00")),
                end=datetime.datetime.fromisoformat(item["end"]["dateTime"].replace("Z", "+00:00")),
                all_day=item.get("isAllDay", False),
                attendees=[a["emailAddress"]["address"] for a in item.get("attendees", [])],
                calendar_id=calendar_id,
            ))
        return events

    async def create_event(self, event: CalendarEvent, calendar_id: str = "primary") -> CalendarEvent | None:
        body = {
            "subject": event.summary,
            "body": {"contentType": "HTML", "content": event.description},
            "start": {"dateTime": event.start.isoformat(), "timeZone": "UTC"},
            "end": {"dateTime": event.end.isoformat(), "timeZone": "UTC"},
            "location": {"displayName": event.location},
            "attendees": [{"emailAddress": {"address": a}, "type": "required"} for a in event.attendees],
        }
        result = await self._request("POST", f"/me/calendars/{calendar_id}/events", body)
        if result.get("id"):
            return CalendarEvent.from_dict(result)
        return None

    async def update_event(self, event: CalendarEvent, calendar_id: str = "primary") -> CalendarEvent | None:
        body = {
            "subject": event.summary,
            "body": {"contentType": "HTML", "content": event.description},
            "start": {"dateTime": event.start.isoformat(), "timeZone": "UTC"},
            "end": {"dateTime": event.end.isoformat(), "timeZone": "UTC"},
            "location": {"displayName": event.location},
        }
        result = await self._request("PATCH", f"/me/calendars/{calendar_id}/events/{event.id}", body)
        return CalendarEvent.from_dict(result) if result.get("id") else None

    async def delete_event(self, event_id: str, calendar_id: str = "primary") -> bool:
        result = await self._request("DELETE", f"/me/calendars/{calendar_id}/events/{event_id}")
        return result.get("success", False)

    async def get_free_busy(
        self,
        start: datetime.datetime,
        end: datetime.datetime,
        calendars: list[str] | None = None,
    ) -> dict:
        calendars = calendars or ["primary"]
        body = {
            "schedules": calendars,
            "startTime": {"dateTime": start.isoformat(), "timeZone": "UTC"},
            "endTime": {"dateTime": end.isoformat(), "timeZone": "UTC"},
            "availabilityViewInterval": 30,
        }
        result = await self._request("POST", "/me/calendar/getSchedule", body)
        return result.get("value", {})


class CalDAVClient:
    """CalDAV calendar client."""

    def __init__(self, url: str, username: str, password: str):
        self.url = url
        self.username = username
        self.password = password
        self._client = None

    async def initialize(self) -> bool:
        try:
            import caldav
            self._client = caldav.DAVClient(self.url, username=self.username, password=self.password)
            principal = self._client.principal()
            self._calendars = principal.calendars()
            return len(self._calendars) > 0
        except ImportError:
            logger.warning("caldav not installed")
            return False
        except Exception as e:
            logger.error(f"CalDAV init failed: {e}")
            return False

    async def list_calendars(self) -> list[dict]:
        return self.get_calendars()

    def get_calendars(self) -> list[dict]:
        return [{"id": str(cal.url), "name": cal.name, "description": getattr(cal, "description", "")} for cal in getattr(self, "_calendars", [])]

    async def list_events(
        self,
        calendar_url: str,
        start: datetime.datetime,
        end: datetime.datetime,
        max_results: int = 50,
        query: str | None = None,
    ) -> list[CalendarEvent]:
        calendar = self._client.calendar(url=calendar_url)
        events = calendar.date_search(start, end)
        results = []
        for event in events:
            vevent = event.vobject_instance.vevent
            summary = vevent.summary.value
            if query and query.lower() not in summary.lower():
                continue
            results.append(CalendarEvent(
                id=vevent.uid.value,
                summary=summary,
                description=getattr(vevent, "description", "").value if hasattr(vevent, "description") else "",
                location=getattr(vevent, "location", "").value if hasattr(vevent, "location") else "",
                start=vevent.dtstart.value if hasattr(vevent.dtstart.value, "tzinfo") else datetime.datetime.combine(vevent.dtstart.value, datetime.time.min),
                end=vevent.dtend.value if hasattr(vevent.dtend.value, "tzinfo") else datetime.datetime.combine(vevent.dtend.value, datetime.time.min),
                all_day=not hasattr(vevent.dtstart.value, "hour"),
            ))
            if len(results) >= max_results:
                break
        return results

    async def create_event(self, event: CalendarEvent, calendar_url: str) -> CalendarEvent | None:
        calendar = self._client.calendar(url=calendar_url)
        new_event = calendar.add_event(
            dtstart=event.start,
            dtend=event.end,
            summary=event.summary,
            description=event.description,
            location=event.location,
        )
        if hasattr(new_event, "vobject_instance") and hasattr(new_event.vobject_instance, "vevent"):
            event.id = new_event.vobject_instance.vevent.uid.value
        return event


# =============================================================================
# CALENDAR PLUGIN
# =============================================================================

class CalendarPlugin(BasePlugin, PluginToolMixin):
    """Calendar integration plugin."""

    def __init__(self, config: dict | None = None, tool_registry: ToolRegistry | None = None):
        super().__init__(config, tool_registry)
        self.provider = self.config.get("provider", "google")

        if self.provider == "google":
            self.client = GoogleCalendarClient(
                credentials_file=self.config.get("credentials_file", ""),
                token_file=self.config.get("token_file", ""),
            )
        elif self.provider == "outlook":
            self.client = OutlookCalendarClient(
                client_id=self.config.get("client_id", ""),
                client_secret=self.config.get("client_secret", ""),
                tenant_id=self.config.get("tenant_id", ""),
                token_file=self.config.get("token_file", ""),
            )
        elif self.provider == "caldav":
            self.client = CalDAVClient(
                url=self.config.get("url", ""),
                username=self.config.get("username", ""),
                password=self.config.get("password", ""),
            )
        else:
            self.client = None

    def get_manifest(self) -> PluginManifest:
        return PluginManifest(
            name="calendar",
            version="1.0.0",
            description="Calendar integration for Google Calendar, Outlook, and CalDAV",
            author="JARVIS OMEGA Team",
            keywords=["calendar", "google", "outlook", "caldav", "events", "scheduling"],
            config_schema={
                "type": "object",
                "properties": {
                    "provider": {"type": "string", "default": "google"},
                    "credentials_file": {"type": "string"},
                    "token_file": {"type": "string"},
                    "client_id": {"type": "string"},
                    "client_secret": {"type": "string"},
                    "tenant_id": {"type": "string"},
                    "url": {"type": "string"},
                    "username": {"type": "string"},
                    "password": {"type": "string"},
                },
            },
            required_permissions=["network", "calendar"],
        )

    async def initialize(self) -> bool:
        if not self.client:
            return False
        return await self.client.initialize()

    async def shutdown(self) -> None:
        pass

    def register_tools(self, registry: ToolRegistry) -> None:
        """Register calendar tools."""

        async def calendar_list(params: dict) -> dict:
            calendars = await self.client.list_calendars()
            return {"success": True, "calendars": calendars}

        async def calendar_events(params: dict) -> dict:
            calendar_id = params.get("calendar_id", "primary")
            days = params.get("days", 30)
            max_results = params.get("max_results", 50)
            query = params.get("query")

            start = datetime.datetime.now(datetime.timezone.utc)
            end = start + datetime.timedelta(days=days)

            events = await self.client.list_events(calendar_id, start, end, max_results, query)
            return {"success": True, "events": [e.to_dict() for e in events], "count": len(events)}

        async def calendar_get_event(params: dict) -> dict:
            event_id = params.get("event_id", "")
            calendar_id = params.get("calendar_id", "primary")
            if not event_id:
                return {"success": False, "error": "event_id required"}

            event = await self.client.get_event(event_id, calendar_id)
            return {"success": True, "event": event.to_dict()} if event else {"success": False, "error": "Not found"}

        async def calendar_create_event(params: dict) -> dict:
            calendar_id = params.get("calendar_id", "primary")
            summary = params.get("summary", "")
            description = params.get("description", "")
            location = params.get("location", "")
            start = params.get("start")
            end = params.get("end")
            all_day = params.get("all_day", False)
            attendees = params.get("attendees", [])
            reminders = params.get("reminders", [])

            if not summary or not start or not end:
                return {"success": False, "error": "summary, start, end required"}

            start_dt = datetime.datetime.fromisoformat(start) if isinstance(start, str) else start
            end_dt = datetime.datetime.fromisoformat(end) if isinstance(end, str) else end

            event = CalendarEvent(
                summary=summary,
                description=description,
                location=location,
                start=start_dt,
                end=end_dt,
                all_day=all_day,
                attendees=attendees,
                reminders=reminders,
            )

            created = await self.client.create_event(event, calendar_id)
            return {"success": True, "event": created.to_dict()} if created else {"success": False, "error": "Creation failed"}

        async def calendar_update_event(params: dict) -> dict:
            event_id = params.get("event_id", "")
            calendar_id = params.get("calendar_id", "primary")
            if not event_id:
                return {"success": False, "error": "event_id required"}

            existing = await self.client.get_event(event_id, calendar_id)
            if not existing:
                return {"success": False, "error": "Event not found"}

            # Update fields
            for key, value in params.items():
                if key in ["summary", "description", "location", "all_day"] and value is not None:
                    setattr(existing, key, value)
                elif key in ["start", "end"] and value is not None:
                    setattr(existing, key, datetime.datetime.fromisoformat(value) if isinstance(value, str) else value)
                elif key == "attendees" and value is not None:
                    existing.attendees = value
                elif key == "reminders" and value is not None:
                    existing.reminders = value

            updated = await self.client.update_event(existing, calendar_id)
            return {"success": True, "event": updated.to_dict()} if updated else {"success": False, "error": "Update failed"}

        async def calendar_delete_event(params: dict) -> dict:
            event_id = params.get("event_id", "")
            calendar_id = params.get("calendar_id", "primary")
            if not event_id:
                return {"success": False, "error": "event_id required"}

            success = await self.client.delete_event(event_id, calendar_id)
            return {"success": success}

        async def calendar_free_busy(params: dict) -> dict:
            days = params.get("days", 7)
            calendars = params.get("calendars")

            start = datetime.datetime.now(datetime.timezone.utc)
            end = start + datetime.timedelta(days=days)

            freebusy = await self.client.get_free_busy(start, end, calendars)
            return {"success": True, "free_busy": freebusy}

        async def calendar_search(params: dict) -> dict:
            query = params.get("query", "")
            calendar_id = params.get("calendar_id", "primary")
            days = params.get("days", 30)
            max_results = params.get("max_results", 50)

            if not query:
                return {"success": False, "error": "query required"}

            events = await self.client.list_events(calendar_id, max_results=max_results)
            query_lower = query.lower()
            filtered = [
                e for e in events
                if query_lower in e.summary.lower() or query_lower in e.description.lower()
            ]
            return {"success": True, "events": [e.to_dict() for e in filtered], "count": len(filtered)}

        async def calendar_upcoming(params: dict) -> dict:
            hours = params.get("hours", 24)
            calendar_id = params.get("calendar_id", "primary")

            start = datetime.datetime.now(datetime.timezone.utc)
            end = start + datetime.timedelta(hours=hours)

            events = await self.client.list_events(calendar_id, start, end, max_results=20)
            return {"success": True, "events": [e.to_dict() for e in events], "count": len(events)}

        async def calendar_today(params: dict) -> dict:
            calendar_id = params.get("calendar_id", "primary")
            today = datetime.datetime.now(datetime.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            tomorrow = today + datetime.timedelta(days=1)

            events = await self.client.list_events(calendar_id, today, tomorrow, max_results=50)
            return {"success": True, "events": [e.to_dict() for e in events], "count": len(events)}

        async def calendar_week(params: dict) -> dict:
            calendar_id = params.get("calendar_id", "primary")
            start = datetime.datetime.now(datetime.timezone.utc)
            # Start of week (Monday)
            start = start - datetime.timedelta(days=start.weekday())
            start = start.replace(hour=0, minute=0, second=0, microsecond=0)
            end = start + datetime.timedelta(days=7)

            events = await self.client.list_events(calendar_id, start, end, max_results=100)
            return {"success": True, "events": [e.to_dict() for e in events], "count": len(events)}

        tools = [
            ("calendar_list", calendar_list, "List calendars", []),
            ("calendar_events", calendar_events, "List events", [
                ToolParameter("calendar_id", "string", "Calendar ID", default="primary"),
                ToolParameter("days", "integer", "Days ahead", default=30),
                ToolParameter("max_results", "integer", "Max results", default=50),
                ToolParameter("query", "string", "Search query"),
            ]),
            ("calendar_get_event", calendar_get_event, "Get event by ID", [
                ToolParameter("event_id", "string", "Event ID", required=True),
                ToolParameter("calendar_id", "string", "Calendar ID", default="primary"),
            ]),
            ("calendar_create_event", calendar_create_event, "Create event", [
                ToolParameter("calendar_id", "string", "Calendar ID", default="primary"),
                ToolParameter("summary", "string", "Event title", required=True),
                ToolParameter("description", "string", "Event description"),
                ToolParameter("location", "string", "Event location"),
                ToolParameter("start", "string", "Start time (ISO format)", required=True),
                ToolParameter("end", "string", "End time (ISO format)", required=True),
                ToolParameter("all_day", "boolean", "All day event", default=False),
                ToolParameter("attendees", "array", "Attendee emails"),
                ToolParameter("reminders", "array", "Reminder minutes before"),
            ]),
            ("calendar_update_event", calendar_update_event, "Update event", [
                ToolParameter("event_id", "string", "Event ID", required=True),
                ToolParameter("calendar_id", "string", "Calendar ID", default="primary"),
                ToolParameter("summary", "string", "Event title"),
                ToolParameter("description", "string", "Description"),
                ToolParameter("location", "string", "Location"),
                ToolParameter("start", "string", "Start time (ISO)"),
                ToolParameter("end", "string", "End time (ISO)"),
                ToolParameter("all_day", "boolean", "All day"),
                ToolParameter("attendees", "array", "Attendees"),
                ToolParameter("reminders", "array", "Reminders"),
            ]),
            ("calendar_delete_event", calendar_delete_event, "Delete event", [
                ToolParameter("event_id", "string", "Event ID", required=True),
                ToolParameter("calendar_id", "string", "Calendar ID", default="primary"),
            ]),
            ("calendar_free_busy", calendar_free_busy, "Check free/busy", [
                ToolParameter("days", "integer", "Days ahead", default=7),
                ToolParameter("calendars", "array", "Calendar IDs"),
            ]),
            ("calendar_search", calendar_search, "Search events", [
                ToolParameter("query", "string", "Search query", required=True),
                ToolParameter("calendar_id", "string", "Calendar ID", default="primary"),
                ToolParameter("days", "integer", "Days ahead", default=30),
                ToolParameter("max_results", "integer", "Max results", default=50),
            ]),
            ("calendar_upcoming", calendar_upcoming, "Get upcoming events", [
                ToolParameter("hours", "integer", "Hours ahead", default=24),
                ToolParameter("calendar_id", "string", "Calendar ID", default="primary"),
            ]),
            ("calendar_today", calendar_today, "Get today's events", [
                ToolParameter("calendar_id", "string", "Calendar ID", default="primary"),
            ]),
            ("calendar_week", calendar_week, "Get this week's events", [
                ToolParameter("calendar_id", "string", "Calendar ID", default="primary"),
            ]),
        ]

        for name, func, desc, params in tools:
            metadata = ToolMetadata(
                name=name,
                description=desc,
                category="calendar",
                parameters=params,
                returns={"type": "object"},
                sandboxed=True,
                requires_approval=False,
                tags=["calendar", "scheduling", "events"],
            )
            registry.register(name, func, metadata)


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "CalendarPlugin",
    "GoogleCalendarClient",
    "OutlookCalendarClient",
    "CalDAVClient",
    "CalendarEvent",
    "CalendarConfig",
    "register_calendar_plugin",
]