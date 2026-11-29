"""
JARVIS OMEGA - Anomaly Detection
=================================
Advanced anomaly detection for system metrics, user behavior,
network traffic, and security events using statistical and ML methods.
"""

from __future__ import annotations

import asyncio
import logging
import numpy as np
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Optional

logger = logging.getLogger("jarvis.proactive.anomaly_detection")


# =============================================================================
# ANOMALY TYPES
# =============================================================================

class AnomalyType(Enum):
    STATISTICAL = "statistical"       # Statistical outlier
    BEHAVIORAL = "behavioral"         # User behavior deviation
    SYSTEM = "system"                 # System metric anomaly
    NETWORK = "network"               # Network traffic anomaly
    SECURITY = "security"             # Security-related anomaly
    PERFORMANCE = "performance"       # Performance degradation


class AnomalySeverity(Enum):
    LOW = 0
    MEDIUM = 1
    HIGH = 2
    CRITICAL = 3


@dataclass
class Anomaly:
    """Detected anomaly."""
    anomaly_id: str
    timestamp: float
    type: AnomalyType
    severity: AnomalySeverity
    source: str
    metric_name: str
    expected_value: float
    actual_value: float
    deviation_score: float  # 0-1, how anomalous
    description: str
    context: dict = field(default_factory=dict)
    acknowledged: bool = False
    false_positive: bool = False


@dataclass
class TimeSeriesData:
    """Time series data for anomaly detection."""
    metric_name: str
    timestamps: list[float]
    values: list[float]
    window_size: int = 100


# =============================================================================
# DETECTION ALGORITHMS
# =============================================================================

class AnomalyDetector:
    """Base anomaly detector."""

    def __init__(self, name: str, anomaly_type: AnomalyType):
        self.name = name
        self.anomaly_type = anomaly_type

    async def detect(self, data: TimeSeriesData) -> list[Anomaly]:
        raise NotImplementedError


class ZScoreDetector(AnomalyDetector):
    """Z-score based statistical anomaly detection."""

    def __init__(self, threshold: float = 3.0, min_samples: int = 10):
        super().__init__("zscore", AnomalyType.STATISTICAL)
        self.threshold = threshold
        self.min_samples = min_samples

    async def detect(self, data: TimeSeriesData) -> list[Anomaly]:
        if len(data.values) < self.min_samples:
            return []

        values = np.array(data.values)
        mean = np.mean(values[:-1])  # Exclude latest
        std = np.std(values[:-1])

        if std == 0:
            return []

        latest = values[-1]
        z_score = abs(latest - mean) / std

        if z_score > self.threshold:
            return [Anomaly(
                anomaly_id=f"zscore_{data.metric_name}_{int(time.time())}",
                timestamp=data.timestamps[-1],
                type=self.anomaly_type,
                severity=AnomalySeverity.HIGH if z_score > 4 else AnomalySeverity.MEDIUM,
                source=self.name,
                metric_name=data.metric_name,
                expected_value=float(mean),
                actual_value=float(latest),
                deviation_score=min(1.0, z_score / 5.0),
                description=f"Z-score anomaly: {z_score:.2f} std deviations from mean",
                context={"z_score": z_score, "mean": float(mean), "std": float(std)},
            )]

        return []


class IQRDetector(AnomalyDetector):
    """Interquartile Range (IQR) anomaly detection."""

    def __init__(self, multiplier: float = 1.5, min_samples: int = 10):
        super().__init__("iqr", AnomalyType.STATISTICAL)
        self.multiplier = multiplier
        self.min_samples = min_samples

    async def detect(self, data: TimeSeriesData) -> list[Anomaly]:
        if len(data.values) < self.min_samples:
            return []

        values = np.array(data.values[:-1])  # Exclude latest
        q1 = np.percentile(values, 25)
        q3 = np.percentile(values, 75)
        iqr = q3 - q1

        if iqr == 0:
            return []

        lower_bound = q1 - self.multiplier * iqr
        upper_bound = q3 + self.multiplier * iqr
        latest = data.values[-1]

        if latest < lower_bound or latest > upper_bound:
            deviation = max(
                (lower_bound - latest) / iqr if latest < lower_bound else 0,
                (latest - upper_bound) / iqr if latest > upper_bound else 0,
            )

            return [Anomaly(
                anomaly_id=f"iqr_{data.metric_name}_{int(time.time())}",
                timestamp=data.timestamps[-1],
                type=self.anomaly_type,
                severity=AnomalySeverity.HIGH if deviation > 3 else AnomalySeverity.MEDIUM,
                source=self.name,
                metric_name=data.metric_name,
                expected_value=float((q1 + q3) / 2),
                actual_value=float(latest),
                deviation_score=min(1.0, deviation / 5.0),
                description=f"IQR anomaly: value outside [{lower_bound:.2f}, {upper_bound:.2f}]",
                context={"q1": float(q1), "q3": float(q3), "iqr": float(iqr), "bounds": [float(lower_bound), float(upper_bound)]},
            )]

        return []


