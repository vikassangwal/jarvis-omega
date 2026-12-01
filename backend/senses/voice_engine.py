"""
JARVIS OMEGA - Voice Engine Facade
===================================
Provides the VoiceEngine lifecycle wrapper expected by main.py, delegating
to VoiceManager and handling audio frames / TTS playback gracefully.
"""

from __future__ import annotations

import base64
import logging
from typing import Any, Optional

from senses.voice_manager import VoiceConfig, VoiceManager, get_voice_manager

logger = logging.getLogger("jarvis.senses.voice_engine")


class VoiceEngine:
    """High-level Voice Engine wrapping VoiceManager."""

    def __init__(
        self,
        websocket_manager: Any = None,
        event_bus: Any = None,
        config: VoiceConfig | None = None,
    ):
        self.websocket_manager = websocket_manager
        self.event_bus = event_bus
        self.config = config or VoiceConfig()
        self.manager: VoiceManager = get_voice_manager(
            config=self.config,
            websocket_manager=websocket_manager,
            event_bus=event_bus,
        )
        self._running = False

    async def start(self) -> bool:
        """Initialize and start the voice subsystem."""
        ok = await self.manager.initialize()
        if ok:
            await self.manager.start()
            self._running = True
        return ok

    async def stop(self) -> None:
        """Stop the voice subsystem."""
        self._running = False
        await self.manager.stop()

    async def process_audio(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Process incoming audio payload from WebSocket."""
        audio_b64 = payload.get("audio_base64") or payload.get("audio")
        text = payload.get("text")

        if text:
            # Direct text-to-speech synthesis request
            audio_out = await self.manager.speak(
                text=text,
                language=payload.get("language"),
                voice=payload.get("voice"),
                interrupt=payload.get("interrupt", True),
            )
            raw_audio = audio_out.to_bytes() if hasattr(audio_out, "to_bytes") else bytes(audio_out or b"")
            encoded = base64.b64encode(raw_audio).decode("ascii") if raw_audio else ""
            return {"status": "ok", "audio_base64": encoded, "text": text}

        if not audio_b64:
            return {"status": "error", "error": "audio_base64 or text is required"}

        try:
            import numpy as np

            raw = base64.b64decode(audio_b64)
            samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            result = await self.manager.stt.transcribe(
                samples,
                sample_rate=payload.get("sample_rate", self.config.sample_rate),
                language=payload.get("language"),
            )
            return {
                "status": "ok",
                "text": result.text,
                "language": result.language,
                "confidence": result.confidence,
            }
        except Exception as e:
            logger.error(f"Audio processing error: {e}")
            return {"status": "error", "error": str(e)}

    def get_status(self) -> dict[str, Any]:
        return {"running": self._running, **self.manager.get_status()}


__all__ = ["VoiceEngine"]
