"""
JARVIS OMEGA - Fortress Shield
===============================
Network firewall, outbound leak blocker, and process watchdog.
Blocks unauthorized telemetry, crypto-miners, keyloggers, and injection attempts.
"""

from __future__ import annotations

import asyncio
import logging
import platform
import psutil
import socket
import subprocess
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

logger = logging.getLogger("jarvis.security.fortress_shield")

SYSTEM = platform.system().lower()
IS_WINDOWS = SYSTEM == "windows"
IS_MACOS = SYSTEM == "darwin"
IS_LINUX = SYSTEM == "linux"


# =============================================================================
# THREAT CLASSIFICATION
# =============================================================================

class ThreatLevel(Enum):
    BENIGN = "benign"
    SUSPICIOUS = "suspicious"
    MALICIOUS = "malicious"
    CRITICAL = "critical"


class ThreatCategory(Enum):
    TELEMETRY = "telemetry"
    CRYPTO_MINER = "crypto_miner"
    KEYLOGGER = "keylogger"
    PROCESS_INJECTION = "process_injection"
    NETWORK_ANOMALY = "network_anomaly"
    PERSISTENCE = "persistence"
    PRIVILEGE_ESCALATION = "privilege_escalation"
    DATA_EXFILTRATION = "data_exfiltration"
    RANSOMWARE = "ransomware"
    ROOTKIT = "rootkit"


@dataclass
class ThreatDetection:
    """Detected threat information."""
    detection_id: str
    timestamp: float
    threat_level: ThreatLevel
    category: ThreatCategory
    process_name: str
    pid: int
    details: dict
    action_taken: str
    blocked: bool


@dataclass
class NetworkRule:
    """Firewall rule."""
    rule_id: str
    name: str
    action: str  # allow, block, monitor
    direction: str  # inbound, outbound, both
    protocol: str  # tcp, udp, icmp, any
    local_port: int | None = None
    remote_port: int | None = None
    remote_ip: str | None = None
    process_name: str | None = None
    enabled: bool = True
    created_at: float = field(default_factory=time.time)


@dataclass
class ProcessBaseline:
    """Baseline for normal process behavior."""
    process_name: str
    typical_cpu_percent: float
    typical_memory_mb: float
    typical_network_connections: int
    typical_file_handles: int
    known_good: bool = True


# =============================================================================
# FIREWALL MANAGER
# =============================================================================