class TrendDetector(AnomalyDetector):
    """Trend-based anomaly detection (sudden changes)."""

    def __init__(self, window: int = 10, threshold: float = 0.5):
        super().__init__("trend", AnomalyType.STATISTICAL)
        self.window = window
        self.threshold = threshold

    async def detect(self, data: TimeSeriesData) -> list[Anomaly]:
        if len(data.values) < self.window + 1:
            return []

        values = np.array(data.values)
        recent = values[-self.window:]
        previous = values[-(2*self.window):-self.window] if len(values) >= 2*self.window else values[:-self.window]

        if len(previous) < 2:
            return []

        recent_mean = np.mean(recent)
        previous_mean = np.mean(previous)
        recent_std = np.std(recent)

        if recent_std == 0:
            return []

        change = (recent_mean - previous_mean) / recent_std

        if abs(change) > self.threshold:
            return [Anomaly(
                anomaly_id=f"trend_{data.metric_name}_{int(time.time())}",
                timestamp=data.timestamps[-1],
                type=self.anomaly_type,
                severity=AnomalySeverity.HIGH if abs(change) > 2 else AnomalySeverity.MEDIUM,
                source=self.name,
                metric_name=data.metric_name,
                expected_value=float(previous_mean),
                actual_value=float(recent_mean),
                deviation_score=min(1.0, abs(change) / 3.0),
                description=f"Trend change detected: {change:.2f} std deviations",
                context={"change": float(change), "recent_mean": float(recent_mean), "previous_mean": float(previous_mean)},
            )]

        return []


class IsolationForestDetector(AnomalyDetector):
    """Isolation Forest for multivariate anomaly detection."""

    def __init__(self, contamination: float = 0.1):
        super().__init__("isolation_forest", AnomalyType.STATISTICAL)
        self.contamination = contamination
        self._model = None

    async def detect(self, data: TimeSeriesData) -> list[Anomaly]:
        # Requires sklearn - placeholder for ML-based detection
        try:
            from sklearn.ensemble import IsolationForest
        except ImportError:
            return []

        if len(data.values) < 20:
            return []

        # Prepare features (value, rolling mean, rolling std, etc.)
        values = np.array(data.values)
        features = np.column_stack([
            values,
            np.gradient(values),  # rate of change
        ])

        # Fit model on historical data
        self._model = IsolationForest(contamination=self.contamination, random_state=42)
        preds = self._model.fit_predict(features)

        # Check latest point
        if preds[-1] == -1:  # Anomaly
            return [Anomaly(
                anomaly_id=f"iforest_{data.metric_name}_{int(time.time())}",
                timestamp=data.timestamps[-1],
                type=self.anomaly_type,
                severity=AnomalySeverity.MEDIUM,
                source=self.name,
                metric_name=data.metric_name,
                expected_value=float(np.mean(values[:-1])),
                actual_value=float(values[-1]),
                deviation_score=0.7,
                description="Isolation Forest detected multivariate anomaly",
                context={"model": "isolation_forest"},
            )]

        return []


# =============================================================================
# ANOMALY DETECTION ENGINE
# =============================================================================

