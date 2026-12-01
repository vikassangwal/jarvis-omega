"""
JARVIS OMEGA - Mobile Automation
Appium/ADB integration for Android/iOS automation
"""

import asyncio
import base64
import json
import os
import shlex
import subprocess
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional, Union

try:
    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    from appium.options.ios import XCUITestOptions
    from appium.webdriver.common.appiumby import AppiumBy
    APPIUM_AVAILABLE = True
except ImportError:
    APPIUM_AVAILABLE = False
    webdriver = None
    UiAutomator2Options = None
    XCUITestOptions = None
    AppiumBy = None


class MobilePlatform(str, Enum):
    """Mobile platforms"""
    ANDROID = "android"
    IOS = "ios"


@dataclass
class MobileConfig:
    """Mobile automation configuration"""
    platform: MobilePlatform = MobilePlatform.ANDROID
    device_name: str = "emulator-5554"  # Android device ID or iOS UDID
    platform_version: str = "13"  # Android API level or iOS version
    app_package: str = ""  # Android package name (e.g., com.example.app)
    app_activity: str = ""  # Android activity name
    bundle_id: str = ""  # iOS bundle ID
    app_path: str = ""  # Path to .apk or .ipa
    appium_url: str = "http://localhost:4723"
    automation_name: str = ""  # UiAutomator2, XCUITest
    no_reset: bool = True
    full_reset: bool = False
    new_command_timeout: int = 300
    language: str = "en"
    locale: str = "US"


@dataclass
class MobileElement:
    """Mobile UI element"""
    element_id: str
    selector: str
    selector_type: str  # id, xpath, accessibility_id, class_name, uiautomator, predicate
    text: str = ""
    bounds: dict = field(default_factory=dict)  # x, y, width, height
    center: tuple[int, int] = (0, 0)
    enabled: bool = True
    visible: bool = True
    clickable: bool = False
    attributes: dict = field(default_factory=dict)


@dataclass
class MobileActionResult:
    """Result of mobile action"""
    success: bool
    action: str
    element: Optional[MobileElement] = None
    screenshot: Optional[bytes] = None
    error: str = ""
    timestamp: float = field(default_factory=time.time)