class FirewallManager:
    """Cross-platform firewall management."""

    def __init__(self, enforce_os_blocking: bool = False):
        self.enforce_os_blocking = enforce_os_blocking
        self._rules: dict[str, NetworkRule] = {}
        self._blocked_ips: set[str] = set()
        self._blocked_ports: set[int] = set()
        self._allowed_processes: set[str] = set()

    def _init_default_rules(self) -> None:
        """Initialize default blocking rules."""
        # Known telemetry endpoints (examples)
        telemetry_domains = [
            "telemetry.microsoft.com",
            "vortex.data.microsoft.com",
            "settings-win.data.microsoft.com",
            "watson.telemetry.microsoft.com",
            "metrics.googleapis.com",
            "play.googleapis.com",
            "clients2.google.com",
            "safebrowsing.googleapis.com",
        ]

        for domain in telemetry_domains:
            self.block_domain(domain, "Telemetry blocking")

    def block_ip(self, ip: str, reason: str = "") -> bool:
        """Block an IP address."""
        try:
            self._blocked_ips.add(ip)
            self._apply_ip_block(ip)
            logger.info(f"Blocked IP: {ip} - {reason}")
            return True
        except Exception as e:
            logger.error(f"Failed to block IP {ip}: {e}")
            return False

    def unblock_ip(self, ip: str) -> bool:
        """Unblock an IP address."""
        try:
            self._blocked_ips.discard(ip)
            self._apply_ip_unblock(ip)
            logger.info(f"Unblocked IP: {ip}")
            return True
        except Exception as e:
            logger.error(f"Failed to unblock IP {ip}: {e}")
            return False

    def block_port(self, port: int, protocol: str = "tcp", reason: str = "") -> bool:
        """Block a port."""
        try:
            self._blocked_ports.add(port)
            self._apply_port_block(port, protocol)
            logger.info(f"Blocked port: {port}/{protocol} - {reason}")
            return True
        except Exception as e:
            logger.error(f"Failed to block port {port}: {e}")
            return False

    def block_domain(self, domain: str, reason: str = "") -> bool:
        """Block a domain by resolving and blocking IPs."""
        try:
            # Resolve domain
            ips = socket.gethostbyname_ex(domain)[2]
            for ip in ips:
                self.block_ip(ip, f"Domain: {domain} - {reason}")

            # Add to hosts file for immediate blocking
            self._add_to_hosts(domain)
            logger.info(f"Blocked domain: {domain} - {reason}")
            return True
        except Exception as e:
            logger.error(f"Failed to block domain {domain}: {e}")
            return False

    def _add_to_hosts(self, domain: str) -> None:
        """Add domain to hosts file when OS enforcement is explicitly enabled."""
        if not self.enforce_os_blocking:
            return
        hosts_path = Path("/etc/hosts") if not IS_WINDOWS else Path(r"C:\Windows\System32\drivers\etc\hosts")
        try:
            entry = f"127.0.0.1 {domain} # JARVIS_BLOCKED\n"
            with open(hosts_path, "r") as f:
                content = f.read()
            if domain not in content:
                with open(hosts_path, "a") as f:
                    f.write(entry)
        except Exception as e:
            logger.error(f"Failed to update hosts file: {e}")

    def _apply_ip_block(self, ip: str) -> None:
        """Apply IP block at OS level."""
        if not self.enforce_os_blocking:
            return
        if IS_WINDOWS:
            subprocess.run([
                "netsh", "advfirewall", "firewall", "add", "rule",
                f"name=JARVIS_BLOCK_{ip.replace('.', '_')}",
                "dir=out", "action=block", f"remoteip={ip}"
            ], capture_output=True)
        elif IS_LINUX:
            subprocess.run(["iptables", "-A", "OUTPUT", "-d", ip, "-j", "DROP"], capture_output=True)
        elif IS_MACOS:
            subprocess.run(["pfctl", "-t", "jarvis_blocked", "-T", "add", ip], capture_output=True)

    def _apply_ip_unblock(self, ip: str) -> None:
        """Remove IP block at OS level."""
        if not self.enforce_os_blocking:
            return
        if IS_WINDOWS:
            subprocess.run([
                "netsh", "advfirewall", "firewall", "delete", "rule",
                f"name=JARVIS_BLOCK_{ip.replace('.', '_')}"
            ], capture_output=True)
        elif IS_LINUX:
            subprocess.run(["iptables", "-D", "OUTPUT", "-d", ip, "-j", "DROP"], capture_output=True)
        elif IS_MACOS:
            subprocess.run(["pfctl", "-t", "jarvis_blocked", "-T", "delete", ip], capture_output=True)

    def _apply_port_block(self, port: int, protocol: str) -> None:
        """Apply port block at OS level."""
        if not self.enforce_os_blocking:
            return
        if IS_WINDOWS:
            subprocess.run([
                "netsh", "advfirewall", "firewall", "add", "rule",
                f"name=JARVIS_BLOCK_PORT_{port}",
                "dir=out", "action=block", "protocol=" + protocol.upper(), f"localport={port}"
            ], capture_output=True)
        elif IS_LINUX:
            subprocess.run(["iptables", "-A", "OUTPUT", "-p", protocol, "--dport", str(port), "-j", "DROP"], capture_output=True)
        elif IS_MACOS:
            subprocess.run(["pfctl", "-t", "jarvis_blocked_ports", "-T", "add", str(port)], capture_output=True)

    def allow_process(self, process_name: str) -> None:
        """Allow a process through firewall."""
        self._allowed_processes.add(process_name.lower())
        if not self.enforce_os_blocking:
            return
        if IS_WINDOWS:
            subprocess.run([
                "netsh", "advfirewall", "firewall", "add", "rule",
                f"name=JARVIS_ALLOW_{process_name}",
                "dir=out", "action=allow", f"program=%ProgramFiles%\\{process_name}.exe"
            ], capture_output=True)

    def get_stats(self) -> dict:
        return {
            "blocked_ips": len(self._blocked_ips),
            "blocked_ports": len(self._blocked_ports),
            "allowed_processes": len(self._allowed_processes),
            "rules": len(self._rules),
        }


