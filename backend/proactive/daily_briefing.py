"""
JARVIS OMEGA - Daily Briefing
==============================
Automated daily briefing generation with calendar, weather,
tasks, news, and personalized insights.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Optional

logger = logging.getLogger("jarvis.proactive.daily_briefing")


# =============================================================================
# BRIEFING TYPES
# =============================================================================

class BriefingFormat(Enum):
    FULL = "full"           # Complete briefing
    SUMMARY = "summary"     # Key points only
    VOICE = "voice"         # Optimized for TTS
    MINIMAL = "minimal"     # Just critical items


@dataclass
class CalendarEvent:
    event_id: str
    title: str
    start_time: float
    end_time: float
    location: str = ""
    description: str = ""
    attendees: list[str] = field(default_factory=list)
    is_all_day: bool = False


@dataclass
class WeatherInfo:
    location: str
    current_temp: float
    high_temp: float
    low_temp: float
    condition: str
    humidity: int
    wind_speed: float
    precipitation_chance: int
    forecast: list[dict] = field(default_factory=list)


@dataclass
class NewsItem:
    title: str
    summary: str
    source: str
    url: str
    category: str
    published_at: float
    relevance_score: float = 0.0


@dataclass
class TaskSummary:
    total: int
    completed: int
    pending: int
    overdue: int
    high_priority: list[dict] = field(default_factory=list)


@dataclass
class DailyBriefing:
    briefing_id: str
    date: str  # YYYY-MM-DD
    generated_at: float
    format: BriefingFormat
    greeting: str
    weather: WeatherInfo | None = None
    calendar: list[CalendarEvent] = field(default_factory=list)
    tasks: TaskSummary | None = None
    news: list[NewsItem] = field(default_factory=list)
    insights: list[str] = field(default_factory=list)
    reminders: list[str] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    voice_script: str = ""


# =============================================================================
# DATA PROVIDERS
# =============================================================================

class CalendarProvider:
    """Calendar data provider."""

    async def get_events(self, date: datetime, user_id: str) -> list[CalendarEvent]:
        # In production, integrate with Google Calendar, Outlook, CalDAV, etc.
        # For now, return mock data
        events = []

        # Example events for the day
        base_time = date.replace(hour=9, minute=0, second=0, microsecond=0).timestamp()

        mock_events = [
            {"title": "Team Standup", "start": base_time, "duration": 30, "location": "Conference Room A"},
            {"title": "Project Review", "start": base_time + 7200, "duration": 60, "location": "Zoom"},
            {"title": "Client Call", "start": base_time + 14400, "duration": 45, "location": "Phone"},
        ]

        for i, evt in enumerate(mock_events):
            events.append(CalendarEvent(
                event_id=f"evt_{i}",
                title=evt["title"],
                start_time=evt["start"],
                end_time=evt["start"] + evt["duration"] * 60,
                location=evt["location"],
            ))

        return events


class WeatherProvider:
    """Weather data provider."""

    async def get_weather(self, location: str) -> WeatherInfo:
        # In production, use OpenWeatherMap, WeatherAPI, etc.
        # For now, return mock data
        return WeatherInfo(
            location=location,
            current_temp=22.5,
            high_temp=26.0,
            low_temp=18.0,
            condition="Partly Cloudy",
            humidity=65,
            wind_speed=12.0,
            precipitation_chance=20,
            forecast=[
                {"time": "09:00", "temp": 20, "condition": "Sunny"},
                {"time": "12:00", "temp": 24, "condition": "Partly Cloudy"},
                {"time": "15:00", "temp": 26, "condition": "Cloudy"},
                {"time": "18:00", "temp": 23, "condition": "Light Rain"},
            ],
        )


class NewsProvider:
    """News data provider."""

    async def get_news(self, categories: list[str], limit: int = 10) -> list[NewsItem]:
        # In production, use NewsAPI, RSS feeds, etc.
        news = []

        mock_news = [
            {"title": "AI Breakthrough in Medical Diagnosis", "category": "technology", "source": "TechCrunch"},
            {"title": "Global Markets React to Fed Decision", "category": "business", "source": "Reuters"},
            {"title": "New Climate Agreement Signed", "category": "world", "source": "BBC"},
        ]

        for i, item in enumerate(mock_news):
            if item["category"] in categories or not categories:
                news.append(NewsItem(
                    title=item["title"],
                    summary=f"Summary of {item['title']}...",
                    source=item["source"],
                    url=f"https://example.com/news/{i}",
                    category=item["category"],
                    published_at=time.time() - 3600 * i,
                    relevance_score=0.8,
                ))

        return news[:limit]


class TaskProvider:
    """Task data provider."""

    async def get_summary(self, user_id: str) -> TaskSummary:
        # In production, integrate with task manager
        return TaskSummary(
            total=12,
            completed=8,
            pending=4,
            overdue=1,
            high_priority=[
                {"title": "Finish project proposal", "due": "today"},
                {"title": "Review pull requests", "due": "today"},
            ],
        )


# =============================================================================
# BRIEFING GENERATOR
# =============================================================================

class DailyBriefingGenerator:
    """Generate personalized daily briefings."""

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self.calendar = CalendarProvider()
        self.weather = WeatherProvider()
        self.news = NewsProvider()
        self.tasks = TaskProvider()

        # User preferences
        self._user_prefs: dict[str, dict] = {}
        self._briefing_history: list[DailyBriefing] = []

    def set_user_preferences(self, user_id: str, prefs: dict) -> None:
        self._user_prefs[user_id] = prefs

    async def generate(
        self,
        user_id: str,
        date: datetime | None = None,
        format: BriefingFormat = BriefingFormat.FULL,
    ) -> DailyBriefing:
        """Generate daily briefing for user."""
        date = date or datetime.now()
        prefs = self._user_prefs.get(user_id, {})

        briefing = DailyBriefing(
            briefing_id=f"briefing_{user_id}_{date.strftime('%Y%m%d')}",
            date=date.strftime("%Y-%m-%d"),
            generated_at=time.time(),
            format=format,
            greeting=self._generate_greeting(user_id, date),
        )

        # Parallel data fetching
        tasks = []

        if prefs.get("include_weather", True):
            location = prefs.get("location", "Current Location")
            tasks.append(("weather", self.weather.get_weather(location)))

        if prefs.get("include_calendar", True):
            tasks.append(("calendar", self.calendar.get_events(date, user_id)))

        if prefs.get("include_tasks", True):
            tasks.append(("tasks", self.tasks.get_summary(user_id)))

        if prefs.get("include_news", True):
            categories = prefs.get("news_categories", ["technology", "business", "science"])
            tasks.append(("news", self.news.get_news(categories, limit=prefs.get("news_limit", 5))))

        # Execute in parallel
        results = {}
        for name, coro in tasks:
            try:
                results[name] = await coro
            except Exception as e:
                logger.error(f"Briefing data fetch failed for {name}: {e}")
                results[name] = None

        # Populate briefing
        briefing.weather = results.get("weather")
        briefing.calendar = results.get("calendar", [])
        briefing.tasks = results.get("tasks")
        briefing.news = results.get("news", [])

        # Generate insights
        briefing.insights = self._generate_insights(briefing, prefs)

        # Generate reminders
        briefing.reminders = self._generate_reminders(briefing, prefs)

        # Generate voice script if needed
        if format in [BriefingFormat.VOICE, BriefingFormat.FULL]:
            briefing.voice_script = self._generate_voice_script(briefing)

        # Store in history
        self._briefing_history.append(briefing)
        if len(self._briefing_history) > 100:
            self._briefing_history = self._briefing_history[-100:]

        return briefing

    def _generate_greeting(self, user_id: str, date: datetime) -> str:
        hour = date.hour
        prefs = self._user_prefs.get(user_id, {})
        name = prefs.get("name", "sir")

        if 5 <= hour < 12:
            return f"Good morning, {name}."
        elif 12 <= hour < 17:
            return f"Good afternoon, {name}."
        elif 17 <= hour < 22:
            return f"Good evening, {name}."
        else:
            return f"Working late, {name}?"

    def _generate_insights(self, briefing: DailyBriefing, prefs: dict) -> list[str]:
        insights = []

        # Calendar insights
        if briefing.calendar:
            meeting_count = len(briefing.calendar)
            if meeting_count > 5:
                insights.append(f"Heavy meeting day: {meeting_count} meetings scheduled.")
            elif meeting_count == 0:
                insights.append("No meetings today - good focus time available.")

        # Task insights
        if briefing.tasks:
            if briefing.tasks.overdue > 0:
                insights.append(f"{briefing.tasks.overdue} overdue task(s) need attention.")
            completion_rate = briefing.tasks.completed / max(1, briefing.tasks.total) * 100
            if completion_rate > 80:
                insights.append(f"Great progress: {completion_rate:.0f}% task completion rate.")

        # Weather insights
        if briefing.weather:
            if briefing.weather.precipitation_chance > 50:
                insights.append(f"Rain likely today ({briefing.weather.precipitation_chance}%) - carry an umbrella.")
            if briefing.weather.high_temp > 30:
                insights.append(f"Hot day ahead ({briefing.weather.high_temp:.0f}°C) - stay hydrated.")

        # Time-based insights
        hour = datetime.now().hour
        if hour < 8:
            insights.append("Early start - consider tackling your most important task first.")
        elif hour > 20:
            insights.append("Late evening - wrapping up for the day?")

        return insights[:5]  # Limit to 5 insights

    def _generate_reminders(self, briefing: DailyBriefing, prefs: dict) -> list[str]:
        reminders = []

        # Upcoming meetings in next hour
        now = time.time()
        for event in briefing.calendar:
            if 0 < event.start_time - now < 3600:
                reminders.append(f"Meeting soon: {event.title} at {datetime.fromtimestamp(event.start_time).strftime('%H:%M')}")

        # Overdue tasks
        if briefing.tasks and briefing.tasks.overdue > 0:
            reminders.append(f"{briefing.tasks.overdue} overdue task(s)")

        # Health reminders
        if prefs.get("health_reminders", True):
            reminders.append("Take a 5-minute break every hour")
            reminders.append("Stay hydrated - drink water regularly")

        return reminders[:5]

    def _generate_voice_script(self, briefing: DailyBriefing) -> str:
        """Generate TTS-optimized script."""
        parts = [briefing.greeting]

        if briefing.weather:
            w = briefing.weather
            parts.append(f"Currently {w.current_temp:.0f} degrees with {w.condition.lower()}. "
                        f"High of {w.high_temp:.0f}, low of {w.low_temp:.0f}. "
                        f"Rain chance: {w.precipitation_chance} percent.")

        if briefing.calendar:
            parts.append(f"You have {len(briefing.calendar)} meetings today.")
            for evt in briefing.calendar[:3]:
                time_str = datetime.fromtimestamp(evt.start_time).strftime("%I:%M %p")
                parts.append(f"{evt.title} at {time_str}")

        if briefing.tasks:
            t = briefing.tasks
            parts.append(f"Tasks: {t.completed} completed, {t.pending} pending.")
            if t.overdue:
                parts.append(f"{t.overdue} overdue.")

        if briefing.insights:
            parts.append("Insights: " + "; ".join(briefing.insights[:3]))

        if briefing.news:
            parts.append(f"Top news: {briefing.news[0].title}")

        parts.append("Have a productive day!")

        return " ".join(parts)

    def get_history(self, user_id: str, limit: int = 10) -> list[DailyBriefing]:
        return self._briefing_history[-limit:]


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_briefing: DailyBriefingGenerator | None = None


def get_daily_briefing(config: dict | None = None) -> DailyBriefingGenerator:
    global _global_briefing
    if _global_briefing is None:
        _global_briefing = DailyBriefingGenerator(config)
    return _global_briefing


async def init_daily_briefing(config: dict | None = None) -> DailyBriefingGenerator:
    return get_daily_briefing(config)


async def shutdown_daily_briefing() -> None:
    global _global_briefing
    _global_briefing = None


__all__ = [
    "DailyBriefingGenerator",
    "DailyBriefing",
    "BriefingFormat",
    "CalendarEvent",
    "WeatherInfo",
    "NewsItem",
    "TaskSummary",
    "CalendarProvider",
    "WeatherProvider",
    "NewsProvider",
    "TaskProvider",
    "get_daily_briefing",
    "init_daily_briefing",
    "shutdown_daily_briefing",
]