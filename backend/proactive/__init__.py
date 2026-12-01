"""
JARVIS OMEGA - Proactive System Package
========================================
"""

from .monitoring_daemon import (
    MonitoringDaemon,
    Alert,
    AlertLevel,
    MonitorCategory,
    SystemMetrics,
    UserPattern,
    MonitoringRule,
    get_monitoring_daemon,
    init_monitoring_daemon,
    shutdown_monitoring_daemon,
)

from .suggestion_engine import (
    SuggestionEngine,
    SuggestionGenerator,
    Suggestion,
    SuggestionType,
    SuggestionPriority,
    UserContext,
    TimeBasedGenerator,
    PatternBasedGenerator,
    SystemStateGenerator,
    SecurityGenerator,
    ProductivityGenerator,
    get_suggestion_engine,
    init_suggestion_engine,
    shutdown_suggestion_engine,
)

from .daily_briefing import (
    DailyBriefingGenerator,
    DailyBriefing,
    BriefingFormat,
    CalendarEvent,
    WeatherInfo,
    NewsItem,
    TaskSummary,
    CalendarProvider,
    WeatherProvider,
    NewsProvider,
    TaskProvider,
    get_daily_briefing,
    init_daily_briefing,
    shutdown_daily_briefing,
)

from .anomaly_detection import (
    AnomalyDetectionEngine,
    AnomalyDetector,
    Anomaly,
    AnomalyType,
    AnomalySeverity,
    TimeSeriesData,
    ZScoreDetector,
    IQRDetector,
    TrendDetector,
    IsolationForestDetector,
    get_anomaly_detection,
    init_anomaly_detection,
    shutdown_anomaly_detection,
)

__all__ = [
    # Monitoring Daemon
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

    # Suggestion Engine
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

    # Daily Briefing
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

    # Anomaly Detection
    "AnomalyDetectionEngine",
    "AnomalyDetector",
    "Anomaly",
    "AnomalyType",
    "AnomalySeverity",
    "TimeSeriesData",
    "ZScoreDetector",
    "IQRDetector",
    "TrendDetector",
    "IsolationForestDetector",
    "get_anomaly_detection",
    "init_anomaly_detection",
    "shutdown_anomaly_detection",
]