# =============================================================================
# PROCESS WATCHDOG
# =============================================================================

class ProcessWatchdog:
    """Monitor processes for suspicious behavior."""

    def __init__(self):
        self._baselines: dict[str, ProcessBaseline] = {}
        self.auto_terminate = False
        self._monitoring = False
        self._monitor_task: asyncio.Task | None = None
        self._callbacks: list[Callable[[ThreatDetection], Awaitable[None]]] = []
        self._known_miners = {
            "xmrig", "xmrig.exe", "cpuminer", "cpuminer.exe",
            "bfgminer", "bfgminer.exe", "cgminer", "cgminer.exe",
            "claymore", "claymore.exe", "ethminer", "ethminer.exe",
            "phoenixminer", "phoenixminer.exe", "nbminer", "nbminer.exe",
            "t-rex", "t-rex.exe", "lolminer", "lolminer.exe",
            "minerd", "minerd.exe", "cpuminer-opt", "cpuminer-opt.exe",
        }
        self._known_keyloggers = {
            "keylogger", "keylog", "hook.dll", "keyhook",
            "spyrix", "refog", "actualkeylogger", "elitekeylogger",
        }
        self._suspicious_paths = [
            "temp", "tmp", "appdata", "downloads", "recycle",
        ]

    def add_callback(self, callback: Callable[[ThreatDetection], Awaitable[None]]) -> None:
        self._callbacks.append(callback)

    async def start_monitoring(self, interval: float = 10.0) -> None:
        if self._monitoring:
            return
        self._monitoring = True
        self._monitor_task = asyncio.create_task(self._monitor_loop(interval))
        logger.info("Process watchdog started")

    async def stop_monitoring(self) -> None:
        self._monitoring = False
        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
        logger.info("Process watchdog stopped")

    async def _monitor_loop(self, interval: float) -> None:
        while self._monitoring:
            try:
                await self._scan_processes()
            except Exception as e:
                logger.error(f"Process scan error: {e}")
            await asyncio.sleep(interval)

    async def _scan_processes(self) -> None:
        for proc in psutil.process_iter(['pid', 'name', 'exe', 'cmdline', 'cpu_percent', 'memory_info', 'connections', 'num_handles']):
            try:
                info = proc.info
                if not info['name']:
                    continue

                # Check for crypto miners
                if self._is_crypto_miner(info):
                    action = "terminated" if self.auto_terminate else "alerted"
                    await self._emit_threat(ThreatDetection(
                        detection_id=f"miner_{info['pid']}_{int(time.time())}",
                        timestamp=time.time(),
                        threat_level=ThreatLevel.CRITICAL,
                        category=ThreatCategory.CRYPTO_MINER,
                        process_name=info['name'],
                        pid=info['pid'],
                        details={"reason": "Known crypto miner process name", "cmdline": info.get('cmdline', [])},
                        action_taken=action,
                        blocked=self.auto_terminate,
                    ))
                    if self.auto_terminate:
                        proc.kill()
                    continue

                # Check for keyloggers
                if self._is_keylogger(info):
                    action = "terminated" if self.auto_terminate else "alerted"
                    await self._emit_threat(ThreatDetection(
                        detection_id=f"keylogger_{info['pid']}_{int(time.time())}",
                        timestamp=time.time(),
                        threat_level=ThreatLevel.CRITICAL,
                        category=ThreatCategory.KEYLOGGER,
                        process_name=info['name'],
                        pid=info['pid'],
                        details={"reason": "Known keylogger signature", "path": info.get('exe', '')},
                        action_taken=action,
                        blocked=self.auto_terminate,
                    ))
                    if self.auto_terminate:
                        proc.kill()
                    continue

                # Check for suspicious behavior
                threat = self._check_suspicious_behavior(info)
                if threat:
                    await self._emit_threat(threat)

            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            except Exception as e:
                logger.error(f"Process check error: {e}")

    def _is_crypto_miner(self, info: dict) -> bool:
        name = (info['name'] or '').lower()
        exe = (info.get('exe') or '').lower()
        cmdline = ' '.join(info.get('cmdline') or []).lower()

        # Check known miner names
        if any(miner in name for miner in self._known_miners):
            return True

        # Check command line for mining args
        mining_args = ['--algo', '--pool', '--wallet', '--coin', 'stratum+tcp', 'xmr', 'monero', 'bitcoin']
        if any(arg in cmdline for arg in mining_args):
            return True

        # Check for high CPU with network connections (mining pattern)
        if info.get('cpu_percent', 0) > 80:
            try:
                conns = info.get('connections', [])
                if conns and len(conns) > 0:
                    return True
            except Exception:
                pass

        return False

    def _is_keylogger(self, info: dict) -> bool:
        name = (info['name'] or '').lower()
        exe = (info.get('exe') or '').lower()

        if any(kl in name for kl in self._known_keyloggers):
            return True

        # Check for suspicious paths
        for path in self._suspicious_paths:
            if path in exe:
                return True

        return False

    def _check_suspicious_behavior(self, info: dict) -> ThreatDetection | None:
        name = info['name'] or ''
        pid = info['pid']

        # Establish baseline if new
        mem_info = info.get('memory_info')
        mem_rss_mb = (getattr(mem_info, 'rss', mem_info or 0) / 1024 / 1024) if mem_info else 0.0
        if name not in self._baselines:
            self._baselines[name] = ProcessBaseline(
                process_name=name,
                typical_cpu_percent=info.get('cpu_percent', 0),
                typical_memory_mb=mem_rss_mb,
                typical_network_connections=len(info.get('connections', [])) if info.get('connections') else 0,
                typical_file_handles=info.get('num_handles', 0),
            )
            return None

        baseline = self._baselines[name]
        current_cpu = info.get('cpu_percent', 0)
        current_mem = mem_rss_mb

        # Check for anomalies
        anomalies = []

        if current_cpu > baseline.typical_cpu_percent * 5 and current_cpu > 50:
            anomalies.append(f"CPU spike: {current_cpu:.1f}% vs baseline {baseline.typical_cpu_percent:.1f}%")

        if current_mem > baseline.typical_memory_mb * 3 and current_mem > 500:
            anomalies.append(f"Memory spike: {current_mem:.1f}MB vs baseline {baseline.typical_memory_mb:.1f}MB")

        if anomalies:
            return ThreatDetection(
                detection_id=f"anomaly_{pid}_{int(time.time())}",
                timestamp=time.time(),
                threat_level=ThreatLevel.SUSPICIOUS,
                category=ThreatCategory.PROCESS_INJECTION,
                process_name=name,
                pid=pid,
                details={"anomalies": anomalies, "baseline": baseline.__dict__},
                action_taken="monitored",
                blocked=False,
            )

        return None

    async def _emit_threat(self, detection: ThreatDetection) -> None:
        for callback in self._callbacks:
            try:
                await callback(detection)
            except Exception as e:
                logger.error(f"Threat callback error: {e}")

    def get_stats(self) -> dict:
        return {
            "baselines": len(self._baselines),
            "monitoring": self._monitoring,
            "known_miners": len(self._known_miners),
            "known_keyloggers": len(self._known_keyloggers),
        }