class MobileAutomation:
    """
    Mobile automation using Appium.
    Supports Android (UiAutomator2) and iOS (XCUITest).
    """

    def __init__(self, config: MobileConfig):
        self.config = config
        self.driver = None
        self._session_id = None
        self._screenshot_cache = None

    async def initialize(self) -> bool:
        """Initialize Appium session"""
        if not APPIUM_AVAILABLE:
            raise RuntimeError("Appium not installed. Run: pip install appium-python-client")

        try:
            if self.config.platform == MobilePlatform.ANDROID:
                await self._init_android()
            elif self.config.platform == MobilePlatform.IOS:
                await self._init_ios()
            else:
                raise ValueError(f"Unsupported platform: {self.config.platform}")

            return True
        except Exception as e:
            raise RuntimeError(f"Failed to initialize mobile automation: {e}")

    async def _init_android(self):
        """Initialize Android session"""
        options = UiAutomator2Options()
        options.platform_name = "Android"
        options.device_name = self.config.device_name
        options.platform_version = self.config.platform_version
        options.automation_name = self.config.automation_name or "UiAutomator2"
        options.app_package = self.config.app_package
        options.app_activity = self.config.app_activity
        if self.config.app_path:
            options.app = self.config.app_path
        options.no_reset = self.config.no_reset
        options.full_reset = self.config.full_reset
        options.new_command_timeout = self.config.new_command_timeout
        options.language = self.config.language
        options.locale = self.config.locale

        self.driver = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: webdriver.Remote(self.config.appium_url, options=options)
        )
        self._session_id = self.driver.session_id

    async def _init_ios(self):
        """Initialize iOS session"""
        options = XCUITestOptions()
        options.platform_name = "iOS"
        options.device_name = self.config.device_name
        options.platform_version = self.config.platform_version
        options.automation_name = self.config.automation_name or "XCUITest"
        options.bundle_id = self.config.bundle_id
        if self.config.app_path:
            options.app = self.config.app_path
        options.no_reset = self.config.no_reset
        options.full_reset = self.config.full_reset
        options.new_command_timeout = self.config.new_command_timeout
        options.language = self.config.language
        options.locale = self.config.locale

        self.driver = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: webdriver.Remote(self.config.appium_url, options=options)
        )
        self._session_id = self.driver.session_id

    async def close(self):
        """Close Appium session"""
        if self.driver:
            await asyncio.get_event_loop().run_in_executor(None, self.driver.quit)
            self.driver = None
            self._session_id = None

    # Element finding

    async def _find_raw_element(
        self,
        selector: str,
        by: str = "id",
    ):
        """Find raw Appium element"""
        if not self.driver:
            return None

        try:
            by_type = self._get_by_type(by)
            return await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.driver.find_element(by_type, selector)
            )
        except Exception:
            return None

    async def find_element(
        self,
        selector: str,
        by: str = "id",
        timeout: int = 10,
    ) -> Optional[MobileElement]:
        """Find single element"""
        element = await self._find_raw_element(selector, by)
        if not element:
            return None
        try:
            return await self._element_to_model(element, selector, by)
        except Exception:
            return None

    async def find_elements(
        self,
        selector: str,
        by: str = "id",
    ) -> list[MobileElement]:
        """Find multiple elements"""
        if not self.driver:
            return []

        try:
            by_type = self._get_by_type(by)
            elements = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.driver.find_elements(by_type, selector)
            )
            return [await self._element_to_model(e, selector, by) for e in elements]
        except Exception:
            return []

    def _get_by_type(self, by: str):
        """Convert string to AppiumBy"""
        by_map = {
            "id": AppiumBy.ID,
            "xpath": AppiumBy.XPATH,
            "accessibility_id": AppiumBy.ACCESSIBILITY_ID,
            "class_name": AppiumBy.CLASS_NAME,
            "uiautomator": AppiumBy.ANDROID_UIAUTOMATOR,
            "predicate": AppiumBy.IOS_PREDICATE,
            "class_chain": AppiumBy.IOS_CLASS_CHAIN,
        }
        return by_map.get(by, AppiumBy.ID)

    async def _element_to_model(
        self,
        element,
        selector: str,
        by: str,
    ) -> MobileElement:
        """Convert Appium element to MobileElement"""
        # Get element properties
        bounds = await asyncio.get_event_loop().run_in_executor(
            None, lambda: element.rect
        )
        text = await asyncio.get_event_loop().run_in_executor(
            None, lambda: element.text
        )
        enabled = await asyncio.get_event_loop().run_in_executor(
            None, lambda: element.is_enabled()
        )
        displayed = await asyncio.get_event_loop().run_in_executor(
            None, lambda: element.is_displayed()
        )

        center = (0, 0)
        if bounds:
            center = (bounds['x'] + bounds['width'] // 2, bounds['y'] + bounds['height'] // 2)

        return MobileElement(
            element_id=element.id,
            selector=selector,
            selector_type=by,
            text=text or "",
            bounds=bounds or {},
            center=center,
            enabled=enabled,
            visible=displayed,
        )

    # Actions

    async def click(
        self,
        selector: str = None,
        by: str = "id",
        x: int = None,
        y: int = None,
    ) -> MobileActionResult:
        """Click element or coordinates"""
        if not self.driver:
            return MobileActionResult(success=False, action="click", error="No driver")

        try:
            if x is not None and y is not None:
                # Click coordinates
                await asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda: self.driver.tap([(x, y)])
                )
                return MobileActionResult(success=True, action="click_coordinates")
            else:
                # Click element
                raw_element = await self._find_raw_element(selector, by)
                if not raw_element:
                    return MobileActionResult(success=False, action="click", error="Element not found")

                element = await self._element_to_model(raw_element, selector, by)
                await asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda: raw_element.click()
                )
                return MobileActionResult(success=True, action="click", element=element)
        except Exception as e:
            return MobileActionResult(success=False, action="click", error=str(e))

    async def type_text(
        self,
        selector: str,
        text: str,
        by: str = "id",
        clear_first: bool = True,
    ) -> MobileActionResult:
        """Type text into element"""
        if not self.driver:
            return MobileActionResult(success=False, action="type", error="No driver")

        try:
            raw_element = await self._find_raw_element(selector, by)
            if not raw_element:
                return MobileActionResult(success=False, action="type", error="Element not found")

            element = await self._element_to_model(raw_element, selector, by)
            if clear_first:
                await asyncio.get_event_loop().run_in_executor(
                    None, lambda: raw_element.clear()
                )

            await asyncio.get_event_loop().run_in_executor(
                None, lambda: raw_element.send_keys(text)
            )
            return MobileActionResult(success=True, action="type", element=element)
        except Exception as e:
            return MobileActionResult(success=False, action="type", error=str(e))

    async def swipe(
        self,
        start_x: int,
        start_y: int,
        end_x: int,
        end_y: int,
        duration: int = 500,
    ) -> MobileActionResult:
        """Swipe gesture"""
        if not self.driver:
            return MobileActionResult(success=False, action="swipe", error="No driver")

        try:
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.driver.swipe(start_x, start_y, end_x, end_y, duration)
            )
            return MobileActionResult(success=True, action="swipe")
        except Exception as e:
            return MobileActionResult(success=False, action="swipe", error=str(e))

    async def scroll(
        self,
        direction: str = "down",
        selector: str = None,
        by: str = "id",
    ) -> MobileActionResult:
        """Scroll in direction or to element"""
        if not self.driver:
            return MobileActionResult(success=False, action="scroll", error="No driver")

        try:
            if selector:
                # Scroll to element
                element = await self.find_element(selector, by)
                if element:
                    await asyncio.get_event_loop().run_in_executor(
                        None,
                        lambda: self.driver.execute_script("mobile: scroll", {"element": element.element_id})
                    )
            else:
                # Scroll direction
                size = await self.get_window_size()
                center_x = size['width'] // 2
                center_y = size['height'] // 2

                if direction == "down":
                    await self.swipe(center_x, center_y + 200, center_x, center_y - 200)
                elif direction == "up":
                    await self.swipe(center_x, center_y - 200, center_x, center_y + 200)
                elif direction == "left":
                    await self.swipe(center_x + 200, center_y, center_x - 200, center_y)
                elif direction == "right":
                    await self.swipe(center_x - 200, center_y, center_x + 200, center_y)

            return MobileActionResult(success=True, action="scroll")
        except Exception as e:
            return MobileActionResult(success=False, action="scroll", error=str(e))

    async def press_key(self, key: str) -> MobileActionResult:
        """Press hardware key (Android)"""
        if not self.driver:
            return MobileActionResult(success=False, action="press_key", error="No driver")

        try:
            key_codes = {
                "home": 3, "back": 4, "menu": 82, "search": 84,
                "volume_up": 24, "volume_down": 25, "power": 26,
                "camera": 27, "enter": 66, "dpad_up": 19, "dpad_down": 20,
                "dpad_left": 21, "dpad_right": 22, "dpad_center": 23,
            }
            code = key_codes.get(key.lower())
            if code:
                await asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda: self.driver.press_keycode(code)
                )
            else:
                # Try as text
                await asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda: self.driver.execute_script("mobile: pressKey", {"key": key})
                )
            return MobileActionResult(success=True, action="press_key")
        except Exception as e:
            return MobileActionResult(success=False, action="press_key", error=str(e))

    async def get_window_size(self) -> dict:
        """Get window size"""
        if not self.driver:
            return {"width": 0, "height": 0}
        return await asyncio.get_event_loop().run_in_executor(
            None, lambda: self.driver.get_window_size()
        )

    async def get_page_source(self) -> str:
        """Get page source XML"""
        if not self.driver:
            return ""
        return await asyncio.get_event_loop().run_in_executor(
            None, lambda: self.driver.page_source
        )

    async def take_screenshot(self, path: str = None) -> bytes:
        """Take screenshot"""
        if not self.driver:
            return b""

        screenshot_b64 = await asyncio.get_event_loop().run_in_executor(
            None, lambda: self.driver.get_screenshot_as_base64()
        )

        screenshot_bytes = base64.b64decode(screenshot_b64)

        if path:
            with open(path, "wb") as f:
                f.write(screenshot_bytes)

        return screenshot_bytes

    # App management

    async def install_app(self, app_path: str) -> bool:
        """Install app"""
        if not self.driver:
            return False

        try:
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.driver.install_app(app_path)
            )
            return True
        except Exception:
            return False

    async def remove_app(self, package_or_bundle: str) -> bool:
        """Remove app"""
        if not self.driver:
            return False

        try:
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.driver.remove_app(package_or_bundle)
            )
            return True
        except Exception:
            return False

    async def launch_app(self) -> bool:
        """Launch app"""
        if not self.driver:
            return False

        try:
            await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.driver.launch_app()
            )
            return True
        except Exception:
            return False

    async def close_app(self) -> bool:
        """Close app"""
        if not self.driver:
            return False

        try:
            await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.driver.close_app()
            )
            return True
        except Exception:
            return False

    async def terminate_app(self, package_or_bundle: str) -> bool:
        """Terminate app"""
        if not self.driver:
            return False

        try:
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.driver.terminate_app(package_or_bundle)
            )
            return True
        except Exception:
            return False

    async def activate_app(self, package_or_bundle: str) -> bool:
        """Activate/bring app to foreground"""
        if not self.driver:
            return False

        try:
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.driver.activate_app(package_or_bundle)
            )
            return True
        except Exception:
            return False

    # Device interaction

    async def set_location(self, latitude: float, longitude: float, altitude: float = 0) -> bool:
        """Set GPS location"""
        if not self.driver:
            return False

        try:
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.driver.set_location(latitude, longitude, altitude)
            )
            return True
        except Exception:
            return False

    async def shake_device(self) -> bool:
        """Shake device"""
        if not self.driver:
            return False

        try:
            await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.driver.shake()
            )
            return True
        except Exception:
            return False

    async def lock_device(self, seconds: int = None) -> bool:
        """Lock device"""
        if not self.driver:
            return False

        try:
            if seconds:
                await asyncio.get_event_loop().run_in_executor(
                    None, lambda: self.driver.lock(seconds)
                )
            else:
                await asyncio.get_event_loop().run_in_executor(
                    None, lambda: self.driver.lock()
                )
            return True
        except Exception:
            return False

    async def unlock_device(self) -> bool:
        """Unlock device"""
        if not self.driver:
            return False

        try:
            await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.driver.unlock()
            )
            return True
        except Exception:
            return False

    # ADB helpers (Android only)

    async def adb_shell(self, command: str) -> str:
        """Execute ADB shell command"""
        if self.config.platform != MobilePlatform.ANDROID:
            return ""

        try:
            full_cmd = ["adb", "-s", str(self.config.device_name), "shell", *shlex.split(command)]
            result = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: subprocess.run(full_cmd, shell=False, capture_output=True, text=True, timeout=30)
            )
            return result.stdout
        except Exception:
            return ""

    async def adb_push(self, local_path: str, remote_path: str) -> bool:
        """Push file to device"""
        try:
            full_cmd = ["adb", "-s", str(self.config.device_name), "push", str(local_path), str(remote_path)]
            result = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: subprocess.run(full_cmd, shell=False, capture_output=True, timeout=60)
            )
            return result.returncode == 0
        except Exception:
            return False

    async def adb_pull(self, remote_path: str, local_path: str) -> bool:
        """Pull file from device"""
        try:
            full_cmd = ["adb", "-s", str(self.config.device_name), "pull", str(remote_path), str(local_path)]
            result = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: subprocess.run(full_cmd, shell=False, capture_output=True, timeout=60)
            )
            return result.returncode == 0
        except Exception:
            return False

    async def start_screen_record(self, path: str = "/sdcard/recording.mp4") -> bool:
        """Start screen recording (Android)"""
        return bool(await self.adb_shell(f"screenrecord {shlex.quote(path)}"))

    async def stop_screen_record(self) -> str:
        """Stop screen recording and return path"""
        # This is simplified - in practice you'd need to track the PID
        return "/sdcard/recording.mp4"


