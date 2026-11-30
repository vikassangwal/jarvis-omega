"""
JARVIS OMEGA - API Module
==========================
FastAPI routes and endpoints.
"""

from .voice_routes import router as voice_router

__all__ = [
    "voice_router",
]