class AnomalyDetectionEngine:
    """
    Unified anomaly detection engine with multiple algorithms.
    """

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self._detectors: list[AnomalyDetector] = []
        self._metric_buffers: dict[str, TimeSeriesData] = {}
        self._anomalies: list[Anomaly] = []
        self._max_anomalies = 10000
        self._max_buffer_size = 1000

        # Callbacks
        self._anomaly_handlers: list[Callable[[Anomaly], Any]] = []

        # Initialize default detectors
        self._init_detectors()

    def _init_detectors(self) -> None:
        self._detectors = [
            ZScoreDetector(threshold=self.config.get("zscore_threshold", 3.0)),
            IQRDetector(multiplier=self.config.get("iqr_multiplier", 1.5)),
            TrendDetector(window=self.config.get("trend_window", 10), threshold=self.config.get("trend_threshold", 0.5)),
        ]

        # Try to add Isolation Forest
        try:
            self._detectors.append(IsolationForestDetector())
        except Exception:
            pass

    def add_detector(self, detector: AnomalyDetector) -> None:
        self._detectors.append(detector)

    def add_anomaly_handler(self, handler: Callable[[Anomaly], Any]) -> None:
        self._anomaly_handlers.append(handler)

    # -------------------------------------------------------------------------
    # DATA INGESTION
    # -------------------------------------------------------------------------

    def add_metric(self, metric_name: str, value: float, timestamp: float | None = None) -> None:
        """Add a metric value for anomaly detection."""
        timestamp = timestamp or time.time()

        if metric_name not in self._metric_buffers:
            self._metric_buffers[metric_name] = TimeSeriesData(
                metric_name=metric_name,
                timestamps=[],
                values=[],
            )

        buffer = self._metric_buffers[metric_name]
        buffer.timestamps.append(timestamp)
        buffer.values.append(value)

        # Trim buffer
        if len(buffer.values) > self._max_buffer_size:
            buffer.values = buffer.values[-self._max_buffer_size:]
            buffer.timestamps = buffer.timestamps[-self._max_buffer_size:]

    def add_metrics_batch(self, metrics: dict[str, float], timestamp: float | None = None) -> None:
        """Add multiple metrics at once."""
        for name, value in metrics.items():
            self.add_metric(name, value, timestamp)

    # -------------------------------------------------------------------------
    # DETECTION
    # -------------------------------------------------------------------------

    async def detect_anomalies(self, metric_name: str | None = None) -> list[Anomaly]:
        """Run anomaly detection on buffered metrics."""
        all_anomalies = []

        metrics_to_check = [metric_name] if metric_name else list(self._metric_buffers.keys())

        for name in metrics_to_check:
            buffer = self._metric_buffers.get(name)
            if not buffer or len(buffer.values) < 10:
                continue

            for detector in self._detectors:
                try:
                    anomalies = await detector.detect(buffer)
                    all_anomalies.extend(anomalies)
                except Exception as e:
                    logger.error(f"Detector {detector.name} failed for {name}: {e}")

        # Store and notify
        for anomaly in all_anomalies:
            self._anomalies.append(anomaly)
            if len(self._anomalies) > self._max_anomalies:
                self._anomalies = self._anomalies[-self._max_anomalies:]

            for handler in self._anomaly_handlers:
                try:
                    if asyncio.iscoroutinefunction(handler):
                        await handler(anomaly)
                    else:
                        handler(anomaly)
                except Exception as e:
                    logger.error(f"Anomaly handler error: {e}")

        return all_anomalies

    async def run_detection_loop(self, interval: float = 60.0) -> None:
        """Continuous detection loop."""
        while True:
            try:
                await self.detect_anomalies()
            except Exception as e:
                logger.error(f"Detection loop error: {e}")
            await asyncio.sleep(interval)

    # -------------------------------------------------------------------------
    # QUERY METHODS
    # -------------------------------------------------------------------------

    def get_anomalies(
        self,
        metric_name: str | None = None,
        severity: AnomalySeverity | None = None,
        since: float | None = None,
        limit: int = 100,
    ) -> list[Anomaly]:
        anomalies = self._anomalies
        if metric_name:
            anomalies = [a for a in anomalies if a.metric_name == metric_name]
        if severity:
            anomalies = [a for a in anomalies if a.severity == severity]
        if since:
            anomalies = [a for a in anomalies if a.timestamp >= since]
        return sorted(anomalies, key=lambda a: a.timestamp, reverse=True)[:limit]

    def get_latest_anomalies(self, limit: int = 10) -> list[Anomaly]:
        return sorted(self._anomalies, key=lambda a: a.timestamp, reverse=True)[:limit]

    def acknowledge_anomaly(self, anomaly_id: str) -> bool:
        for a in self._anomalies:
            if a.anomaly_id == anomaly_id:
                a.acknowledged = True
                return True
        return False

    def mark_false_positive(self, anomaly_id: str) -> bool:
        for a in self._anomalies:
            if a.anomaly_id == anomaly_id:
                a.false_positive = True
                return True
        return False

    def get_buffer_stats(self) -> dict:
        return {
            name: {
                "samples": len(buf.values),
                "latest_value": buf.values[-1] if buf.values else None,
                "latest_timestamp": buf.timestamps[-1] if buf.timestamps else None,
                "mean": float(np.mean(buf.values)) if buf.values else None,
                "std": float(np.std(buf.values)) if buf.values else None,
            }
            for name, buf in self._metric_buffers.items()
        }

    def get_stats(self) -> dict:
        return {
            "total_anomalies": len(self._anomalies),
            "unacknowledged": sum(1 for a in self._anomalies if not a.acknowledged),
            "false_positives": sum(1 for a in self._anomalies if a.false_positive),
            "metrics_tracked": len(self._metric_buffers),
            "detectors": len(self._detectors),
            "by_severity": {
                s.name: sum(1 for a in self._anomalies if a.severity == s)
                for s in AnomalySeverity
            },
            "by_type": {
                t.name: sum(1 for a in self._anomalies if a.type == t)
                for t in AnomalyType
            },
        }


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_anomaly: AnomalyDetectionEngine | None = None


def get_anomaly_detection(config: dict | None = None) -> AnomalyDetectionEngine:
    global _global_anomaly
    if _global_anomaly is None:
        _global_anomaly = AnomalyDetectionEngine(config)
    return _global_anomaly


async def init_anomaly_detection(config: dict | None = None) -> AnomalyDetectionEngine:
    return get_anomaly_detection(config)


async def shutdown_anomaly_detection() -> None:
    global _global_anomaly
    _global_anomaly = None


__all__ = [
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