# ADB-only automation (without Appium)
class ADBAutomation:
    """Android automation using ADB directly"""

    def __init__(self, device_id: str = None):
        self.device_id = device_id or "emulator-5554"

    async def tap(self, x: int, y: int) -> bool:
        """Tap coordinates"""
        cmd = ["adb", "-s", str(self.device_id), "shell", "input", "tap", str(int(x)), str(int(y))]
        result = await asyncio.get_event_loop().run_in_executor(
            None, lambda: subprocess.run(cmd, shell=False, capture_output=True)
        )
        return result.returncode == 0

    async def swipe(self, x1: int, y1: int, x2: int, y2: int, duration: int = 500) -> bool:
        """Swipe"""
        cmd = [
            "adb", "-s", str(self.device_id), "shell", "input", "swipe",
            str(int(x1)), str(int(y1)), str(int(x2)), str(int(y2)), str(int(duration)),
        ]
        result = await asyncio.get_event_loop().run_in_executor(
            None, lambda: subprocess.run(cmd, shell=False, capture_output=True)
        )
        return result.returncode == 0

    async def type_text(self, text: str) -> bool:
        """Type text (escapes spaces)"""
        escaped = text.replace(" ", "%s")
        cmd = ["adb", "-s", str(self.device_id), "shell", "input", "text", escaped]
        result = await asyncio.get_event_loop().run_in_executor(
            None, lambda: subprocess.run(cmd, shell=False, capture_output=True)
        )
        return result.returncode == 0

    async def press_key(self, keycode: int) -> bool:
        """Press keycode"""
        cmd = ["adb", "-s", str(self.device_id), "shell", "input", "keyevent", str(int(keycode))]
        result = await asyncio.get_event_loop().run_in_executor(
            None, lambda: subprocess.run(cmd, shell=False, capture_output=True)
        )
        return result.returncode == 0

    async def screenshot(self, path: str = "/sdcard/screenshot.png") -> bytes:
        """Take screenshot"""
        cmd = ["adb", "-s", str(self.device_id), "shell", "screencap", "-p", path]
        await asyncio.get_event_loop().run_in_executor(
            None, lambda: subprocess.run(cmd, shell=False, capture_output=True)
        )
        # Pull screenshot
        local_path = f"./screenshot_{int(time.time())}.png"
        pull_cmd = ["adb", "-s", str(self.device_id), "pull", path, local_path]
        await asyncio.get_event_loop().run_in_executor(
            None, lambda: subprocess.run(pull_cmd, shell=False, capture_output=True)
        )
        if Path(local_path).exists():
            return Path(local_path).read_bytes()
        return b""

    async def get_ui_hierarchy(self) -> str:
        """Get UI hierarchy dump"""
        cmd = ["adb", "-s", str(self.device_id), "shell", "uiautomator", "dump", "/sdcard/ui.xml"]
        await asyncio.get_event_loop().run_in_executor(
            None, lambda: subprocess.run(cmd, shell=False, capture_output=True)
        )
        pull_cmd = ["adb", "-s", str(self.device_id), "pull", "/sdcard/ui.xml", "./ui.xml"]
        await asyncio.get_event_loop().run_in_executor(
            None, lambda: subprocess.run(pull_cmd, shell=False, capture_output=True)
        )
        if Path("./ui.xml").exists():
            return Path("./ui.xml").read_text()
        return ""