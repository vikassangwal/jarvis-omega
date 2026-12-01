"""
JARVIS OMEGA - Smart Home Plugin
=================================
Home Assistant integration for smart home control.
Supports lights, switches, climate, media players, sensors, and automations.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Optional

try:
    import aiohttp
except ImportError:
    aiohttp = None  # type: ignore[assignment]

from .plugin_loader import BasePlugin, PluginManifest, PluginToolMixin
from tools.tool_registry import ToolRegistry, ToolMetadata, ToolParameter

logger = logging.getLogger("jarvis.plugins.smart_home")


# =============================================================================
# HOME ASSISTANT CLIENT
# =============================================================================

class HomeAssistantClient:
    """Home Assistant WebSocket and REST API client."""

    def __init__(
        self,
        url: str = "http://localhost:8123",
        token: str = "",
    ):
        self.url = url.rstrip("/")
        self.token = token
        self._session: aiohttp.ClientSession | None = None
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._ws_task: asyncio.Task | None = None
        self._message_id = 0
        self._pending: dict[int, asyncio.Future] = {}
        self._event_handlers: dict[str, list[callable]] = {}
        self._connected = False
        self._states: dict[str, dict] = {}

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self) -> None:
        if self._ws:
            await self._ws.close()
        if self._ws_task:
            self._ws_task.cancel()
            try:
                await self._ws_task
            except asyncio.CancelledError:
                pass
        if self._session and not self._session.closed:
            await self._session.close()

    async def connect(self) -> bool:
        """Connect to Home Assistant via WebSocket."""
        try:
            session = await self._get_session()
            ws_url = self.url.replace("http", "ws") + "/api/websocket"
            self._ws = await session.ws_connect(ws_url)

            # Authenticate
            auth_msg = await self._ws.receive_json()
            if auth_msg.get("type") == "auth_required":
                await self._ws.send_json({"type": "auth", "access_token": self.token})
                auth_result = await self._ws.receive_json()
                if auth_result.get("type") != "auth_ok":
                    logger.error(f"HA auth failed: {auth_result}")
                    return False

            self._connected = True
            self._ws_task = asyncio.create_task(self._ws_listener())

            # Subscribe to state changes
            await self._send_ws({"type": "subscribe_events", "event_type": "state_changed"})

            # Get initial states
            await self.fetch_states()

            logger.info("Connected to Home Assistant")
            return True

        except Exception as e:
            logger.error(f"HA connection failed: {e}")
            return False

    async def _send_ws(self, msg: dict) -> None:
        if self._ws and not self._ws.closed:
            self._message_id += 1
            msg["id"] = self._message_id
            await self._ws.send_json(msg)
            return self._message_id

    async def _ws_listener(self) -> None:
        """Listen for WebSocket messages."""
        try:
            async for msg in self._ws:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    data = msg.json()
                    await self._handle_ws_message(data)
                elif msg.type == aiohttp.WSMsgType.ERROR:
                    logger.error(f"HA WS error: {self._ws.exception()}")
                    break
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"HA WS listener error: {e}")

    async def _handle_ws_message(self, data: dict) -> None:
        msg_type = data.get("type")

        if msg_type == "result":
            msg_id = data.get("id")
            if msg_id in self._pending:
                future = self._pending.pop(msg_id)
                if not future.done():
                    future.set_result(data.get("result"))

        elif msg_type == "event":
            event = data.get("event", {})
            event_type = event.get("event_type")
            event_data = event.get("data", {})

            if event_type == "state_changed":
                entity_id = event_data.get("entity_id")
                new_state = event_data.get("new_state")
                old_state = event_data.get("old_state")
                if entity_id and new_state:
                    self._states[entity_id] = new_state
                    await self._trigger_event("state_changed", {
                        "entity_id": entity_id,
                        "new_state": new_state,
                        "old_state": old_state,
                    })

            # Trigger generic event handlers
            await self._trigger_event(event_type, event_data)

    async def _trigger_event(self, event_type: str, data: dict) -> None:
        for handler in self._event_handlers.get(event_type, []):
            try:
                await handler(data)
            except Exception as e:
                logger.error(f"Event handler error: {e}")

    def on_event(self, event_type: str, handler: callable) -> None:
        if event_type not in self._event_handlers:
            self._event_handlers[event_type] = []
        self._event_handlers[event_type].append(handler)

    # -------------------------------------------------------------------------
    # REST API METHODS
    # -------------------------------------------------------------------------

    async def _request(
        self,
        method: str,
        endpoint: str,
        json: dict | None = None,
    ) -> dict:
        session = await self._get_session()
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}

        async with session.request(
            method,
            f"{self.url}/api{endpoint}",
            headers=headers,
            json=json,
        ) as resp:
            if resp.status >= 400:
                error = await resp.text()
                raise RuntimeError(f"HA API error {resp.status}: {error}")
            if resp.content_type == "application/json":
                return await resp.json()
            return {"status": resp.status}

    async def fetch_states(self) -> list[dict]:
        """Fetch all entity states."""
        states = await self._request("GET", "/states")
        for state in states:
            self._states[state["entity_id"]] = state
        return states

    async def get_state(self, entity_id: str) -> dict | None:
        """Get state of specific entity."""
        if entity_id in self._states:
            return self._states[entity_id]
        try:
            return await self._request("GET", f"/states/{entity_id}")
        except Exception:
            return None

    async def call_service(
        self,
        domain: str,
        service: str,
        service_data: dict | None = None,
        target: dict | None = None,
    ) -> dict:
        """Call a Home Assistant service."""
        payload = service_data or {}
        if target:
            payload["target"] = target
        return await self._request("POST", f"/services/{domain}/{service}", json=payload)

    # -------------------------------------------------------------------------
    # CONVENIENCE METHODS
    # -------------------------------------------------------------------------

    # Lights
    async def light_turn_on(
        self,
        entity_id: str,
        brightness: int | None = None,
        color_temp: int | None = None,
        rgb_color: list[int] | None = None,
        transition: int | None = None,
    ) -> dict:
        data = {"entity_id": entity_id}
        if brightness is not None:
            data["brightness"] = max(0, min(255, brightness))
        if color_temp is not None:
            data["color_temp"] = color_temp
        if rgb_color is not None:
            data["rgb_color"] = rgb_color
        if transition is not None:
            data["transition"] = transition
        return await self.call_service("light", "turn_on", data)

    async def light_turn_off(self, entity_id: str, transition: int | None = None) -> dict:
        data = {"entity_id": entity_id}
        if transition is not None:
            data["transition"] = transition
        return await self.call_service("light", "turn_off", data)

    async def light_toggle(self, entity_id: str) -> dict:
        return await self.call_service("light", "toggle", {"entity_id": entity_id})

    # Switches
    async def switch_turn_on(self, entity_id: str) -> dict:
        return await self.call_service("switch", "turn_on", {"entity_id": entity_id})

    async def switch_turn_off(self, entity_id: str) -> dict:
        return await self.call_service("switch", "turn_off", {"entity_id": entity_id})

    async def switch_toggle(self, entity_id: str) -> dict:
        return await self.call_service("switch", "toggle", {"entity_id": entity_id})

    # Climate
    async def climate_set_temperature(
        self,
        entity_id: str,
        temperature: float,
        hvac_mode: str | None = None,
    ) -> dict:
        data = {"entity_id": entity_id, "temperature": temperature}
        if hvac_mode:
            data["hvac_mode"] = hvac_mode
        return await self.call_service("climate", "set_temperature", data)

    async def climate_set_hvac_mode(self, entity_id: str, hvac_mode: str) -> dict:
        return await self.call_service("climate", "set_hvac_mode", {"entity_id": entity_id, "hvac_mode": hvac_mode})

    async def climate_set_fan_mode(self, entity_id: str, fan_mode: str) -> dict:
        return await self.call_service("climate", "set_fan_mode", {"entity_id": entity_id, "fan_mode": fan_mode})

    async def climate_turn_off(self, entity_id: str) -> dict:
        return await self.call_service("climate", "turn_off", {"entity_id": entity_id})

    # Cover
    async def cover_open(self, entity_id: str) -> dict:
        return await self.call_service("cover", "open_cover", {"entity_id": entity_id})

    async def cover_close(self, entity_id: str) -> dict:
        return await self.call_service("cover", "close_cover", {"entity_id": entity_id})

    async def cover_stop(self, entity_id: str) -> dict:
        return await self.call_service("cover", "stop_cover", {"entity_id": entity_id})

    async def cover_set_position(self, entity_id: str, position: int) -> dict:
        return await self.call_service("cover", "set_cover_position", {"entity_id": entity_id, "position": position})

    # Media Player
    async def media_play(self, entity_id: str) -> dict:
        return await self.call_service("media_player", "media_play", {"entity_id": entity_id})

    async def media_pause(self, entity_id: str) -> dict:
        return await self.call_service("media_player", "media_pause", {"entity_id": entity_id})

    async def media_stop(self, entity_id: str) -> dict:
        return await self.call_service("media_player", "media_stop", {"entity_id": entity_id})

    async def media_next(self, entity_id: str) -> dict:
        return await self.call_service("media_player", "media_next_track", {"entity_id": entity_id})

    async def media_previous(self, entity_id: str) -> dict:
        return await self.call_service("media_player", "media_previous_track", {"entity_id": entity_id})

    async def media_volume_set(self, entity_id: str, volume: float) -> dict:
        return await self.call_service("media_player", "volume_set", {"entity_id": entity_id, "volume_level": max(0, min(1, volume))})

    async def media_volume_mute(self, entity_id: str, mute: bool) -> dict:
        return await self.call_service("media_player", "volume_mute", {"entity_id": entity_id, "is_volume_muted": mute})

    async def media_select_source(self, entity_id: str, source: str) -> dict:
        return await self.call_service("media_player", "select_source", {"entity_id": entity_id, "source": source})

    # Scripts & Automations
    async def script_turn_on(self, entity_id: str, variables: dict | None = None) -> dict:
        data = {"entity_id": entity_id}
        if variables:
            data["variables"] = variables
        return await self.call_service("script", "turn_on", data)

    async def automation_trigger(self, entity_id: str) -> dict:
        return await self.call_service("automation", "trigger", {"entity_id": entity_id})

    # Scenes
    async def scene_activate(self, entity_id: str) -> dict:
        return await self.call_service("scene", "turn_on", {"entity_id": entity_id})

    # Generic
    async def get_entities(self, domain: str | None = None) -> list[dict]:
        states = list(self._states.values())
        if domain:
            states = [s for s in states if s["entity_id"].startswith(f"{domain}.")]
        return states

    async def get_entity_state(self, entity_id: str) -> dict | None:
        return self._states.get(entity_id)

    async def search_entities(self, query: str) -> list[dict]:
        query_lower = query.lower()
        return [
            s for s in self._states.values()
            if query_lower in s["entity_id"].lower() or query_lower in s.get("attributes", {}).get("friendly_name", "").lower()
        ]


# =============================================================================
# SMART HOME PLUGIN
# =============================================================================

class SmartHomePlugin(BasePlugin, PluginToolMixin):
    """Home Assistant smart home integration plugin."""

    def __init__(self, config: dict | None = None, tool_registry: ToolRegistry | None = None):
        super().__init__(config, tool_registry)
        self.client = HomeAssistantClient(
            url=self.config.get("url", "http://localhost:8123"),
            token=self.config.get("token", ""),
        )

    def get_manifest(self) -> PluginManifest:
        return PluginManifest(
            name="smart_home",
            version="1.0.0",
            description="Home Assistant integration for smart home control",
            author="JARVIS OMEGA Team",
            keywords=["homeassistant", "smart home", "iot", "automation", "lights", "climate"],
            config_schema={
                "type": "object",
                "properties": {
                    "url": {"type": "string", "default": "http://localhost:8123"},
                    "token": {"type": "string", "description": "Long-lived access token"},
                },
                "required": ["token"],
            },
            required_permissions=["network", "iot"],
        )

    async def initialize(self) -> bool:
        if not self.config.get("token"):
            self.logger.warning("Home Assistant token not configured")
            return False

        return await self.client.connect()

    async def shutdown(self) -> None:
        await self.client.close()

    def register_tools(self, registry: ToolRegistry) -> None:
        """Register smart home tools."""

        # Helper to wrap async client methods
        def make_tool(method_name: str, description: str, params: list):
            target_name = method_name.removeprefix("ha_")
            async def tool_func(params_dict: dict) -> dict:
                method = getattr(self.client, method_name, None) or getattr(self.client, target_name)
                return await method(**params_dict)
            return tool_func

        # Light tools
        tools = [
            ("ha_light_turn_on", "ha_light_turn_on", "Turn on light", [
                ToolParameter("entity_id", "string", "Light entity ID", required=True),
                ToolParameter("brightness", "integer", "Brightness 0-255"),
                ToolParameter("color_temp", "integer", "Color temperature in mireds"),
                ToolParameter("rgb_color", "array", "RGB color [r, g, b]"),
                ToolParameter("transition", "integer", "Transition time in seconds"),
            ]),
            ("ha_light_turn_off", "ha_light_turn_off", "Turn off light", [
                ToolParameter("entity_id", "string", "Light entity ID", required=True),
                ToolParameter("transition", "integer", "Transition time in seconds"),
            ]),
            ("ha_light_toggle", "ha_light_toggle", "Toggle light", [
                ToolParameter("entity_id", "string", "Light entity ID", required=True),
            ]),

            # Switch
            ("ha_switch_turn_on", "ha_switch_turn_on", "Turn on switch", [
                ToolParameter("entity_id", "string", "Switch entity ID", required=True),
            ]),
            ("ha_switch_turn_off", "ha_switch_turn_off", "Turn off switch", [
                ToolParameter("entity_id", "string", "Switch entity ID", required=True),
            ]),
            ("ha_switch_toggle", "ha_switch_toggle", "Toggle switch", [
                ToolParameter("entity_id", "string", "Switch entity ID", required=True),
            ]),

            # Climate
            ("ha_climate_set_temp", "ha_climate_set_temperature", "Set climate temperature", [
                ToolParameter("entity_id", "string", "Climate entity ID", required=True),
                ToolParameter("temperature", "number", "Target temperature", required=True),
                ToolParameter("hvac_mode", "string", "HVAC mode: heat, cool, auto, off"),
            ]),
            ("ha_climate_set_mode", "ha_climate_set_hvac_mode", "Set HVAC mode", [
                ToolParameter("entity_id", "string", "Climate entity ID", required=True),
                ToolParameter("hvac_mode", "string", "Mode: heat, cool, auto, off, fan_only", required=True),
            ]),
            ("ha_climate_fan_mode", "ha_climate_set_fan_mode", "Set fan mode", [
                ToolParameter("entity_id", "string", "Climate entity ID", required=True),
                ToolParameter("fan_mode", "string", "Fan mode: auto, low, medium, high", required=True),
            ]),
            ("ha_climate_off", "ha_climate_turn_off", "Turn off climate", [
                ToolParameter("entity_id", "string", "Climate entity ID", required=True),
            ]),

            # Cover
            ("ha_cover_open", "ha_cover_open", "Open cover", [
                ToolParameter("entity_id", "string", "Cover entity ID", required=True),
            ]),
            ("ha_cover_close", "ha_cover_close", "Close cover", [
                ToolParameter("entity_id", "string", "Cover entity ID", required=True),
            ]),
            ("ha_cover_stop", "ha_cover_stop", "Stop cover", [
                ToolParameter("entity_id", "string", "Cover entity ID", required=True),
            ]),
            ("ha_cover_position", "ha_cover_set_position", "Set cover position", [
                ToolParameter("entity_id", "string", "Cover entity ID", required=True),
                ToolParameter("position", "integer", "Position 0-100", required=True),
            ]),

            # Media Player
            ("ha_media_play", "ha_media_play", "Play media", [
                ToolParameter("entity_id", "string", "Media player entity ID", required=True),
            ]),
            ("ha_media_pause", "ha_media_pause", "Pause media", [
                ToolParameter("entity_id", "string", "Media player entity ID", required=True),
            ]),
            ("ha_media_stop", "ha_media_stop", "Stop media", [
                ToolParameter("entity_id", "string", "Media player entity ID", required=True),
            ]),
            ("ha_media_next", "ha_media_next", "Next track", [
                ToolParameter("entity_id", "string", "Media player entity ID", required=True),
            ]),
            ("ha_media_previous", "ha_media_previous", "Previous track", [
                ToolParameter("entity_id", "string", "Media player entity ID", required=True),
            ]),
            ("ha_media_volume", "ha_media_volume_set", "Set volume", [
                ToolParameter("entity_id", "string", "Media player entity ID", required=True),
                ToolParameter("volume", "number", "Volume 0-1", required=True),
            ]),
            ("ha_media_mute", "ha_media_volume_mute", "Mute/unmute", [
                ToolParameter("entity_id", "string", "Media player entity ID", required=True),
                ToolParameter("mute", "boolean", "Mute state", required=True),
            ]),
            ("ha_media_source", "ha_media_select_source", "Select source", [
                ToolParameter("entity_id", "string", "Media player entity ID", required=True),
                ToolParameter("source", "string", "Source name", required=True),
            ]),

            # Scripts & Automations
            ("ha_script_run", "ha_script_turn_on", "Run script", [
                ToolParameter("entity_id", "string", "Script entity ID", required=True),
                ToolParameter("variables", "object", "Script variables"),
            ]),
            ("ha_automation_trigger", "ha_automation_trigger", "Trigger automation", [
                ToolParameter("entity_id", "string", "Automation entity ID", required=True),
            ]),

            # Scenes
            ("ha_scene_activate", "ha_scene_activate", "Activate scene", [
                ToolParameter("entity_id", "string", "Scene entity ID", required=True),
            ]),

            # Generic
            ("ha_get_state", "ha_get_state", "Get entity state", [
                ToolParameter("entity_id", "string", "Entity ID", required=True),
            ]),
            ("ha_get_entities", "ha_get_entities", "Get all entities", [
                ToolParameter("domain", "string", "Filter by domain"),
            ]),
            ("ha_search_entities", "ha_search_entities", "Search entities", [
                ToolParameter("query", "string", "Search query", required=True),
            ]),
            ("ha_call_service", "ha_call_service", "Call any service", [
                ToolParameter("domain", "string", "Service domain", required=True),
                ToolParameter("service", "string", "Service name", required=True),
                ToolParameter("service_data", "object", "Service data"),
                ToolParameter("target", "object", "Target entities"),
            ]),
        ]

        for name, method_name, desc, params in tools:
            tool_func = make_tool(method_name, desc, params)
            metadata = ToolMetadata(
                name=name,
                description=desc,
                category="smart_home",
                parameters=params,
                returns={"type": "object"},
                sandboxed=True,
                requires_approval=False,
                tags=["homeassistant", "smart_home", "iot"],
            )
            registry.register(name, tool_func, metadata)


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "SmartHomePlugin",
    "HomeAssistantClient",
    "register_smart_home_plugin",
]