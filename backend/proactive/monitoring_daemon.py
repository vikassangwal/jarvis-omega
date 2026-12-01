"""
JARVIS OMEGA - Proactive Monitoring Daemon
===========================================
24/7 background monitoring with intelligent alerting.
Monitors system health, user patterns, security events, and opportunities.
"""

from __future__ import annotations

import asyncio
import logging
import os
import platform
import psutil
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger("jarvis.proactive.monitoring_daemon")

SYSTEM = platform.system().lower()


# =============================================================================
# MONITORING TYPES
# =============================================================================

class AlertLevel(Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"
    EMERGENCY = "emergency"


class MonitorCategory(Enum):
    SYSTEM = "system"
    SECURITY = "security"
    PERFORMANCE = "performance"
    USER_BEHAVIOR = "user_behavior"
    OPPORTUNITY = "opportunity"
    HEALTH = "health"


@dataclass
class Alert:
    """Monitoring alert."""
    alert_id: str
    timestamp: float
    level: AlertLevel
    category: MonitorCategory
    title: str
    message: str
    source: str
    data: dict = field(default_factory=dict)
    acknowledged: bool = False
    resolved: bool = False
    resolved_at: float | None = None


@dataclass
class SystemMetrics:
    """System performance metrics."""
    timestamp: float
    cpu_percent: float
    memory_percent: float
    disk_percent: float
    network_io: dict
    process_count: int
    load_average: tuple[float, float, float] = (0, 0, 0)
    temperature: dict | None = None
    battery: dict | None = None


@dataclass
class UserPattern:
    """Detected user behavior pattern."""
    pattern_id: str
    name: str
    description: str
    frequency: str  # daily, weekly, monthly
    confidence: float
    last_occurred: float
    metadata: dict = field(default_factory=dict)


# =============================================================================
# MONITORING RULES ENGINE
# =============================================================================

class MonitoringRule:
    """Rule for triggering alerts."""

    def __init__(
        self,
        rule_id: str,
        name: str,
        category: MonitorCategory,
        condition: Callable[[SystemMetrics], bool],
        alert_level: AlertLevel,
        message_template: str,
        cooldown: int = 300,  # seconds
    ):
        self.rule_id = rule_id
        self.name = name
        self.category = category
        self.condition = condition
        self.alert_level = alert_level
        self.message_template = message_template
        self.cooldown = cooldown
        self.last_triggered: float = 0

    def check(self, metrics: SystemMetrics) -> Alert | None:
        if time.time() - self.last_triggered < self.cooldown:
            return None

        if self.condition(metrics):
            self.last_triggered = time.time()
            return Alert(
                alert_id=f"{self.rule_id}_{int(time.time())}",
                timestamp=time.time(),
                level=self.alert_level,
                category=self.category,
                title=self.name,
                message=self.message_template.format(**metrics.__dict__),
                source="monitoring_daemon",
                data={"metrics": metrics.__dict__},
            )
        return None


# =============================================================================
# MONITORING DAEMON
# =============================================================================

class MonitoringDaemon:
    """
    Continuous background monitoring daemon.
    Tracks system health, security, performance, and user patterns.
    """

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self._running = False
        self._monitor_task: asyncio.Task | None = None
        self._check_interval = self.config.get("check_interval", 30)  # seconds

        # Alert management
        self._alerts: list[Alert] = []
        self._alert_handlers: list[Callable[[Alert], Any]] = []
        self._max_alerts = 10000

        # Metrics history
        self._metrics_history: list[SystemMetrics] = []
        self._max_history = 10000

        # Rules engine
        self._rules: list[MonitoringRule] = []
        self._init_default_rules()

        # Pattern detection
        self._patterns: list[UserPattern] = []
        self._user_actions: list[dict] = []

        # Callbacks
        self._websocket_manager = None
        self._event_bus = None

    def _init_default_rules(self) -> None:
        """Initialize default monitoring rules."""

        # CPU monitoring
        self.add_rule(MonitoringRule(
            rule_id="cpu_high",
            name="High CPU Usage",
            category=MonitorCategory.PERFORMANCE,
            condition=lambda m: m.cpu_percent > 90,
            alert_level=AlertLevel.WARNING,
            message_template="CPU usage at {cpu_percent:.1f}% (threshold: 90%)",
            cooldown=60,
        ))

        self.add_rule(MonitoringRule(
            rule_id="cpu_critical",
            name="Critical CPU Usage",
            category=MonitorCategory.PERFORMANCE,
            condition=lambda m: m.cpu_percent > 98,
            alert_level=AlertLevel.CRITICAL,
            message_template="CRITICAL: CPU usage at {cpu_percent:.1f}%",
            cooldown=30,
        ))

        # Memory monitoring
        self.add_rule(MonitoringRule(
            rule_id="memory_high",
            name="High Memory Usage",
            category=MonitorCategory.PERFORMANCE,
            condition=lambda m: m.memory_percent > 85,
            alert_level=AlertLevel.WARNING,
            message_template="Memory usage at {memory_percent:.1f}% (threshold: 85%)",
            cooldown=60,
        ))

        self.add_rule(MonitoringRule(
            rule_id="memory_critical",
            name="Critical Memory Usage",
            category=MonitorCategory.PERFORMANCE,
            condition=lambda m: m.memory_percent > 95,
            alert_level=AlertLevel.CRITICAL,
            message_template="CRITICAL: Memory usage at {memory_percent:.1f}%",
            cooldown=30,
        ))

        # Disk monitoring
        self.add_rule(MonitoringRule(
            rule_id="disk_high",
            name="High Disk Usage",
            category=MonitorCategory.SYSTEM,
            condition=lambda m: m.disk_percent > 85,
            alert_level=AlertLevel.WARNING,
            message_template="Disk usage at {disk_percent:.1f}% (threshold: 85%)",
            cooldown=300,
        ))

        # Battery monitoring
        self.add_rule(MonitoringRule(
            rule_id="battery_low",
            name="Low Battery",
            category=MonitorCategory.SYSTEM,
            condition=lambda m: m.battery and m.battery.get("percent", 100) < 20 and not m.battery.get("plugged", True),
            alert_level=AlertLevel.WARNING,
            message_template="Battery at {battery[percent]:.0f}% - please connect charger",
            cooldown=300,
        ))

        self.add_rule(MonitoringRule(
            rule_id="battery_critical",
            name="Critical Battery",
            category=MonitorCategory.SYSTEM,
            condition=lambda m: m.battery and m.battery.get("percent", 100) < 10 and not m.battery.get("plugged", True),
            alert_level=AlertLevel.CRITICAL,
            message_template="CRITICAL: Battery at {battery[percent]:.0f}% - imminent shutdown",
            cooldown=60,
        ))

        # Temperature monitoring
        self.add_rule(MonitoringRule(
            rule_id="temp_high",
            name="High Temperature",
            category=MonitorCategory.SYSTEM,
            condition=lambda m: m.temperature and any(t > 80 for t in m.temperature.values()),
            alert_level=AlertLevel.WARNING,
            message_template="System temperature elevated: {temperature}",
            cooldown=120,
        ))

        # Network monitoring
        self.add_rule(MonitoringRule(
            rule_id="network_anomaly",
            name="Network Anomaly",
            category=MonitorCategory.SECURITY,
            condition=lambda m: m.network_io.get("bytes_sent", 0) > 100_000_000 or m.network_io.get("bytes_recv", 0) > 100_000_000,
            alert_level=AlertLevel.INFO,
            message_template="High network activity detected: {network_io}",
            cooldown=300,
        ))

    def add_rule(self, rule: MonitoringRule) -> None:
        self._rules.append(rule)

    def remove_rule(self, rule_id: str) -> bool:
        for i, rule in enumerate(self._rules):
            if rule.rule_id == rule_id:
                self._rules.pop(i)
                return True
        return False

    def add_alert_handler(self, handler: Callable[[Alert], Any]) -> None:
        self._alert_handlers.append(handler)

    def set_websocket_manager(self, ws_manager) -> None:
        self._websocket_manager = ws_manager

    def set_event_bus(self, event_bus) -> None:
        self._event_bus = event_bus

    # -------------------------------------------------------------------------
    # LIFECYCLE
    # -------------------------------------------------------------------------

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._monitor_task = asyncio.create_task(self._monitor_loop())
        logger.info("Monitoring daemon started")

    async def stop(self) -> None:
        self._running = False
        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
        logger.info("Monitoring daemon stopped")

    # -------------------------------------------------------------------------
    # MONITOR LOOP
    # -------------------------------------------------------------------------

    async def _monitor_loop(self) -> None:
        while self._running:
            try:
                # Collect metrics
                metrics = await self._collect_metrics()
                self._metrics_history.append(metrics)
                if len(self._metrics_history) > self._max_history:
                    self._metrics_history = self._metrics_history[-self._max_history:]

                # Check rules
                for rule in self._rules:
                    alert = rule.check(metrics)
                    if alert:
                        await self._emit_alert(alert)

                # Detect patterns
                await self._detect_patterns()

                # Broadcast metrics
                if self._websocket_manager:
                    await self._broadcast_metrics(metrics)

                await asyncio.sleep(self._check_interval)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Monitor loop error: {e}")
                await asyncio.sleep(5)

    async def _collect_metrics(self) -> SystemMetrics:
        """Collect current system metrics."""
        # CPU
        cpu_percent = psutil.cpu_percent(interval=0.1)

        # Memory
        mem = psutil.virtual_memory()
        memory_percent = mem.percent

        # Disk
        disk = psutil.disk_usage(os.path.abspath(os.sep))
        disk_percent = disk.percent

        # Network
        net = psutil.net_io_counters()
        network_io = {
            "bytes_sent": net.bytes_sent,
            "bytes_recv": net.bytes_recv,
            "packets_sent": net.packets_sent,
            "packets_recv": net.packets_recv,
        }

        # Process count
        process_count = len(psutil.pids())

        # Load average (Unix only)
        load_avg = (0, 0, 0)
        try:
            load_avg = psutil.getloadavg()
        except Exception:
            pass

        # Temperature
        temperature = None
        try:
            temps = psutil.sensors_temperatures()
            if temps:
                temperature = {name: max(s.current for s in sensors) for name, sensors in temps.items()}
        except Exception:
            pass

        # Battery
        battery = None
        try:
            bat = psutil.sensors_battery()
            if bat:
                battery = {
                    "percent": bat.percent,
                    "plugged": bat.power_plugged,
                    "time_left": bat.secsleft if bat.secsleft != -1 else None,
                }
        except Exception:
            pass

        return SystemMetrics(
            timestamp=time.time(),
            cpu_percent=cpu_percent,
            memory_percent=memory_percent,
            disk_percent=disk_percent,
            network_io=network_io,
            process_count=process_count,
            load_average=load_avg,
            temperature=temperature,
            battery=battery,
        )

    # -------------------------------------------------------------------------
    # ALERT HANDLING
    # -------------------------------------------------------------------------

    async def _emit_alert(self, alert: Alert) -> None:
        """Emit alert to all handlers."""
        self._alerts.append(alert)
        if len(self._alerts) > self._max_alerts:
            self._alerts = self._alerts[-self._max_alerts:]

        # Call handlers
        for handler in self._alert_handlers:
            try:
                if asyncio.iscoroutinefunction(handler):
                    await handler(alert)
                else:
                    handler(alert)
            except Exception as e:
                logger.error(f"Alert handler error: {e}")

        # Broadcast via WebSocket
        if self._websocket_manager:
            await self._websocket_manager.broadcast_notification({
                "id": alert.alert_id,
                "level": alert.level.value,
                "title": alert.title,
                "message": alert.message,
                "timestamp": alert.timestamp,
                "data": alert.data,
            })

        # Emit via event bus
        if self._event_bus:
            await self._event_bus.publish_sync(
                event_type="alert.triggered",
                source="monitoring_daemon",
                payload=alert.__dict__,
            )

        logger.log(
            {"info": logging.INFO, "warning": logging.WARNING, "critical": logging.CRITICAL, "emergency": logging.CRITICAL}[alert.level.value],
            f"ALERT [{alert.level.value.upper()}] {alert.title}: {alert.message}"
        )

    # -------------------------------------------------------------------------
    # PATTERN DETECTION
    # -------------------------------------------------------------------------

    def record_user_action(self, action: str, context: dict | None = None) -> None:
        """Record a user action for pattern detection."""
        self._user_actions.append({
            "action": action,
            "timestamp": time.time(),
            "context": context or {},
        })
        if len(self._user_actions) > 5000:
            self._user_actions = self._user_actions[-5000:]

    async def _detect_patterns(self) -> None:
        """Detect recurring user patterns."""
        # Simple pattern: actions at same time daily
        now = time.time()
        hour = datetime.fromtimestamp(now).hour

        # Group actions by hour
        hourly_actions: dict[int, list[str]] = {}
        for action in self._user_actions[-1000:]:
            action_hour = datetime.fromtimestamp(action["timestamp"]).hour
            hourly_actions.setdefault(action_hour, []).append(action["action"])

        # Find consistent patterns
        for h, actions in hourly_actions.items():
            if len(actions) >= 5:  # At least 5 occurrences
                # Check if same action repeats
                from collections import Counter
                action_counts = Counter(actions)
                for action_name, count in action_counts.items():
                    if count >= 3:
                        pattern_id = f"daily_{h}_{action_name}"
                        existing = next((p for p in self._patterns if p.pattern_id == pattern_id), None)
                        if not existing:
                            self._patterns.append(UserPattern(
                                pattern_id=pattern_id,
                                name=f"Daily {action_name} at {h}:00",
                                description=f"User performs '{action_name}' regularly around {h}:00",
                                frequency="daily",
                                confidence=min(0.9, count / 10),
                                last_occurred=now,
                            ))

    # -------------------------------------------------------------------------
    # WEBSOCKET BROADCAST
    # -------------------------------------------------------------------------

    async def _broadcast_metrics(self, metrics: SystemMetrics) -> None:
        if self._websocket_manager:
            await self._websocket_manager.broadcast_system_metrics(metrics.__dict__)

    # -------------------------------------------------------------------------
    # QUERY METHODS
    # -------------------------------------------------------------------------

    def get_alerts(
        self,
        level: AlertLevel | None = None,
        category: MonitorCategory | None = None,
        since: float | None = None,
        limit: int = 100,
    ) -> list[Alert]:
        alerts = self._alerts
        if level:
            alerts = [a for a in alerts if a.level == level]
        if category:
            alerts = [a for a in alerts if a.category == category]
        if since:
            alerts = [a for a in alerts if a.timestamp >= since]
        return sorted(alerts, key=lambda a: a.timestamp, reverse=True)[:limit]

    def get_metrics_history(
        self,
        since: float | None = None,
        limit: int = 100,
    ) -> list[SystemMetrics]:
        metrics = self._metrics_history
        if since:
            metrics = [m for m in metrics if m.timestamp >= since]
        return metrics[-limit:]

    def get_patterns(self) -> list[UserPattern]:
        return self._patterns

    def acknowledge_alert(self, alert_id: str) -> bool:
        for alert in self._alerts:
            if alert.alert_id == alert_id:
                alert.acknowledged = True
                return True
        return False

    def resolve_alert(self, alert_id: str) -> bool:
        for alert in self._alerts:
            if alert.alert_id == alert_id:
                alert.resolved = True
                alert.resolved_at = time.time()
                return True
        return False

    def get_current_metrics(self) -> SystemMetrics | None:
        return self._metrics_history[-1] if self._metrics_history else None

    def get_stats(self) -> dict:
        return {
            "running": self._running,
            "check_interval": self._check_interval,
            "total_alerts": len(self._alerts),
            "unacknowledged_alerts": sum(1 for a in self._alerts if not a.acknowledged),
            "unresolved_alerts": sum(1 for a in self._alerts if not a.resolved),
            "metrics_history_size": len(self._metrics_history),
            "patterns_detected": len(self._patterns),
            "rules_active": len(self._rules),
        }


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_monitoring: MonitoringDaemon | None = None


def get_monitoring_daemon(config: dict | None = None) -> MonitoringDaemon:
    global _global_monitoring
    if _global_monitoring is None:
        _global_monitoring = MonitoringDaemon(config)
    return _global_monitoring


async def init_monitoring_daemon(config: dict | None = None) -> MonitoringDaemon:
    daemon = get_monitoring_daemon(config)
    await daemon.start()
    return daemon


async def shutdown_monitoring_daemon() -> None:
    global _global_monitoring
    if _global_monitoring:
        await _global_monitoring.stop()
        _global_monitoring = None


__all__ = [
    "MonitoringDaemon",
    "Alert",
    "AlertLevel",
    "MonitorCategory",
    "SystemMetrics",
    "UserPattern",
    "MonitoringRule",
    "get_monitoring_daemon",
    "init_monitoring_daemon",
    "shutdown_monitoring_daemon",
]