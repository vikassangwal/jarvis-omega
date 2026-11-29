"""
JARVIS OMEGA - Headless Daemon
===============================
Background execution engine that continues working when screen is locked,
lid is closed, or display is off. Supports cross-platform power management
and remote wake-up via network/WoL.
"""

from __future__ import annotations

import asyncio
import logging
import platform
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Awaitable, Optional

logger = logging.getLogger("jarvis.core.headless_daemon")


# =============================================================================
# PLATFORM DETECTION & POWER MANAGEMENT
# =============================================================================

SYSTEM = platform.system().lower()
IS_WINDOWS = SYSTEM == "windows"
IS_MACOS = SYSTEM == "darwin"
IS_LINUX = SYSTEM == "linux"


class PowerState(Enum):
    ACTIVE = "active"
    SCREEN_OFF = "screen_off"
    LID_CLOSED = "lid_closed"
    SUSPENDED = "suspended"
    HIBERNATING = "hibernating"
    UNKNOWN = "unknown"


@dataclass
class DaemonConfig:
    """Configuration for headless daemon."""
    enabled: bool = True
    check_interval: int = 10  # seconds
    keep_awake_on_ac: bool = True
    prevent_sleep_on_task: bool = True
    wake_on_lan: bool = True
    network_wake_port: int = 9
    allow_background_tasks: list[str] = field(default_factory=lambda: [
        "download", "render", "scrape", "email", "backup", "sync", "monitor"
    ])


@dataclass
class BackgroundTask:
    """A task that can run in headless mode."""
    task_id: str
    name: str
    coro: Callable[..., Awaitable[Any]]
    args: tuple = field(default_factory=tuple)
    kwargs: dict = field(default_factory=dict)
    priority: int = 0
    requires_network: bool = True
    requires_display: bool = False
    max_duration: float = 3600  # 1 hour default
    created_at: float = field(default_factory=time.time)
    started_at: float = 0.0
    metadata: dict = field(default_factory=dict)


# =============================================================================
# POWER STATE MONITOR
# =============================================================================

class PowerMonitor:
    """Cross-platform power state monitoring."""

    def __init__(self):
        self._last_state = PowerState.UNKNOWN
        self._callbacks: list[Callable[[PowerState, PowerState], Awaitable[None]]] = []
        self._monitoring = False
        self._monitor_task: asyncio.Task | None = None

    def add_callback(self, callback: Callable[[PowerState, PowerState], Awaitable[None]]) -> None:
        self._callbacks.append(callback)

    async def start_monitoring(self, interval: float = 5.0) -> None:
        """Start monitoring power state."""
        if self._monitoring:
            return
        self._monitoring = True
        self._monitor_task = asyncio.create_task(self._monitor_loop(interval))
        logger.info("Power monitoring started")

    async def stop_monitoring(self) -> None:
        self._monitoring = False
        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
        logger.info("Power monitoring stopped")

    async def _monitor_loop(self, interval: float) -> None:
        while self._monitoring:
            try:
                new_state = await self.get_power_state()
                if new_state != self._last_state:
                    old_state = self._last_state
                    self._last_state = new_state
                    for callback in self._callbacks:
                        try:
                            await callback(old_state, new_state)
                        except Exception as e:
                            logger.error(f"Power state callback error: {e}")
            except Exception as e:
                logger.error(f"Power monitor error: {e}")

            await asyncio.sleep(interval)

    async def get_power_state(self) -> PowerState:
        """Get current power state."""
        if IS_WINDOWS:
            return await self._get_windows_power_state()
        elif IS_MACOS:
            return await self._get_macos_power_state()
        elif IS_LINUX:
            return await self._get_linux_power_state()
        return PowerState.UNKNOWN

    async def _get_windows_power_state(self) -> PowerState:
        try:
            import ctypes
            from ctypes import wintypes

            # Check if screen is off
            user32 = ctypes.windll.user32
            # Get monitor power state
            # This is a simplified check - real implementation would use
            # GetDevicePowerState or WMI queries
            return PowerState.ACTIVE
        except Exception:
            return PowerState.UNKNOWN

    async def _get_macos_power_state(self) -> PowerState:
        try:
            # Use pmset to check power state
            result = subprocess.run(
                ["pmset", "-g", "ps"],
                capture_output=True, text=True, timeout=5
            )
            output = result.stdout.lower()

            if "sleep" in output or "darkwake" in output:
                return PowerState.SCREEN_OFF
            elif "lid" in output:
                return PowerState.LID_CLOSED

            # Check display sleep
            result = subprocess.run(
                ["pmset", "-g", "log", "-n", "1"],
                capture_output=True, text=True, timeout=5
            )
            if "Display is turned off" in result.stdout:
                return PowerState.SCREEN_OFF

            return PowerState.ACTIVE
        except Exception:
            return PowerState.UNKNOWN

    async def _get_linux_power_state(self) -> PowerState:
        try:
            # Check systemd/logind for lid state
            result = subprocess.run(
                ["loginctl", "show-session", "$XDG_SESSION_ID", "-p", "IdleHint"],
                capture_output=True, text=True, timeout=5, shell=True
            )
            if "IdleHint=yes" in result.stdout:
                return PowerState.SCREEN_OFF

            # Check lid state
            lid_paths = [
                "/proc/acpi/button/lid/LID/state",
                "/proc/acpi/button/lid/LID0/state",
            ]
            for lid_path in lid_paths:
                try:
                    with open(lid_path) as f:
                        if "closed" in f.read().lower():
                            return PowerState.LID_CLOSED
                except Exception:
                    pass

            return PowerState.ACTIVE
        except Exception:
            return PowerState.UNKNOWN