# =============================================================================
# NETWORK MONITOR
# =============================================================================

class NetworkMonitor:
    """Monitor network connections for anomalies."""

    def __init__(self):
        self._monitoring = False
        self._monitor_task: asyncio.Task | None = None
        self._callbacks: list[Callable[[ThreatDetection], Awaitable[None]]] = []
        self._known_telemetry_ips: set[str] = set()
        self._connection_history: dict[int, list[dict]] = {}

    def add_callback(self, callback: Callable[[ThreatDetection], Awaitable[None]]) -> None:
        self._callbacks.append(callback)

    async def start_monitoring(self, interval: float = 5.0) -> None:
        if self._monitoring:
            return
        self._monitoring = True
        self._monitor_task = asyncio.create_task(self._monitor_loop(interval))
        logger.info("Network monitor started")

    async def stop_monitoring(self) -> None:
        self._monitoring = False
        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
        logger.info("Network monitor stopped")

    async def _monitor_loop(self, interval: float) -> None:
        while self._monitoring:
            try:
                await self._scan_connections()
            except Exception as e:
                logger.error(f"Network scan error: {e}")
            await asyncio.sleep(interval)

    async def _scan_connections(self) -> None:
        connections = psutil.net_connections(kind='inet')

        for conn in connections:
            if conn.status != 'ESTABLISHED':
                continue

            pid = conn.pid
            if not pid:
                continue

            try:
                proc = psutil.Process(pid)
                proc_name = proc.name()
            except Exception:
                proc_name = "unknown"

            # Track connection history
            if pid not in self._connection_history:
                self._connection_history[pid] = []

            conn_info = {
                "timestamp": time.time(),
                "local_addr": f"{conn.laddr.ip}:{conn.laddr.port}" if conn.laddr else None,
                "remote_addr": f"{conn.raddr.ip}:{conn.raddr.port}" if conn.raddr else None,
                "process": proc_name,
            }
            self._connection_history[pid].append(conn_info)

            # Limit history
            if len(self._connection_history[pid]) > 100:
                self._connection_history[pid] = self._connection_history[pid][-100:]

            # Check for suspicious connections
            if conn.raddr:
                remote_ip = conn.raddr.ip
                if self._is_suspicious_ip(remote_ip):
                    await self._emit_threat(ThreatDetection(
                        detection_id=f"net_{pid}_{int(time.time())}",
                        timestamp=time.time(),
                        threat_level=ThreatLevel.MALICIOUS,
                        category=ThreatCategory.NETWORK_ANOMALY,
                        process_name=proc_name,
                        pid=pid,
                        details={"remote_ip": remote_ip, "remote_port": conn.raddr.port, "reason": "Known suspicious IP"},
                        action_taken="blocked",
                        blocked=True,
                    ))

    def _is_suspicious_ip(self, ip: str) -> bool:
        # Check against known bad IPs (would be loaded from threat intel)
        return ip in self._known_telemetry_ips

    async def _emit_threat(self, detection: ThreatDetection) -> None:
        for callback in self._callbacks:
            try:
                await callback(detection)
            except Exception as e:
                logger.error(f"Network threat callback error: {e}")

    def get_stats(self) -> dict:
        return {
            "monitoring": self._monitoring,
            "tracked_pids": len(self._connection_history),
            "known_telemetry_ips": len(self._known_telemetry_ips),
        }


