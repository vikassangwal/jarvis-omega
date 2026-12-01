"""
JARVIS OMEGA - Spotify Plugin
==============================
Spotify integration for music control, playback, and discovery.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Any, Optional

try:
    import aiohttp
except ImportError:
    aiohttp = None  # type: ignore[assignment]

from .plugin_loader import BasePlugin, PluginManifest, PluginToolMixin
from tools.tool_registry import ToolRegistry, ToolMetadata, ToolParameter

logger = logging.getLogger("jarvis.plugins.spotify")


# =============================================================================
# SPOTIFY API CLIENT
# =============================================================================

class SpotifyClient:
    """Spotify Web API client."""

    BASE_URL = "https://api.spotify.com/v1"
    AUTH_URL = "https://accounts.spotify.com/api/token"

    def __init__(
        self,
        client_id: str = "",
        client_secret: str = "",
        redirect_uri: str = "http://localhost:8888/callback",
    ):
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self._access_token = ""
        self._refresh_token = ""
        self._token_expires = 0
        self._session: aiohttp.ClientSession | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    def _get_auth_header(self) -> dict:
        credentials = f"{self.client_id}:{self.client_secret}"
        encoded = base64.b64encode(credentials.encode()).decode()
        return {"Authorization": f"Basic {encoded}", "Content-Type": "application/x-www-form-urlencoded"}

    async def _refresh_access_token(self) -> bool:
        if not self._refresh_token:
            return False

        try:
            session = await self._get_session()
            async with session.post(
                self.AUTH_URL,
                headers=self._get_auth_header(),
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": self._refresh_token,
                },
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    self._access_token = data["access_token"]
                    self._token_expires = time.time() + data["expires_in"] - 60
                    if "refresh_token" in data:
                        self._refresh_token = data["refresh_token"]
                    return True
        except Exception as e:
            logger.error(f"Token refresh failed: {e}")
        return False

    async def _ensure_token(self) -> bool:
        if time.time() >= self._token_expires:
            return await self._refresh_access_token()
        return bool(self._access_token)

    def get_auth_url(self, scopes: list[str] | None = None, state: str = "") -> str:
        scopes = scopes or [
            "user-read-playback-state",
            "user-modify-playback-state",
            "user-read-currently-playing",
            "user-read-recently-played",
            "user-top-read",
            "playlist-read-private",
            "playlist-modify-public",
            "playlist-modify-private",
        ]
        scope_str = " ".join(scopes)
        params = {
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": self.redirect_uri,
            "scope": scope_str,
            "state": state or hashlib.sha256(os.urandom(32)).hexdigest()[:16],
            "show_dialog": "true",
        }
        query = "&".join(f"{k}={v}" for k, v in params.items())
        return f"https://accounts.spotify.com/authorize?{query}"

    async def exchange_code(self, code: str) -> bool:
        try:
            session = await self._get_session()
            async with session.post(
                self.AUTH_URL,
                headers=self._get_auth_header(),
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": self.redirect_uri,
                },
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    self._access_token = data["access_token"]
                    self._refresh_token = data["refresh_token"]
                    self._token_expires = time.time() + data["expires_in"] - 60
                    return True
        except Exception as e:
            logger.error(f"Code exchange failed: {e}")
        return False

    async def _request(
        self,
        method: str,
        endpoint: str,
        params: dict | None = None,
        json: dict | None = None,
    ) -> dict:
        if not await self._ensure_token():
            raise RuntimeError("No valid access token")

        session = await self._get_session()
        headers = {"Authorization": f"Bearer {self._access_token}"}

        async with session.request(
            method,
            f"{self.BASE_URL}{endpoint}",
            headers=headers,
            params=params,
            json=json,
        ) as resp:
            if resp.status == 401:
                # Token expired, try refresh once
                if await self._refresh_access_token():
                    return await self._request(method, endpoint, params, json)
                raise RuntimeError("Authentication failed")

            if resp.status >= 400:
                error_text = await resp.text()
                raise RuntimeError(f"Spotify API error {resp.status}: {error_text}")

            if resp.content_type == "application/json":
                return await resp.json()
            return {"status": resp.status, "text": await resp.text()}

    # -------------------------------------------------------------------------
    # PLAYBACK CONTROL
    # -------------------------------------------------------------------------

    async def get_playback_state(self) -> dict:
        return await self._request("GET", "/me/player")

    async def start_playback(self, device_id: str | None = None, context_uri: str | None = None, uris: list[str] | None = None, position_ms: int = 0) -> dict:
        data = {}
        if device_id:
            data["device_id"] = device_id
        if context_uri:
            data["context_uri"] = context_uri
        if uris:
            data["uris"] = uris
        if position_ms:
            data["position_ms"] = position_ms
        return await self._request("PUT", "/me/player/play", json=data)

    async def pause_playback(self, device_id: str | None = None) -> dict:
        params = {}
        if device_id:
            params["device_id"] = device_id
        return await self._request("PUT", "/me/player/pause", params=params)

    async def next_track(self, device_id: str | None = None) -> dict:
        params = {}
        if device_id:
            params["device_id"] = device_id
        return await self._request("POST", "/me/player/next", params=params)

    async def previous_track(self, device_id: str | None = None) -> dict:
        params = {}
        if device_id:
            params["device_id"] = device_id
        return await self._request("POST", "/me/player/previous", params=params)

    async def seek_to_position(self, position_ms: int, device_id: str | None = None) -> dict:
        params = {"position_ms": position_ms}
        if device_id:
            params["device_id"] = device_id
        return await self._request("PUT", "/me/player/seek", params=params)

    async def set_volume(self, volume_percent: int, device_id: str | None = None) -> dict:
        params = {"volume_percent": max(0, min(100, volume_percent))}
        if device_id:
            params["device_id"] = device_id
        return await self._request("PUT", "/me/player/volume", params=params)

    async def set_repeat(self, state: str, device_id: str | None = None) -> dict:
        params = {"state": state}
        if device_id:
            params["device_id"] = device_id
        return await self._request("PUT", "/me/player/repeat", params=params)

    async def set_shuffle(self, state: bool, device_id: str | None = None) -> dict:
        params = {"state": state}
        if device_id:
            params["device_id"] = device_id
        return await self._request("PUT", "/me/player/shuffle", params=params)

    async def get_available_devices(self) -> dict:
        return await self._request("GET", "/me/player/devices")

    async def transfer_playback(self, device_ids: list[str], play: bool = True) -> dict:
        return await self._request("PUT", "/me/player", json={"device_ids": device_ids, "play": play})

    # -------------------------------------------------------------------------
    # PLAYLIST & LIBRARY
    # -------------------------------------------------------------------------

    async def get_current_track(self) -> dict:
        return await self._request("GET", "/me/player/currently-playing")

    async def get_recently_played(self, limit: int = 20) -> dict:
        return await self._request("GET", "/me/player/recently-played", params={"limit": limit})

    async def get_user_playlists(self, limit: int = 50) -> dict:
        return await self._request("GET", "/me/playlists", params={"limit": limit})

    async def get_playlist(self, playlist_id: str) -> dict:
        return await self._request("GET", f"/playlists/{playlist_id}")

    async def create_playlist(self, name: str, public: bool = False, description: str = "") -> dict:
        # Get user ID first
        user = await self._request("GET", "/me")
        user_id = user["id"]
        return await self._request(
            "POST",
            f"/users/{user_id}/playlists",
            json={"name": name, "public": public, "description": description},
        )

    async def add_tracks_to_playlist(self, playlist_id: str, uris: list[str]) -> dict:
        return await self._request(
            "POST",
            f"/playlists/{playlist_id}/tracks",
            json={"uris": uris},
        )

    async def remove_tracks_from_playlist(self, playlist_id: str, uris: list[str]) -> dict:
        return await self._request(
            "DELETE",
            f"/playlists/{playlist_id}/tracks",
            json={"tracks": [{"uri": uri} for uri in uris]},
        )

    async def get_saved_tracks(self, limit: int = 20) -> dict:
        return await self._request("GET", "/me/tracks", params={"limit": limit})

    async def save_tracks(self, ids: list[str]) -> dict:
        return await self._request("PUT", "/me/tracks", json={"ids": ids})

    async def remove_saved_tracks(self, ids: list[str]) -> dict:
        return await self._request("DELETE", "/me/tracks", json={"ids": ids})

    # -------------------------------------------------------------------------
    # SEARCH & DISCOVER
    # -------------------------------------------------------------------------

    async def search(
        self,
        query: str,
        types: list[str] | None = None,
        limit: int = 20,
    ) -> dict:
        params = {"q": query, "limit": limit}
        if types:
            params["type"] = ",".join(types)
        return await self._request("GET", "/search", params=params)

    async def get_recommendations(
        self,
        seed_tracks: list[str] | None = None,
        seed_artists: list[str] | None = None,
        seed_genres: list[str] | None = None,
        limit: int = 20,
    ) -> dict:
        params = {"limit": limit}
        if seed_tracks:
            params["seed_tracks"] = ",".join(seed_tracks)
        if seed_artists:
            params["seed_artists"] = ",".join(seed_artists)
        if seed_genres:
            params["seed_genres"] = ",".join(seed_genres)
        return await self._request("GET", "/recommendations", params=params)

    async def get_artist(self, artist_id: str) -> dict:
        return await self._request("GET", f"/artists/{artist_id}")

    async def get_artist_top_tracks(self, artist_id: str, country: str = "US") -> dict:
        return await self._request("GET", f"/artists/{artist_id}/top-tracks", params={"country": country})

    async def get_album(self, album_id: str) -> dict:
        return await self._request("GET", f"/albums/{album_id}")

    async def get_track(self, track_id: str) -> dict:
        return await self._request("GET", f"/tracks/{track_id}")

    async def get_audio_features(self, track_ids: list[str]) -> dict:
        params = {"ids": ",".join(track_ids)}
        return await self._request("GET", "/audio-features", params=params)

    async def get_audio_analysis(self, track_id: str) -> dict:
        return await self._request("GET", f"/audio-analysis/{track_id}")

    # -------------------------------------------------------------------------
    # USER PROFILE
    # -------------------------------------------------------------------------

    async def get_user_profile(self) -> dict:
        return await self._request("GET", "/me")

    async def get_top_artists(self, limit: int = 20, time_range: str = "medium_term") -> dict:
        return await self._request("GET", "/me/top/artists", params={"limit": limit, "time_range": time_range})

    async def get_top_tracks(self, limit: int = 20, time_range: str = "medium_term") -> dict:
        return await self._request("GET", "/me/top/tracks", params={"limit": limit, "time_range": time_range})


# =============================================================================
# SPOTIFY PLUGIN
# =============================================================================

class SpotifyPlugin(BasePlugin, PluginToolMixin):
    """Spotify integration plugin."""

    def __init__(self, config: dict | None = None, tool_registry: ToolRegistry | None = None):
        super().__init__(config, tool_registry)
        self.client = SpotifyClient(
            client_id=self.config.get("client_id", ""),
            client_secret=self.config.get("client_secret", ""),
            redirect_uri=self.config.get("redirect_uri", "http://localhost:8888/callback"),
        )

    def get_manifest(self) -> PluginManifest:
        return PluginManifest(
            name="spotify",
            version="1.0.0",
            description="Spotify integration for music control, playback, and discovery",
            author="JARVIS OMEGA Team",
            keywords=["spotify", "music", "playback", "playlist", "audio"],
            config_schema={
                "type": "object",
                "properties": {
                    "client_id": {"type": "string", "description": "Spotify Client ID"},
                    "client_secret": {"type": "string", "description": "Spotify Client Secret"},
                    "redirect_uri": {"type": "string", "default": "http://localhost:8888/callback"},
                },
                "required": ["client_id", "client_secret"],
            },
            required_permissions=["network", "audio"],
        )

    async def initialize(self) -> bool:
        if not self.config.get("client_id") or not self.config.get("client_secret"):
            self.logger.warning("Spotify credentials not configured")
            return False

        # Try to restore tokens from config
        if self.config.get("access_token"):
            self.client._access_token = self.config["access_token"]
        if self.config.get("refresh_token"):
            self.client._refresh_token = self.config["refresh_token"]
        if self.config.get("token_expires"):
            self.client._token_expires = self.config["token_expires"]

        # Test connection
        try:
            profile = await self.client.get_user_profile()
            self.logger.info(f"Connected to Spotify as {profile.get('display_name', 'Unknown')}")
            return True
        except Exception as e:
            self.logger.error(f"Spotify initialization failed: {e}")
            return False

    async def shutdown(self) -> None:
        await self.client.close()

    def register_tools(self, registry: ToolRegistry) -> None:
        """Register Spotify tools."""

        async def spotify_play(params: dict) -> dict:
            device_id = params.get("device_id")
            context_uri = params.get("context_uri")
            uris = params.get("uris")
            position_ms = params.get("position_ms", 0)
            return await self.client.start_playback(device_id, context_uri, uris, position_ms)

        async def spotify_pause(params: dict) -> dict:
            device_id = params.get("device_id")
            return await self.client.pause_playback(device_id)

        async def spotify_next(params: dict) -> dict:
            device_id = params.get("device_id")
            return await self.client.next_track(device_id)

        async def spotify_previous(params: dict) -> dict:
            device_id = params.get("device_id")
            return await self.client.previous_track(device_id)

        async def spotify_seek(params: dict) -> dict:
            position_ms = params.get("position_ms", 0)
            device_id = params.get("device_id")
            return await self.client.seek_to_position(position_ms, device_id)

        async def spotify_volume(params: dict) -> dict:
            volume = params.get("volume", 50)
            device_id = params.get("device_id")
            return await self.client.set_volume(volume, device_id)

        async def spotify_repeat(params: dict) -> dict:
            state = params.get("state", "off")
            device_id = params.get("device_id")
            return await self.client.set_repeat(state, device_id)

        async def spotify_shuffle(params: dict) -> dict:
            state = params.get("state", True)
            device_id = params.get("device_id")
            return await self.client.set_shuffle(state, device_id)

        async def spotify_devices(params: dict) -> dict:
            return await self.client.get_available_devices()

        async def spotify_transfer(params: dict) -> dict:
            device_ids = params.get("device_ids", [])
            play = params.get("play", True)
            return await self.client.transfer_playback(device_ids, play)

        async def spotify_current_track(params: dict) -> dict:
            return await self.client.get_current_track()

        async def spotify_playback_state(params: dict) -> dict:
            return await self.client.get_playback_state()

        async def spotify_recent(params: dict) -> dict:
            limit = params.get("limit", 20)
            return await self.client.get_recently_played(limit)

        async def spotify_playlists(params: dict) -> dict:
            limit = params.get("limit", 50)
            return await self.client.get_user_playlists(limit)

        async def spotify_create_playlist(params: dict) -> dict:
            name = params.get("name", "")
            public = params.get("public", False)
            description = params.get("description", "")
            if not name:
                return {"success": False, "error": "Playlist name required"}
            return await self.client.create_playlist(name, public, description)

        async def spotify_add_to_playlist(params: dict) -> dict:
            playlist_id = params.get("playlist_id", "")
            uris = params.get("uris", [])
            if not playlist_id or not uris:
                return {"success": False, "error": "Playlist ID and URIs required"}
            return await self.client.add_tracks_to_playlist(playlist_id, uris)

        async def spotify_search(params: dict) -> dict:
            query = params.get("query", "")
            types = params.get("types", ["track", "artist", "album", "playlist"])
            limit = params.get("limit", 20)
            if not query:
                return {"success": False, "error": "Query required"}
            return await self.client.search(query, types, limit)

        async def spotify_recommendations(params: dict) -> dict:
            seed_tracks = params.get("seed_tracks")
            seed_artists = params.get("seed_artists")
            seed_genres = params.get("seed_genres")
            limit = params.get("limit", 20)
            return await self.client.get_recommendations(seed_tracks, seed_artists, seed_genres, limit)

        async def spotify_get_top_artists(params: dict) -> dict:
            limit = params.get("limit", 20)
            time_range = params.get("time_range", "medium_term")
            return await self.client.get_top_artists(limit, time_range)

        async def spotify_get_top_tracks(params: dict) -> dict:
            limit = params.get("limit", 20)
            time_range = params.get("time_range", "medium_term")
            return await self.client.get_top_tracks(limit, time_range)

        async def spotify_get_profile(params: dict) -> dict:
            return await self.client.get_user_profile()

        async def spotify_save_track(params: dict) -> dict:
            ids = params.get("ids", [])
            if not ids:
                return {"success": False, "error": "Track IDs required"}
            return await self.client.save_tracks(ids)

        async def spotify_get_saved_tracks(params: dict) -> dict:
            limit = params.get("limit", 20)
            return await self.client.get_saved_tracks(limit)

        tools = [
            ("spotify_play", spotify_play, "Start/resume playback", [
                ToolParameter("device_id", "string", "Device ID"),
                ToolParameter("context_uri", "string", "Context URI (playlist, album, artist)"),
                ToolParameter("uris", "array", "Track URIs to play"),
                ToolParameter("position_ms", "integer", "Position in milliseconds", default=0),
            ]),
            ("spotify_pause", spotify_pause, "Pause playback", [
                ToolParameter("device_id", "string", "Device ID"),
            ]),
            ("spotify_next", spotify_next, "Skip to next track", [
                ToolParameter("device_id", "string", "Device ID"),
            ]),
            ("spotify_previous", spotify_previous, "Go to previous track", [
                ToolParameter("device_id", "string", "Device ID"),
            ]),
            ("spotify_seek", spotify_seek, "Seek to position", [
                ToolParameter("position_ms", "integer", "Position in milliseconds", required=True),
                ToolParameter("device_id", "string", "Device ID"),
            ]),
            ("spotify_volume", spotify_volume, "Set volume", [
                ToolParameter("volume", "integer", "Volume 0-100", default=50),
                ToolParameter("device_id", "string", "Device ID"),
            ]),
            ("spotify_repeat", spotify_repeat, "Set repeat mode", [
                ToolParameter("state", "string", "Repeat state: off, track, context", default="off"),
                ToolParameter("device_id", "string", "Device ID"),
            ]),
            ("spotify_shuffle", spotify_shuffle, "Toggle shuffle", [
                ToolParameter("state", "boolean", "Shuffle state", default=True),
                ToolParameter("device_id", "string", "Device ID"),
            ]),
            ("spotify_devices", spotify_devices, "Get available devices", []),
            ("spotify_transfer", spotify_transfer, "Transfer playback to device", [
                ToolParameter("device_ids", "array", "Device IDs", required=True),
                ToolParameter("play", "boolean", "Start playing after transfer", default=True),
            ]),
            ("spotify_current_track", spotify_current_track, "Get currently playing track", []),
            ("spotify_playback_state", spotify_playback_state, "Get playback state", []),
            ("spotify_recent", spotify_recent, "Get recently played tracks", [
                ToolParameter("limit", "integer", "Number of tracks", default=20),
            ]),
            ("spotify_playlists", spotify_playlists, "Get user playlists", [
                ToolParameter("limit", "integer", "Number of playlists", default=50),
            ]),
            ("spotify_create_playlist", spotify_create_playlist, "Create new playlist", [
                ToolParameter("name", "string", "Playlist name", required=True),
                ToolParameter("public", "boolean", "Public playlist", default=False),
                ToolParameter("description", "string", "Playlist description", default=""),
            ]),
            ("spotify_add_to_playlist", spotify_add_to_playlist, "Add tracks to playlist", [
                ToolParameter("playlist_id", "string", "Playlist ID", required=True),
                ToolParameter("uris", "array", "Track URIs", required=True),
            ]),
            ("spotify_search", spotify_search, "Search Spotify", [
                ToolParameter("query", "string", "Search query", required=True),
                ToolParameter("types", "array", "Types: track, artist, album, playlist", default=["track", "artist", "album", "playlist"]),
                ToolParameter("limit", "integer", "Results limit", default=20),
            ]),
            ("spotify_recommendations", spotify_recommendations, "Get recommendations", [
                ToolParameter("seed_tracks", "array", "Seed track IDs"),
                ToolParameter("seed_artists", "array", "Seed artist IDs"),
                ToolParameter("seed_genres", "array", "Seed genres"),
                ToolParameter("limit", "integer", "Results limit", default=20),
            ]),
            ("spotify_get_top_artists", spotify_get_top_artists, "Get top artists", [
                ToolParameter("limit", "integer", "Number of artists", default=20),
                ToolParameter("time_range", "string", "Time range: short_term, medium_term, long_term", default="medium_term"),
            ]),
            ("spotify_get_top_tracks", spotify_get_top_tracks, "Get top tracks", [
                ToolParameter("limit", "integer", "Number of tracks", default=20),
                ToolParameter("time_range", "string", "Time range: short_term, medium_term, long_term", default="medium_term"),
            ]),
            ("spotify_get_profile", spotify_get_profile, "Get user profile", []),
            ("spotify_save_track", spotify_save_track, "Save tracks to library", [
                ToolParameter("ids", "array", "Track IDs", required=True),
            ]),
            ("spotify_get_saved_tracks", spotify_get_saved_tracks, "Get saved tracks", [
                ToolParameter("limit", "integer", "Number of tracks", default=20),
            ]),
        ]

        for name, func, desc, params in tools:
            metadata = ToolMetadata(
                name=name,
                description=desc,
                category="spotify",
                parameters=params,
                returns={"type": "object"},
                sandboxed=True,
                requires_approval=False,
                tags=["spotify", "music", "playback"],
            )
            registry.register(name, func, metadata)


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "SpotifyPlugin",
    "SpotifyClient",
    "register_spotify_plugin",
]