# =============================================================================
# WAKE ON LAN
# =============================================================================

class WakeOnLan:
    """Wake-on-LAN support for remote wake-up."""

    def __init__(self, port: int = 9):
        self.port = port
        self._mac_address = self._get_mac_address()

    def _get_mac_address(self) -> str:
        """Get primary MAC address."""
        try:
            import uuid
            mac = uuid.getnode()
            return ':'.join(['{:02x}'.format((mac >> elements) & 0xff)
                             for elements in range(0, 2*6, 2)][::-1])
        except Exception:
            return "00:00:00:00:00:00"

    def create_magic_packet(self, mac: str | None = None) -> bytes:
        """Create WoL magic packet."""
        mac = mac or self._mac_address
        mac_bytes = bytes.fromhex(mac.replace(":", "").replace("-", ""))
        return b"\xff" * 6 + mac_bytes * 16

    async def send_wake_packet(self, broadcast_ip: str = "255.255.255.255", mac: str | None = None) -> bool:
        """Send wake-on-LAN packet."""
        try:
            packet = self.create_magic_packet(mac)

            # Create UDP socket
            transport, protocol = await asyncio.get_event_loop().create_datagram_endpoint(
                lambda: asyncio.DatagramProtocol(),
                remote_addr=(broadcast_ip, self.port),
                allow_broadcast=True,
            )

            transport.sendto(packet)
            transport.close()
            return True
        except Exception as e:
            logger.error(f"WoL send failed: {e}")
            return False


# =============================================================================
# HEADLESS DAEMON
# =============================================================================