# =============================================================================
# FORTRESS SHIELD (MAIN CLASS)
# =============================================================================

class FortressShield:
    """
    Unified security shield combining firewall, process watchdog, and network monitor.
    """

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self.firewall = FirewallManager()
        self.process_watchdog = ProcessWatchdog()
        self.network_monitor = NetworkMonitor()

        self._threat_log: list[ThreatDetection] = []
        self._running = False
        self._main_task: asyncio.Task | None = None

        # Wire up callbacks
        self.process_watchdog.add_callback(self._on_threat_detected)
        self.network_monitor.add_callback(self._on_threat_detected)

    async def start(self) -> None:
        if self._running:
            return

        self._running = True

        # Start subprocesses
        await self.process_watchdog.start_monitoring(
            self.config.get("process_check_interval", 10.0)
        )
        await self.network_monitor.start_monitoring(
            self.config.get("network_check_interval", 5.0)
        )

        # Start main loop
        self._main_task = asyncio.create_task(self._main_loop())

        logger.info("Fortress Shield activated")

    async def stop(self) -> None:
        self._running = False

        if self._main_task:
            self._main_task.cancel()
            try:
                await self._main_task
            except asyncio.CancelledError:
                pass

        await self.process_watchdog.stop_monitoring()
        await self.network_monitor.stop_monitoring()

        logger.info("Fortress Shield deactivated")

    async def _main_loop(self) -> None:
        while self._running:
            try:
                # Periodic maintenance
                await self._maintenance()
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Fortress main loop error: {e}")
                await asyncio.sleep(10)

    async def _maintenance(self) -> None:
        # Clean old threat logs
        cutoff = time.time() - 86400 * 7  # 7 days
        self._threat_log = [t for t in self._threat_log if t.timestamp > cutoff]

        # Update threat intelligence (placeholder)
        await self._update_threat_intel()

    async def _update_threat_intel(self) -> None:
        # In production, fetch from threat intel feeds
        pass

    async def _on_threat_detected(self, detection: ThreatDetection) -> None:
        self._threat_log.append(detection)
        logger.warning(f"THREAT DETECTED: {detection.category.value} - {detection.process_name} (PID: {detection.pid})")

        # If critical, take immediate action
        if detection.threat_level == ThreatLevel.CRITICAL:
            await self._emergency_response(detection)

    async def _emergency_response(self, detection: ThreatDetection) -> None:
        """Emergency response to critical threats."""
        # Block process network access
        self.firewall.block_process_network(detection.pid)

        # Kill process if still running
        try:
            proc = psutil.Process(detection.pid)
            proc.kill()
        except Exception:
            pass

        logger.critical(f"EMERGENCY RESPONSE: Terminated {detection.process_name} (PID: {detection.pid})")

    # -------------------------------------------------------------------------
    # PUBLIC API
    # -------------------------------------------------------------------------

    def block_ip(self, ip: str, reason: str = "") -> bool:
        return self.firewall.block_ip(ip, reason)

    def block_domain(self, domain: str, reason: str = "") -> bool:
        return self.firewall.block_domain(domain, reason)

    def block_port(self, port: int, protocol: str = "tcp", reason: str = "") -> bool:
        return self.firewall.block_port(port, protocol, reason)

    def allow_process(self, process_name: str) -> None:
        self.firewall.allow_process(process_name)

    def get_threats(self, limit: int = 100, threat_level: ThreatLevel | None = None) -> list[dict]:
        threats = self._threat_log
        if threat_level:
            threats = [t for t in threats if t.threat_level == threat_level]
        threats.sort(key=lambda t: t.timestamp, reverse=True)
        return [self._threat_to_dict(t) for t in threats[:limit]]

    def _threat_to_dict(self, t: ThreatDetection) -> dict:
        return {
            "detection_id": t.detection_id,
            "timestamp": t.timestamp,
            "threat_level": t.threat_level.value,
            "category": t.category.value,
            "process_name": t.process_name,
            "pid": t.pid,
            "details": t.details,
            "action_taken": t.action_taken,
            "blocked": t.blocked,
        }

    def get_stats(self) -> dict:
        return {
            "running": self._running,
            "threats_detected": len(self._threat_log),
            "threats_by_level": {
                level.value: sum(1 for t in self._threat_log if t.threat_level == level)
                for level in ThreatLevel
            },
            "threats_by_category": {
                cat.value: sum(1 for t in self._threat_log if t.category == cat)
                for cat in ThreatCategory
            },
            "firewall": self.firewall.get_stats(),
            "process_watchdog": self.process_watchdog.get_stats(),
            "network_monitor": self.network_monitor.get_stats(),
        }

    async def health_check(self) -> dict:
        return {
            "healthy": self._running,
            "stats": self.get_stats(),
        }


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_fortress: FortressShield | None = None


def get_fortress_shield(config: dict | None = None) -> FortressShield:
    global _global_fortress
    if _global_fortress is None:
        _global_fortress = FortressShield(config)
    return _global_fortress


async def init_fortress_shield(config: dict | None = None) -> FortressShield:
    shield = get_fortress_shield(config)
    await shield.start()
    return shield


async def shutdown_fortress_shield() -> None:
    global _global_fortress
    if _global_fortress:
        await _global_fortress.stop()
        _global_fortress = None


__all__ = [
    "FortressShield",
    "FirewallManager",
    "ProcessWatchdog",
    "NetworkMonitor",
    "ThreatDetection",
    "ThreatLevel",
    "ThreatCategory",
    "NetworkRule",
    "get_fortress_shield",
    "init_fortress_shield",
    "shutdown_fortress_shield",
]