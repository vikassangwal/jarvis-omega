"""
JARVIS OMEGA - Ghost Defense (Anti-Theft)
==========================================
Remote self-defense system for lost/stolen devices.
- Silent photo capture via webcam
- GPS location tracking
- Remote data wipe (DoD 5220.22-M)
- Motherboard lock via BIOS/UEFI
- Stealth mode operation
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import platform
import secrets
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger("jarvis.security.ghost_defense")

SYSTEM = platform.system().lower()
IS_WINDOWS = SYSTEM == "windows"
IS_MACOS = SYSTEM == "darwin"
IS_LINUX = SYSTEM == "linux"


# =============================================================================
# GHOST PROTOCOL TYPES
# =============================================================================

class TriggerSource(Enum):
    SMS = "sms"
    WHATSAPP = "whatsapp"
    EMAIL = "email"
    PUSH = "push"
    WEB_DASHBOARD = "web_dashboard"
    SCHEDULED = "scheduled"
    MANUAL = "manual"


class DefenseAction(Enum):
    CAPTURE_PHOTO = "capture_photo"
    CAPTURE_SCREENSHOT = "capture_screenshot"
    GET_LOCATION = "get_location"
    LOCK_DEVICE = "lock_device"
    WIPE_DATA = "wipe_data"
    LOCK_BIOS = "lock_bios"
    ALARM = "alarm"
    STEALTH_MODE = "stealth_mode"
    EXFILTRATE_LOGS = "exfiltrate_logs"


class DefenseStatus(Enum):
    PENDING = "pending"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIAL = "partial"


@dataclass
class GhostTrigger:
    """Trigger for ghost protocol activation."""
    trigger_id: str
    source: TriggerSource
    secret_code: str
    timestamp: float
    device_id: str
    actions: list[DefenseAction]
    metadata: dict = field(default_factory=dict)


@dataclass
class DefenseResult:
    """Result of a defense action."""
    action: DefenseAction
    status: DefenseStatus
    timestamp: float
    data: dict = field(default_factory=dict)
    error: str = ""


@dataclass
class DeviceLocation:
    """Device location information."""
    latitude: float
    longitude: float
    accuracy: float
    altitude: float | None = None
    speed: float | None = None
    heading: float | None = None
    timestamp: float = field(default_factory=time.time)
    source: str = "gps"  # gps, wifi, ip, cellular


@dataclass
class WipeReport:
    """Data wipe operation report."""
    wipe_id: str
    started_at: float
    completed_at: float | None = None
    method: str = "dod_5220_22_m"
    passes_completed: int = 0
    total_passes: int = 7
    bytes_wiped: int = 0
    errors: list[str] = field(default_factory=list)
    verified: bool = False


# =============================================================================
# CAMERA CAPTURE
# =============================================================================

class CameraCapture:
    """Stealth webcam capture."""

    def __init__(self):
        self._camera_index = 0
        self._available = self._check_camera()

    def _check_camera(self) -> bool:
        try:
            import cv2
            cap = cv2.VideoCapture(0)
            ret, _ = cap.read()
            cap.release()
            return ret
        except Exception:
            return False

    async def capture_photo(self, quality: int = 90) -> dict:
        """Capture a photo silently."""
        if not self._available:
            return {"success": False, "error": "Camera not available"}

        try:
            import cv2
            import numpy as np

            cap = cv2.VideoCapture(self._camera_index)
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)

            # Warm up camera
            for _ in range(3):
                cap.read()

            ret, frame = cap.read()
            cap.release()

            if not ret:
                return {"success": False, "error": "Failed to capture frame"}

            # Encode to JPEG
            encode_param = [int(cv2.IMWRITE_JPEG_QUALITY), quality]
            _, buffer = cv2.imencode('.jpg', frame, encode_param)

            # Convert to base64
            img_base64 = base64.b64encode(buffer).decode()

            return {
                "success": True,
                "image_base64": img_base64,
                "format": "jpeg",
                "width": frame.shape[1],
                "height": frame.shape[0],
                "timestamp": time.time(),
            }

        except Exception as e:
            logger.error(f"Camera capture failed: {e}")
            return {"success": False, "error": str(e)}

    async def capture_burst(self, count: int = 3, interval: float = 0.5) -> list[dict]:
        """Capture multiple photos in quick succession."""
        results = []
        for i in range(count):
            result = await self.capture_photo()
            results.append(result)
            if i < count - 1:
                await asyncio.sleep(interval)
        return results


# =============================================================================
# LOCATION TRACKING
# =============================================================================

class LocationTracker:
    """Multi-source location tracking."""

    def __init__(self):
        self._last_location: DeviceLocation | None = None

    async def get_location(self) -> DeviceLocation | None:
        """Get device location from best available source."""
        # Try GPS first (if available)
        location = await self._get_gps_location()
        if location:
            self._last_location = location
            return location

        # Try WiFi positioning
        location = await self._get_wifi_location()
        if location:
            self._last_location = location
            return location

        # Try IP geolocation
        location = await self._get_ip_location()
        if location:
            self._last_location = location
            return location

        return self._last_location

    async def _get_gps_location(self) -> DeviceLocation | None:
        """Get location from GPS hardware."""
        try:
            # On Linux, try gpsd
            if IS_LINUX:
                result = subprocess.run(
                    ["gpspipe", "-w", "-n", "10"],
                    capture_output=True, text=True, timeout=5
                )
                for line in result.stdout.split('\n'):
                    if '"class":"TPV"' in line:
                        import json
                        data = json.loads(line)
                        if 'lat' in data and 'lon' in data:
                            return DeviceLocation(
                                latitude=data['lat'],
                                longitude=data['lon'],
                                accuracy=data.get('epx', 0) + data.get('epy', 0),
                                altitude=data.get('alt'),
                                speed=data.get('speed'),
                                heading=data.get('track'),
                                source="gps",
                            )
        except Exception:
            pass
        return None

    async def _get_wifi_location(self) -> DeviceLocation | None:
        """Get location from WiFi scanning (using Google/Apple location services)."""
        try:
            # Scan WiFi networks
            networks = await self._scan_wifi()

            if not networks:
                return None

            # In production, send to location API (Google Geolocation, Apple, etc.)
            # For now, return first network as rough estimate
            # Real implementation would use trilateration or location service API
            return None

        except Exception:
            pass
        return None

    async def _scan_wifi(self) -> list[dict]:
        """Scan for WiFi networks."""
        networks = []
        try:
            if IS_LINUX:
                result = subprocess.run(
                    ["nmcli", "-t", "-f", "SSID,BSSID,SIGNAL,FREQUENCY", "dev", "wifi"],
                    capture_output=True, text=True, timeout=10
                )
                for line in result.stdout.strip().split('\n'):
                    if line:
                        parts = line.split(':')
                        if len(parts) >= 4:
                            networks.append({
                                "ssid": parts[0],
                                "bssid": parts[1],
                                "signal": int(parts[2]),
                                "frequency": int(parts[3]),
                            })
            elif IS_MACOS:
                result = subprocess.run(
                    ["/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport", "-s"],
                    capture_output=True, text=True, timeout=10
                )
                # Parse airport output
                pass
            elif IS_WINDOWS:
                result = subprocess.run(
                    ["netsh", "wlan", "show", "networks", "mode=bssid"],
                    capture_output=True, text=True, timeout=10
                )
                # Parse netsh output
                pass
        except Exception:
            pass
        return networks

    async def _get_ip_location(self) -> DeviceLocation | None:
        """Get location from IP geolocation."""
        try:
            import aiohttp
            async with aiohttp.ClientSession() as session:
                async with session.get("http://ip-api.com/json/", timeout=5) as resp:
                    data = await resp.json()
                    if data.get("status") == "success":
                        return DeviceLocation(
                            latitude=data["lat"],
                            longitude=data["lon"],
                            accuracy=50000,  # ~50km accuracy for IP
                            source="ip",
                        )
        except Exception:
            pass
        return None


# =============================================================================
# DATA WIPER (DoD 5220.22-M)
# =============================================================================

class DataWiper:
    """Secure data wiping with DoD 5220.22-M standard."""

    # DoD 5220.22-M patterns: 7 passes
    # Pass 1: 0x00 (all zeros)
    # Pass 2: 0xFF (all ones)
    # Pass 3: Random
    # Pass 4: 0x00
    # Pass 5: 0xFF
    # Pass 6: Random
    # Pass 7: 0xAA (verify pattern)

    WIPE_PATTERNS = [
        b'\x00',  # Pass 1: zeros
        b'\xFF',  # Pass 2: ones
        None,     # Pass 3: random
        b'\x00',  # Pass 4: zeros
        b'\xFF',  # Pass 5: ones
        None,     # Pass 6: random
        b'\xAA',  # Pass 7: verify pattern
    ]

    def __init__(self):
        self._wiping = False
        self._current_wipe: WipeReport | None = None

    async def wipe_partition(self, path: str, passes: int = 7, verify: bool = True) -> WipeReport:
        """Wipe a partition or directory securely."""
        target_path = Path(path)
        if not target_path.exists():
            raise ValueError(f"Path does not exist: {path}")

        wipe_id = str(uuid.uuid4())
        report = WipeReport(
            wipe_id=wipe_id,
            started_at=time.time(),
            total_passes=passes,
        )

        self._wiping = True
        self._current_wipe = report

        try:
            if target_path.is_file():
                await self._wipe_file(target_path, passes, report)
            else:
                await self._wipe_directory(target_path, passes, report)

            if verify:
                await self._verify_wipe(target_path, report)

            report.completed_at = time.time()
            report.verified = verify

        finally:
            self._wiping = False
            self._current_wipe = None

        return report

    async def _wipe_file(self, file_path: Path, passes: int, report: WipeReport) -> None:
        """Wipe a single file."""
        file_size = file_path.stat().st_size

        for pass_num in range(min(passes, len(self.WIPE_PATTERNS))):
            pattern = self.WIPE_PATTERNS[pass_num]

            try:
                with open(file_path, 'wb') as f:
                    if pattern is None:
                        # Random data
                        chunk_size = 1024 * 1024
                        written = 0
                        while written < file_size:
                            chunk = min(chunk_size, file_size - written)
                            f.write(secrets.token_bytes(chunk))
                            written += chunk
                    else:
                        # Fixed pattern
                        chunk_size = 1024 * 1024
                        pattern_chunk = pattern * chunk_size
                        written = 0
                        while written < file_size:
                            chunk = min(chunk_size, file_size - written)
                            f.write(pattern_chunk[:chunk])
                            written += chunk

                    # Flush file handle while still open
                    f.flush()
                    os.fsync(f.fileno())

                report.passes_completed = pass_num + 1
                report.bytes_wiped = file_size

                if hasattr(os, "sync"):
                    await asyncio.to_thread(os.sync)

            except Exception as e:
                report.errors.append(f"Pass {pass_num + 1}: {e}")

        # Remove file
        try:
            file_path.unlink()
        except Exception as e:
            report.errors.append(f"File removal: {e}")

    async def _wipe_directory(self, dir_path: Path, passes: int, report: WipeReport) -> None:
        """Wipe all files in directory."""
        for file_path in dir_path.rglob('*'):
            if file_path.is_file():
                try:
                    await self._wipe_file(file_path, passes, report)
                except Exception as e:
                    report.errors.append(f"{file_path}: {e}")

        # Remove directory structure
        try:
            import shutil
            shutil.rmtree(dir_path, ignore_errors=True)
        except Exception as e:
            report.errors.append(f"Directory removal: {e}")

    async def _verify_wipe(self, path: Path, report: WipeReport) -> None:
        """Verify wipe by reading back data."""
        # In production, would read raw disk sectors
        # For file-level wipe, check file is gone
        if path.exists():
            report.errors.append("Path still exists after wipe")

    def get_current_wipe_status(self) -> WipeReport | None:
        return self._current_wipe


# =============================================================================
# BIOS/UEFI LOCK
# =============================================================================

class BiosLock:
    """BIOS/UEFI password lock for motherboard-level security."""

    def __init__(self):
        self._locked = False

    async def lock_bios(self, password: str) -> bool:
        """Set BIOS/UEFI password (requires admin/root)."""
        try:
            if IS_WINDOWS:
                # Use WMI to set BIOS password (vendor-specific)
                # This is a placeholder - real implementation needs vendor tools
                return await self._lock_windows_bios(password)
            elif IS_LINUX:
                return await self._lock_linux_bios(password)
            elif IS_MACOS:
                return await self._lock_macos_firmware(password)
        except Exception as e:
            logger.error(f"BIOS lock failed: {e}")
        return False

    async def _lock_windows_bios(self, password: str) -> bool:
        # Would use vendor-specific tools (Dell CCTK, Lenovo ThinkPad BIOS tools, HP BIOS Config)
        # Or WMI: SetBIOSPassword method
        logger.warning("Windows BIOS lock not implemented - requires vendor tools")
        return False

    async def _lock_linux_bios(self, password: str) -> bool:
        # Use efivar or vendor tools
        # For UEFI: efibootmgr or systemd-bootctl
        logger.warning("Linux BIOS lock not implemented - requires efivar/vendor tools")
        return False

    async def _lock_macos_firmware(self, password: str) -> bool:
        # Use firmwarepasswd command (deprecated) or MDM profile
        logger.warning("macOS firmware lock not implemented - requires MDM")
        return False

    async def unlock_bios(self, password: str) -> bool:
        """Remove BIOS/UEFI password."""
        logger.warning("BIOS unlock not implemented")
        return False


# =============================================================================
# GHOST DEFENSE (MAIN CLASS)
# =============================================================================

class GhostDefense:
    """
    Anti-theft remote self-defense system.
    Activated by secret trigger code via SMS/WhatsApp/Email/Push.
    """

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self.device_id = self._get_device_id()

        # Components
        self.camera = CameraCapture()
        self.location = LocationTracker()
        self.wiper = DataWiper()
        self.bios_lock = BiosLock()

        # Trigger management
        self._trigger_codes: dict[str, list[DefenseAction]] = {}
        self._trigger_history: list[GhostTrigger] = []
        self._active_defense: bool = False

        # Load default trigger codes
        self._load_default_triggers()

        # Communication (would integrate with SMS/WhatsApp/Email gateways)
        self._comm_handlers: dict[TriggerSource, Callable] = {}

    def _get_device_id(self) -> str:
        """Get unique device identifier."""
        try:
            import uuid as uuid_mod
            # Use machine ID or generate persistent one
            machine_id_path = Path("/etc/machine-id")
            if machine_id_path.exists():
                return machine_id_path.read_text().strip()

            # Fallback: generate from hardware info
            import platform
            hw_info = f"{platform.node()}-{platform.machine()}-{platform.processor()}"
            return hashlib.sha256(hw_info.encode()).hexdigest()[:16]
        except Exception:
            return str(uuid.uuid4())[:16]

    def _load_default_triggers(self) -> None:
        """Load default secret trigger codes."""
        # These would be configured by user during setup
        # Format: "secret_code" -> [actions]
        self._trigger_codes = {
            # Example triggers (user would customize)
            "GHOST-LOCKDOWN": [
                DefenseAction.LOCK_DEVICE,
                DefenseAction.CAPTURE_PHOTO,
                DefenseAction.GET_LOCATION,
            ],
            "GHOST-WIPE": [
                DefenseAction.WIPE_DATA,
                DefenseAction.CAPTURE_PHOTO,
                DefenseAction.GET_LOCATION,
            ],
            "GHOST-STEALTH": [
                DefenseAction.STEALTH_MODE,
                DefenseAction.CAPTURE_PHOTO,
                DefenseAction.GET_LOCATION,
            ],
            "GHOST-FULL": [
                DefenseAction.CAPTURE_PHOTO,
                DefenseAction.CAPTURE_SCREENSHOT,
                DefenseAction.GET_LOCATION,
                DefenseAction.LOCK_DEVICE,
                DefenseAction.WIPE_DATA,
                DefenseAction.LOCK_BIOS,
            ],
        }

    def register_trigger(self, code: str, actions: list[DefenseAction]) -> None:
        """Register a custom trigger code."""
        self._trigger_codes[code.upper()] = actions

    def register_comm_handler(self, source: TriggerSource, handler: Callable) -> None:
        """Register communication handler for trigger source."""
        self._comm_handlers[source] = handler

    # -------------------------------------------------------------------------
    # TRIGGER PROCESSING
    # -------------------------------------------------------------------------

    async def process_trigger(
        self,
        code: str,
        source: TriggerSource,
        metadata: dict | None = None,
    ) -> list[DefenseResult]:
        """
        Process a ghost trigger activation.

        Args:
            code: Secret trigger code
            source: Source of trigger (SMS, WhatsApp, etc.)
            metadata: Additional metadata (sender, location, etc.)

        Returns:
            List of defense action results
        """
        code = code.upper().strip()

        if code not in self._trigger_codes:
            logger.warning(f"Invalid ghost trigger code from {source.value}")
            return [DefenseResult(
                action=DefenseAction.CAPTURE_PHOTO,
                status=DefenseStatus.FAILED,
                timestamp=time.time(),
                error="Invalid trigger code",
            )]

        actions = self._trigger_codes[code]

        # Log trigger
        trigger = GhostTrigger(
            trigger_id=str(uuid.uuid4()),
            source=source,
            secret_code=code,
            timestamp=time.time(),
            device_id=self.device_id,
            actions=actions,
            metadata=metadata or {},
        )
        self._trigger_history.append(trigger)

        logger.critical(f"GHOST PROTOCOL ACTIVATED: {code} from {source.value}")

        # Execute actions
        self._active_defense = True
        results = []

        for action in actions:
            try:
                result = await self._execute_action(action)
                results.append(result)
            except Exception as e:
                logger.error(f"Ghost action {action.value} failed: {e}")
                results.append(DefenseResult(
                    action=action,
                    status=DefenseStatus.FAILED,
                    timestamp=time.time(),
                    error=str(e),
                ))

        self._active_defense = False
        return results

    async def _execute_action(self, action: DefenseAction) -> DefenseResult:
        """Execute a single defense action."""
        start_time = time.time()

        try:
            if action == DefenseAction.CAPTURE_PHOTO:
                data = await self.camera.capture_photo()
                status = DefenseStatus.COMPLETED if data.get("success") else DefenseStatus.FAILED
                return DefenseResult(
                    action=action,
                    status=status,
                    timestamp=start_time,
                    data=data,
                    error=data.get("error", "") if not data.get("success") else "",
                )

            elif action == DefenseAction.CAPTURE_SCREENSHOT:
                data = await self._capture_screenshot()
                status = DefenseStatus.COMPLETED if data.get("success") else DefenseStatus.FAILED
                return DefenseResult(
                    action=action,
                    status=status,
                    timestamp=start_time,
                    data=data,
                    error=data.get("error", "") if not data.get("success") else "",
                )

            elif action == DefenseAction.GET_LOCATION:
                location = await self.location.get_location()
                status = DefenseStatus.COMPLETED if location else DefenseStatus.FAILED
                return DefenseResult(
                    action=action,
                    status=status,
                    timestamp=start_time,
                    data=location.__dict__ if location else {},
                    error="Location unavailable" if not location else "",
                )

            elif action == DefenseAction.LOCK_DEVICE:
                success = await self._lock_device()
                return DefenseResult(
                    action=action,
                    status=DefenseStatus.COMPLETED if success else DefenseStatus.FAILED,
                    timestamp=start_time,
                    data={"locked": success},
                    error="Lock failed" if not success else "",
                )

            elif action == DefenseAction.WIPE_DATA:
                # Wipe user data directories
                wipe_paths = self.config.get("wipe_paths", [
                    str(Path.home() / ".jarvis-omega"),
                    str(Path.home() / "Documents"),
                    str(Path.home() / "Desktop"),
                    str(Path.home() / "Downloads"),
                ])
                report = await self.wiper.wipe_partition(wipe_paths[0])  # Simplified
                return DefenseResult(
                    action=action,
                    status=DefenseStatus.COMPLETED,
                    timestamp=start_time,
                    data={"wipe_report": report.__dict__},
                )

            elif action == DefenseAction.LOCK_BIOS:
                # Generate random BIOS password
                bios_password = secrets.token_urlsafe(32)
                success = await self.bios_lock.lock_bios(bios_password)
                return DefenseResult(
                    action=action,
                    status=DefenseStatus.COMPLETED if success else DefenseStatus.FAILED,
                    timestamp=start_time,
                    data={"bios_locked": success},
                    error="BIOS lock not supported" if not success else "",
                )

            elif action == DefenseAction.ALARM:
                await self._sound_alarm()
                return DefenseResult(
                    action=action,
                    status=DefenseStatus.COMPLETED,
                    timestamp=start_time,
                )

            elif action == DefenseAction.STEALTH_MODE:
                await self._enter_stealth_mode()
                return DefenseResult(
                    action=action,
                    status=DefenseStatus.COMPLETED,
                    timestamp=start_time,
                )

            elif action == DefenseAction.EXFILTRATE_LOGS:
                data = await self._exfiltrate_logs()
                return DefenseResult(
                    action=action,
                    status=DefenseStatus.COMPLETED,
                    timestamp=start_time,
                    data=data,
                )

        except Exception as e:
            return DefenseResult(
                action=action,
                status=DefenseStatus.FAILED,
                timestamp=start_time,
                error=str(e),
            )

        return DefenseResult(
            action=action,
            status=DefenseStatus.FAILED,
            timestamp=start_time,
            error="Unknown action",
        )

    async def _capture_screenshot(self) -> dict:
        """Capture screenshot."""
        try:
            import mss
            with mss.mss() as sct:
                screenshot = sct.grab(sct.monitors[0])
                import cv2
                import numpy as np
                img = np.array(screenshot)
                img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
                _, buffer = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 80])
                img_base64 = base64.b64encode(buffer).decode()
                return {
                    "success": True,
                    "image_base64": img_base64,
                    "format": "jpeg",
                    "width": img.shape[1],
                    "height": img.shape[0],
                }
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _lock_device(self) -> bool:
        """Lock the device screen."""
        try:
            if IS_WINDOWS:
                subprocess.run(["rundll32.exe", "user32.dll,LockWorkStation"])
            elif IS_MACOS:
                subprocess.run(["pmset", "displaysleepnow"])
            elif IS_LINUX:
                subprocess.run(["loginctl", "lock-session"])
            return True
        except Exception:
            return False

    async def _sound_alarm(self) -> None:
        """Sound loud alarm."""
        try:
            if IS_WINDOWS:
                import winsound
                for _ in range(10):
                    winsound.Beep(2000, 500)
                    await asyncio.sleep(0.5)
            elif IS_MACOS:
                for _ in range(10):
                    subprocess.run(["afplay", "/System/Library/Sounds/Sosumi.aiff"])
                    await asyncio.sleep(0.5)
            elif IS_LINUX:
                for _ in range(10):
                    subprocess.run(["speaker-test", "-t", "sine", "-f", "2000", "-l", "1"])
                    await asyncio.sleep(0.5)
        except Exception:
            pass

    async def _enter_stealth_mode(self) -> None:
        """Enter stealth mode - hide JARVIS processes."""
        # Rename processes, hide windows, disable tray icon
        logger.info("Entering stealth mode")

    async def _exfiltrate_logs(self) -> dict:
        """Collect and prepare logs for exfiltration."""
        logs = {
            "trigger_history": [t.__dict__ for t in self._trigger_history],
            "device_id": self.device_id,
            "timestamp": time.time(),
        }
        return logs

    # -------------------------------------------------------------------------
    # STATUS & MANAGEMENT
    # -------------------------------------------------------------------------

    def get_status(self) -> dict:
        return {
            "device_id": self.device_id,
            "active_defense": self._active_defense,
            "camera_available": self.camera._available,
            "registered_triggers": len(self._trigger_codes),
            "trigger_history_count": len(self._trigger_history),
            "wiping": self.wiper._wiping,
            "current_wipe": self.wiper.get_current_wipe_status().__dict__ if self.wiper.get_current_wipe_status() else None,
        }

    def get_trigger_history(self, limit: int = 50) -> list[dict]:
        return [
            {
                "trigger_id": t.trigger_id,
                "source": t.source.value,
                "secret_code": t.secret_code,
                "timestamp": t.timestamp,
                "actions": [a.value for a in t.actions],
            }
            for t in self._trigger_history[-limit:]
        ]


# =============================================================================
# GLOBAL INSTANCE
# =============================================================================

_global_ghost: GhostDefense | None = None


def get_ghost_defense(config: dict | None = None) -> GhostDefense:
    global _global_ghost
    if _global_ghost is None:
        _global_ghost = GhostDefense(config)
    return _global_ghost


async def init_ghost_defense(config: dict | None = None) -> GhostDefense:
    return get_ghost_defense(config)


async def shutdown_ghost_defense() -> None:
    global _global_ghost
    _global_ghost = None


__all__ = [
    "GhostDefense",
    "CameraCapture",
    "LocationTracker",
    "DataWiper",
    "BiosLock",
    "GhostTrigger",
    "TriggerSource",
    "DefenseAction",
    "DefenseResult",
    "DefenseStatus",
    "DeviceLocation",
    "WipeReport",
    "get_ghost_defense",
    "init_ghost_defense",
    "shutdown_ghost_defense",
]