class HeadlessDaemon:
    """
    Background execution daemon that keeps JARVIS running
    when screen is off, lid closed, or system suspended.
    """

    def __init__(self, config: DaemonConfig | None = None):
        self.config = config or DaemonConfig()
        self.power_monitor = PowerMonitor()
        self.wol = WakeOnLan(self.config.network_wake_port)

        self._tasks: dict[str, BackgroundTask] = {}
        self._running_tasks: dict[str, asyncio.Task] = {}
        self._task_queue: asyncio.Queue = asyncio.Queue()
        self._running = False
        self._daemon_task: asyncio.Task | None = None
        self._worker_tasks: list[asyncio.Task] = []
        self._max_workers = 4

        # Power state callbacks
        self.power_monitor.add_callback(self._on_power_state_change)

        # Prevent sleep handle
        self._sleep_prevented = False

    async def start(self) -> None:
        """Start the headless daemon."""
        if self._running:
            return

        if not self.config.enabled:
            logger.info("Headless daemon disabled in config")
            return

        self._running = True

        # Start power monitoring
        await self.power_monitor.start_monitoring(self.config.check_interval)

        # Start worker pool
        for i in range(self._max_workers):
            task = asyncio.create_task(self._worker_loop(i))
            self._worker_tasks.append(task)

        # Start main daemon loop
        self._daemon_task = asyncio.create_task(self._daemon_loop())

        logger.info("Headless daemon started")

    async def stop(self) -> None:
        """Stop the headless daemon."""
        self._running = False

        # Cancel all running tasks
        for task in self._running_tasks.values():
            task.cancel()
        if self._running_tasks:
            await asyncio.gather(*self._running_tasks.values(), return_exceptions=True)

        # Cancel workers
        for task in self._worker_tasks:
            task.cancel()
        if self._worker_tasks:
            await asyncio.gather(*self._worker_tasks, return_exceptions=True)

        # Stop daemon loop
        if self._daemon_task:
            self._daemon_task.cancel()
            try:
                await self._daemon_task
            except asyncio.CancelledError:
                pass

        # Stop power monitoring
        await self.power_monitor.stop_monitoring()

        # Release sleep prevention
        await self._release_sleep_prevention()

        logger.info("Headless daemon stopped")

    # -------------------------------------------------------------------------
    # TASK MANAGEMENT
    # -------------------------------------------------------------------------

    def submit_task(self, task: BackgroundTask) -> str:
        """Submit a background task for headless execution."""
        self._tasks[task.task_id] = task
        self._task_queue.put_nowait(task.task_id)
        logger.info(f"Submitted background task: {task.name} ({task.task_id})")
        return task.task_id

    def submit_coro(
        self,
        coro: Callable[..., Awaitable[Any]],
        name: str,
        *args,
        priority: int = 0,
        requires_network: bool = True,
        requires_display: bool = False,
        max_duration: float = 3600,
        **kwargs,
    ) -> str:
        """Convenience method to submit a coroutine as background task."""
        import uuid
        task = BackgroundTask(
            task_id=str(uuid.uuid4()),
            name=name,
            coro=coro,
            args=args,
            kwargs=kwargs,
            priority=priority,
            requires_network=requires_network,
            requires_display=requires_display,
            max_duration=max_duration,
        )
        return self.submit_task(task)

    def get_task_status(self, task_id: str) -> dict | None:
        """Get status of a background task."""
        task = self._tasks.get(task_id)
        if not task:
            return None

        running = task_id in self._running_tasks
        return {
            "task_id": task.task_id,
            "name": task.name,
            "running": running,
            "priority": task.priority,
            "requires_network": task.requires_network,
            "requires_display": task.requires_display,
            "created_at": task.created_at,
            "started_at": task.started_at,
            "metadata": task.metadata,
        }

    def cancel_task(self, task_id: str) -> bool:
        """Cancel a background task."""
        if task_id in self._running_tasks:
            self._running_tasks[task_id].cancel()
            del self._running_tasks[task_id]
            return True
        return False

    # -------------------------------------------------------------------------
    # DAEMON LOOP
    # -------------------------------------------------------------------------

    async def _daemon_loop(self) -> None:
        """Main daemon loop - monitors system and manages tasks."""
        while self._running:
            try:
                # Check power state and manage sleep prevention
                await self._manage_sleep_prevention()

                # Clean up completed tasks
                self._cleanup_tasks()

                await asyncio.sleep(self.config.check_interval)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Daemon loop error: {e}")
                await asyncio.sleep(5)

    async def _worker_loop(self, worker_id: int) -> None:
        """Worker loop for executing background tasks."""
        while self._running:
            try:
                task_id = await self._task_queue.get()
                task = self._tasks.get(task_id)

                if not task:
                    continue

                # Check if task can run in current power state
                power_state = await self.power_monitor.get_power_state()
                if not self._can_run_task(task, power_state):
                    # Re-queue for later
                    await asyncio.sleep(10)
                    self._task_queue.put_nowait(task_id)
                    continue

                # Execute task
                await self._execute_task(task)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Worker {worker_id} error: {e}")
                await asyncio.sleep(1)

    async def _execute_task(self, task: BackgroundTask) -> None:
        """Execute a background task with timeout and error handling."""
        task.started_at = time.time()
        self._running_tasks[task.task_id] = asyncio.current_task()

        try:
            # Prevent sleep during task execution
            if self.config.prevent_sleep_on_task:
                await self._prevent_sleep()

            # Execute with timeout
            if asyncio.iscoroutinefunction(task.coro):
                await asyncio.wait_for(
                    task.coro(*task.args, **task.kwargs),
                    timeout=task.max_duration,
                )
            else:
                await asyncio.wait_for(
                    asyncio.to_thread(task.coro, *task.args, **task.kwargs),
                    timeout=task.max_duration,
                )

            logger.info(f"Background task completed: {task.name}")

        except asyncio.TimeoutError:
            logger.warning(f"Background task timed out: {task.name}")
        except asyncio.CancelledError:
            logger.info(f"Background task cancelled: {task.name}")
        except Exception as e:
            logger.error(f"Background task failed: {task.name} - {e}")
        finally:
            # Release sleep prevention
            if self.config.prevent_sleep_on_task:
                await self._release_sleep_prevention()

            if task.task_id in self._running_tasks:
                del self._running_tasks[task.task_id]

    def _can_run_task(self, task: BackgroundTask, power_state: PowerState) -> bool:
        """Check if task can run in current power state."""
        # Tasks requiring display cannot run when screen is off
        if task.requires_display and power_state in [PowerState.SCREEN_OFF, PowerState.LID_CLOSED]:
            return False

        # Tasks requiring network cannot run in airplane mode / no network
        if task.requires_network and power_state == PowerState.SUSPENDED:
            return False

        # Check if task type is allowed in headless mode
        if power_state in [PowerState.SCREEN_OFF, PowerState.LID_CLOSED]:
            allowed = any(t in task.name.lower() for t in self.config.allow_background_tasks)
            if not allowed:
                return False

        return True

    # -------------------------------------------------------------------------
    # SLEEP PREVENTION
    # -------------------------------------------------------------------------

    async def _prevent_sleep(self) -> None:
        """Prevent system sleep."""
        if self._sleep_prevented:
            return

        try:
            if IS_WINDOWS:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(
                    0x80000000 | 0x00000001  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
                )
            elif IS_MACOS:
                # Use caffeinate
                self._caffeinate_proc = subprocess.Popen(["caffeinate", "-d", "-i", "-s", "-u"])
            elif IS_LINUX:
                # Use systemd-inhibit
                self._inhibit_proc = subprocess.Popen([
                    "systemd-inhibit",
                    "--what=sleep:idle",
                    "--who=JARVIS",
                    "--why=Background task execution",
                    "sleep", "infinity"
                ])

            self._sleep_prevented = True
            logger.debug("Sleep prevention activated")

        except Exception as e:
            logger.error(f"Failed to prevent sleep: {e}")

    async def _release_sleep_prevention(self) -> None:
        """Release sleep prevention."""
        if not self._sleep_prevented:
            return

        try:
            if IS_WINDOWS:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)  # ES_CONTINUOUS
            elif IS_MACOS:
                if hasattr(self, '_caffeinate_proc'):
                    self._caffeinate_proc.terminate()
            elif IS_LINUX:
                if hasattr(self, '_inhibit_proc'):
                    self._inhibit_proc.terminate()

            self._sleep_prevented = False
            logger.debug("Sleep prevention released")

        except Exception as e:
            logger.error(f"Failed to release sleep prevention: {e}")

    async def _manage_sleep_prevention(self) -> None:
        """Manage sleep prevention based on running tasks and power state."""
        power_state = await self.power_monitor.get_power_state()

        # Prevent sleep if running tasks that require it
        has_active_tasks = any(
            self.config.prevent_sleep_on_task
            for task_id in self._running_tasks
        )

        if has_active_tasks and not self._sleep_prevented:
            await self._prevent_sleep()
        elif not has_active_tasks and self._sleep_prevented:
            await self._release_sleep_prevention()

        # On AC power, keep awake if configured
        if self.config.keep_awake_on_ac:
            on_ac = await self._is_on_ac_power()
            if on_ac and power_state == PowerState.SCREEN_OFF and not self._sleep_prevented:
                await self._prevent_sleep()

    async def _is_on_ac_power(self) -> bool:
        """Check if system is on AC power."""
        try:
            if IS_WINDOWS:
                import ctypes
                from ctypes import wintypes
                SYSTEM_POWER_STATUS = ctypes.Structure
                SYSTEM_POWER_STATUS._fields_ = [
                    ("ACLineStatus", wintypes.BYTE),
                    ("BatteryFlag", wintypes.BYTE),
                    ("BatteryLifePercent", wintypes.BYTE),
                    ("Reserved1", wintypes.BYTE),
                    ("BatteryLifeTime", wintypes.DWORD),
                    ("BatteryFullLifeTime", wintypes.DWORD),
                ]
                status = SYSTEM_POWER_STATUS()
                ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
                return status.ACLineStatus == 1
            elif IS_MACOS:
                result = subprocess.run(["pmset", "-g", "ps"], capture_output=True, text=True)
                return "AC Power" in result.stdout
            elif IS_LINUX:
                # Check /sys/class/power_supply
                import glob
                for supply in glob.glob("/sys/class/power_supply/*"):
                    try:
                        with open(f"{supply}/type") as f:
                            if f.read().strip() == "Mains":
                                with open(f"{supply}/online") as f:
                                    return f.read().strip() == "1"
                    except Exception:
                        pass
        except Exception:
            pass
        return True  # Default to true if uncertain

    # -------------------------------------------------------------------------
    # POWER STATE CALLBACKS
    # -------------------------------------------------------------------------

    async def _on_power_state_change(self, old_state: PowerState, new_state: PowerState) -> None:
        """Handle power state changes."""
        logger.info(f"Power state changed: {old_state.value} -> {new_state.value}")

        # If going to sleep/suspend, save state and pause non-critical tasks
        if new_state in [PowerState.SUSPENDED, PowerState.HIBERNATING]:
            await self._prepare_for_suspend()

        # If waking up, resume tasks
        if old_state in [PowerState.SUSPENDED, PowerState.HIBERNATING] and new_state == PowerState.ACTIVE:
            await self._resume_from_suspend()

    async def _prepare_for_suspend(self) -> None:
        """Prepare for system suspend."""
        # Cancel display-requiring tasks
        for task_id, task in list(self._running_tasks.items()):
            bg_task = self._tasks.get(task_id)
            if bg_task and bg_task.requires_display:
                task.cancel()
                logger.info(f"Cancelled display task due to suspend: {bg_task.name}")

    async def _resume_from_suspend(self) -> None:
        """Resume after system wake."""
        logger.info("System resumed from suspend")
        # Re-queue any tasks that were waiting

    # -------------------------------------------------------------------------
    # UTILITIES
    # -------------------------------------------------------------------------

    def _cleanup_tasks(self) -> None:
        """Remove completed tasks from tracking."""
        completed = [
            task_id for task_id, task in self._running_tasks.items()
            if task.done()
        ]
        for task_id in completed:
            if task_id in self._running_tasks:
                del self._running_tasks[task_id]

    def get_status(self) -> dict:
        """Get daemon status."""
        return {
            "running": self._running,
            "power_state": self.power_monitor._last_state.value,
            "sleep_prevented": self._sleep_prevented,
            "queued_tasks": self._task_queue.qsize(),
            "running_tasks": len(self._running_tasks),
            "total_tasks": len(self._tasks),
            "workers": len(self._worker_tasks),
        }


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_headless_daemon: HeadlessDaemon | None = None


def get_headless_daemon(config: DaemonConfig | None = None) -> HeadlessDaemon:
    """Get or create global headless daemon instance."""
    global _global_headless_daemon
    if _global_headless_daemon is None:
        _global_headless_daemon = HeadlessDaemon(config)
    return _global_headless_daemon


async def init_headless_daemon(config: DaemonConfig | None = None) -> HeadlessDaemon:
    """Initialize and start the headless daemon."""
    daemon = get_headless_daemon(config)
    await daemon.start()
    return daemon


async def shutdown_headless_daemon() -> None:
    """Shutdown the global headless daemon."""
    global _global_headless_daemon
    if _global_headless_daemon:
        await _global_headless_daemon.stop()
        _global_headless_daemon = None


__all__ = [
    "HeadlessDaemon",
    "DaemonConfig",
    "BackgroundTask",
    "PowerMonitor",
    "PowerState",
    "WakeOnLan",
    "get_headless_daemon",
    "init_headless_daemon",
    "shutdown_headless_daemon",
]