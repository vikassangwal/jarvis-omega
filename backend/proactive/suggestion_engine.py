"""
JARVIS OMEGA - Proactive Suggestion Engine
===========================================
Intelligent contextual suggestions based on user patterns,
system state, time, and learned preferences.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional

logger = logging.getLogger("jarvis.proactive.suggestion_engine")


# =============================================================================
# SUGGESTION TYPES
# =============================================================================

class SuggestionType(Enum):
    ACTION = "action"           # Suggest an action to take
    AUTOMATION = "automation"   # Suggest automating a repeated task
    OPTIMIZATION = "optimization"  # Suggest system optimization
    REMINDER = "reminder"       # Time-based reminder
    INSIGHT = "insight"         # Data-driven insight
    SECURITY = "security"       # Security recommendation
    PRODUCTIVITY = "productivity"  # Productivity tip
    HEALTH = "health"           # Health/wellness suggestion


class SuggestionPriority(Enum):
    LOW = 0
    NORMAL = 1
    HIGH = 2
    URGENT = 3


@dataclass
class Suggestion:
    """A proactive suggestion."""
    suggestion_id: str
    type: SuggestionType
    priority: SuggestionPriority
    title: str
    description: str
    action: str | None = None  # Action to execute if accepted
    action_params: dict = field(default_factory=dict)
    context: dict = field(default_factory=dict)
    confidence: float = 0.0
    created_at: float = field(default_factory=time.time)
    expires_at: float | None = None
    dismissed: bool = False
    accepted: bool = False
    metadata: dict = field(default_factory=dict)


@dataclass
class UserContext:
    """Current user context for suggestions."""
    user_id: str
    current_activity: str | None = None
    time_of_day: int = 0  # hour 0-23
    day_of_week: int = 0  # 0=Monday
    location: str | None = None
    device_state: dict = field(default_factory=dict)
    recent_actions: list[str] = field(default_factory=list)
    preferences: dict = field(default_factory=dict)
    goals: list[str] = field(default_factory=list)


# =============================================================================
# SUGGESTION GENERATORS
# =============================================================================

class SuggestionGenerator:
    """Base class for suggestion generators."""

    def __init__(self, engine: 'SuggestionEngine'):
        self.engine = engine

    async def generate(self, context: UserContext) -> list[Suggestion]:
        raise NotImplementedError


class TimeBasedGenerator(SuggestionGenerator):
    """Generate suggestions based on time patterns."""

    async def generate(self, context: UserContext) -> list[Suggestion]:
        suggestions = []
        hour = context.time_of_day

        # Morning routine (6-9 AM)
        if 6 <= hour <= 9:
            suggestions.append(Suggestion(
                suggestion_id=f"morning_briefing_{int(time.time())}",
                type=SuggestionType.ACTION,
                priority=SuggestionPriority.NORMAL,
                title="Good morning! Daily briefing ready",
                description="Your personalized daily briefing with calendar, weather, and priorities is ready.",
                action="daily_briefing",
                action_params={"format": "full"},
                context={"time": "morning"},
                confidence=0.8,
            ))

        # Lunch break (12-1 PM)
        if hour == 12:
            suggestions.append(Suggestion(
                suggestion_id=f"lunch_break_{int(time.time())}",
                type=SuggestionType.HEALTH,
                priority=SuggestionPriority.LOW,
                title="Time for a break",
                description="Consider taking a lunch break. Would you like me to set a timer?",
                action="set_timer",
                action_params={"minutes": 60, "label": "Lunch break"},
                context={"time": "lunch"},
                confidence=0.7,
            ))

        # Afternoon slump (2-3 PM)
        if 14 <= hour <= 15:
            suggestions.append(Suggestion(
                suggestion_id=f"afternoon_energy_{int(time.time())}",
                type=SuggestionType.HEALTH,
                priority=SuggestionPriority.LOW,
                title="Afternoon energy dip detected",
                description="Consider a short walk, stretch, or hydration break.",
                action="wellness_break",
                action_params={"type": "stretch"},
                context={"time": "afternoon"},
                confidence=0.6,
            ))

        # End of day (5-6 PM)
        if 17 <= hour <= 18:
            suggestions.append(Suggestion(
                suggestion_id=f"day_wrapup_{int(time.time())}",
                type=SuggestionType.ACTION,
                priority=SuggestionPriority.NORMAL,
                title="End of day wrap-up",
                description="Review completed tasks, plan tomorrow, and update notes.",
                action="day_summary",
                action_params={},
                context={"time": "evening"},
                confidence=0.8,
            ))

        # Late night (after 10 PM)
        if hour >= 22 or hour <= 5:
            suggestions.append(Suggestion(
                suggestion_id=f"late_night_{int(time.time())}",
                type=SuggestionType.HEALTH,
                priority=SuggestionPriority.HIGH,
                title="Late night work detected",
                description="Consider winding down. Blue light filter enabled. Want to schedule shutdown?",
                action="schedule_shutdown",
                action_params={"minutes": 30},
                context={"time": "late_night"},
                confidence=0.7,
            ))

        return suggestions


class PatternBasedGenerator(SuggestionGenerator):
    """Generate suggestions based on user behavior patterns."""

    async def generate(self, context: UserContext) -> list[Suggestion]:
        suggestions = []

        # Check for repeated actions that could be automated
        from collections import Counter
        action_counts = Counter(context.recent_actions[-50:])

        for action, count in action_counts.items():
            if count >= 5:
                suggestions.append(Suggestion(
                    suggestion_id=f"automate_{action}_{int(time.time())}",
                    type=SuggestionType.AUTOMATION,
                    priority=SuggestionPriority.NORMAL,
                    title=f"Automate '{action}'?",
                    description=f"You've performed '{action}' {count} times recently. Want me to create an automation?",
                    action="create_automation",
                    action_params={"action": action, "trigger": "manual"},
                    context={"pattern": action, "count": count},
                    confidence=min(0.9, count / 10),
                ))

        return suggestions


class SystemStateGenerator(SuggestionGenerator):
    """Generate suggestions based on system state."""

    async def generate(self, context: UserContext) -> list[Suggestion]:
        suggestions = []
        device = context.device_state

        # High CPU - suggest closing apps
        if device.get("cpu_percent", 0) > 85:
            suggestions.append(Suggestion(
                suggestion_id=f"high_cpu_{int(time.time())}",
                type=SuggestionType.OPTIMIZATION,
                priority=SuggestionPriority.HIGH,
                title="High CPU usage detected",
                description="System is under heavy load. Want me to identify and close resource-heavy processes?",
                action="optimize_cpu",
                action_params={},
                context={"cpu_percent": device.get("cpu_percent")},
                confidence=0.9,
            ))

        # Low disk space
        if device.get("disk_percent", 0) > 85:
            suggestions.append(Suggestion(
                suggestion_id=f"low_disk_{int(time.time())}",
                type=SuggestionType.OPTIMIZATION,
                priority=SuggestionPriority.HIGH,
                title="Low disk space",
                description=f"Disk usage at {device.get('disk_percent', 0):.0f}%. Want me to clean temp files and identify large files?",
                action="clean_disk",
                action_params={},
                context={"disk_percent": device.get("disk_percent")},
                confidence=0.9,
            ))

        # Battery low
        battery = device.get("battery", {})
        if battery and battery.get("percent", 100) < 20 and not battery.get("plugged", True):
            suggestions.append(Suggestion(
                suggestion_id=f"low_battery_{int(time.time())}",
                type=SuggestionType.ACTION,
                priority=SuggestionPriority.URGENT,
                title="Battery critical",
                description=f"Battery at {battery.get('percent', 0)}%. Enable power saving mode?",
                action="power_save_mode",
                action_params={"enabled": True},
                context={"battery": battery},
                confidence=1.0,
            ))

        return suggestions


class SecurityGenerator(SuggestionGenerator):
    """Generate security-related suggestions."""

    async def generate(self, context: UserContext) -> list[Suggestion]:
        suggestions = []

        # Suggest biometric re-enrollment periodically
        last_enroll = context.preferences.get("last_biometric_enroll", 0)
        if time.time() - last_enroll > 30 * 86400:  # 30 days
            suggestions.append(Suggestion(
                suggestion_id=f"biometric_update_{int(time.time())}",
                type=SuggestionType.SECURITY,
                priority=SuggestionPriority.LOW,
                title="Update biometric profile",
                description="It's been 30+ days since biometric enrollment. Consider updating for better accuracy.",
                action="enroll_biometrics",
                action_params={},
                context={},
                confidence=0.5,
            ))

        # Suggest security audit
        last_audit = context.preferences.get("last_security_audit", 0)
        if time.time() - last_audit > 7 * 86400:  # 7 days
            suggestions.append(Suggestion(
                suggestion_id=f"security_audit_{int(time.time())}",
                type=SuggestionType.SECURITY,
                priority=SuggestionPriority.NORMAL,
                title="Weekly security audit",
                description="Run automated security scan for threats, vulnerabilities, and anomalies.",
                action="security_audit",
                action_params={},
                context={},
                confidence=0.7,
            ))

        return suggestions


class ProductivityGenerator(SuggestionGenerator):
    """Generate productivity suggestions."""

    async def generate(self, context: UserContext) -> list[Suggestion]:
        suggestions = []

        # Focus mode suggestion
        if context.current_activity in ["coding", "writing", "research", "design"]:
            suggestions.append(Suggestion(
                suggestion_id=f"focus_mode_{int(time.time())}",
                type=SuggestionType.PRODUCTIVITY,
                priority=SuggestionPriority.NORMAL,
                title="Enable focus mode?",
                description=f"Deep work detected ({context.current_activity}). Enable focus mode to block distractions?",
                action="focus_mode",
                action_params={"enabled": True, "duration": 90},
                context={"activity": context.current_activity},
                confidence=0.7,
            ))

        # Meeting preparation
        if "meeting" in str(context.recent_actions).lower():
            suggestions.append(Suggestion(
                suggestion_id=f"meeting_prep_{int(time.time())}",
                type=SuggestionType.PRODUCTIVITY,
                priority=SuggestionPriority.NORMAL,
                title="Meeting preparation",
                description="Upcoming meeting detected. Want me to pull relevant documents and create agenda?",
                action="prepare_meeting",
                action_params={},
                context={},
                confidence=0.6,
            ))

        return suggestions


# =============================================================================
# SUGGESTION ENGINE
# =============================================================================

class SuggestionEngine:
    """
    Proactive suggestion engine that generates contextual,
    personalized suggestions based on multiple signals.
    """

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self._generators: list[SuggestionGenerator] = []
        self._suggestions: list[Suggestion] = []
        self._max_suggestions = 100
        self._user_contexts: dict[str, UserContext] = {}
        self._dismissed_ids: set[str] = set()
        self._accepted_ids: set[str] = set()

        # Initialize generators
        self._init_generators()

    def _init_generators(self) -> None:
        self._generators = [
            TimeBasedGenerator(self),
            PatternBasedGenerator(self),
            SystemStateGenerator(self),
            SecurityGenerator(self),
            ProductivityGenerator(self),
        ]

    def add_generator(self, generator: SuggestionGenerator) -> None:
        self._generators.append(generator)

    def set_user_context(self, user_id: str, context: UserContext) -> None:
        self._user_contexts[user_id] = context

    def update_user_context(self, user_id: str, updates: dict) -> None:
        if user_id in self._user_contexts:
            for key, value in updates.items():
                if hasattr(self._user_contexts[user_id], key):
                    setattr(self._user_contexts[user_id], key, value)

    def record_action(self, user_id: str, action: str) -> None:
        if user_id in self._user_contexts:
            ctx = self._user_contexts[user_id]
            ctx.recent_actions.append(action)
            if len(ctx.recent_actions) > 100:
                ctx.recent_actions = ctx.recent_actions[-100:]

    # -------------------------------------------------------------------------
    # GENERATION
    # -------------------------------------------------------------------------

    async def generate_suggestions(
        self,
        user_id: str,
        max_suggestions: int = 10,
    ) -> list[Suggestion]:
        """Generate suggestions for a user."""
        context = self._user_contexts.get(user_id)
        if not context:
            context = UserContext(user_id=user_id)
            self._user_contexts[user_id] = context

        # Update time context
        now = datetime.now()
        context.time_of_day = now.hour
        context.day_of_week = now.weekday()

        all_suggestions = []

        # Run all generators
        for generator in self._generators:
            try:
                suggestions = await generator.generate(context)
                all_suggestions.extend(suggestions)
            except Exception as e:
                logger.error(f"Generator {generator.__class__.__name__} failed: {e}")

        # Filter out dismissed/accepted
        filtered = [
            s for s in all_suggestions
            if s.suggestion_id not in self._dismissed_ids
            and s.suggestion_id not in self._accepted_ids
            and (s.expires_at is None or s.expires_at > time.time())
        ]

        # Sort by priority and confidence
        filtered.sort(
            key=lambda s: (s.priority.value, s.confidence),
            reverse=True
        )

        # Limit
        result = filtered[:max_suggestions]

        # Store
        for s in result:
            self._suggestions.append(s)
        if len(self._suggestions) > self._max_suggestions:
            self._suggestions = self._suggestions[-self._max_suggestions:]

        return result

    # -------------------------------------------------------------------------
    # FEEDBACK
    # -------------------------------------------------------------------------

    def dismiss(self, suggestion_id: str) -> bool:
        self._dismissed_ids.add(suggestion_id)
        for s in self._suggestions:
            if s.suggestion_id == suggestion_id:
                s.dismissed = True
                return True
        return False

    def accept(self, suggestion_id: str) -> bool:
        self._accepted_ids.add(suggestion_id)
        for s in self._suggestions:
            if s.suggestion_id == suggestion_id:
                s.accepted = True
                return True
        return False

    def get_pending(self, user_id: str, limit: int = 20) -> list[Suggestion]:
        return [
            s for s in self._suggestions
            if not s.dismissed and not s.accepted
            and (s.expires_at is None or s.expires_at > time.time())
        ][:limit]

    def get_history(self, user_id: str, limit: int = 50) -> list[Suggestion]:
        return self._suggestions[-limit:]

    def get_stats(self) -> dict:
        return {
            "total_suggestions": len(self._suggestions),
            "pending": len([s for s in self._suggestions if not s.dismissed and not s.accepted]),
            "dismissed": len(self._dismissed_ids),
            "accepted": len(self._accepted_ids),
            "generators": len(self._generators),
            "user_contexts": len(self._user_contexts),
        }


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_suggestions: SuggestionEngine | None = None


def get_suggestion_engine(config: dict | None = None) -> SuggestionEngine:
    global _global_suggestions
    if _global_suggestions is None:
        _global_suggestions = SuggestionEngine(config)
    return _global_suggestions


async def init_suggestion_engine(config: dict | None = None) -> SuggestionEngine:
    return get_suggestion_engine(config)


async def shutdown_suggestion_engine() -> None:
    global _global_suggestions
    _global_suggestions = None


__all__ = [
    "SuggestionEngine",
    "SuggestionGenerator",
    "Suggestion",
    "SuggestionType",
    "SuggestionPriority",
    "UserContext",
    "TimeBasedGenerator",
    "PatternBasedGenerator",
    "SystemStateGenerator",
    "SecurityGenerator",
    "ProductivityGenerator",
    "get_suggestion_engine",
    "init_suggestion_engine",
    "shutdown_suggestion_engine",
]