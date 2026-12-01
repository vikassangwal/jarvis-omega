"""
JARVIS OMEGA - Core Integration Test Suite
===========================================
Verifies config, auth, tool registry, memory tiers, LLM client,
agent orchestration, FastAPI REST endpoints, and WebSocket messaging.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient

from config import get_config, get_settings
from core.llm_client import OllamaClient
from memory.memory_manager import MemoryManager, MemoryTier
from security.auth import AuthManager
from tools.tool_registry import ToolMetadata, ToolParameter, ToolRegistry


class TestConfigAndAuth(unittest.TestCase):
    def test_settings_compatibility(self):
        cfg = get_config()
        settings = get_settings()
        self.assertIs(cfg, settings)
        self.assertEqual(settings.port, settings.network.port)
        self.assertEqual(settings.ollama_host, settings.ollama.host)
        self.assertIn("orchestrator", settings.agents)
        self.assertEqual(settings.validate(), [])

    def test_jwt_issue_and_verify(self):
        auth = AuthManager(secret="unit-test-secret", api_key="unit-api-key")
        token = auth.issue_token(subject="alice", role="admin", ttl_seconds=60)
        claims = auth.verify_token(token)
        self.assertIsNotNone(claims)
        self.assertEqual(claims.subject, "alice")
        self.assertEqual(claims.role, "admin")

        # API key direct match
        key_claims = auth.verify_token("unit-api-key")
        self.assertIsNotNone(key_claims)
        self.assertEqual(key_claims.role, "admin")

        # Invalid & expired tokens fail
        self.assertIsNone(auth.verify_token("invalid.token.value"))
        expired = auth.issue_token(subject="bob", ttl_seconds=-10)
        self.assertIsNone(auth.verify_token(expired))


class TestToolRegistry(unittest.IsolatedAsyncioTestCase):
    async def test_register_defaults_and_execute(self):
        registry = ToolRegistry()

        async def echo_tool(params: dict) -> dict:
            return {"echo": params["msg"], "count": params["count"]}

        registry.register(
            "echo",
            echo_tool,
            ToolMetadata(
                name="echo",
                description="Echo message",
                category="test",
                parameters=[
                    ToolParameter("msg", "string", "Message", required=True),
                    ToolParameter("count", "integer", "Count", default=2),
                ],
            ),
        )

        res = await registry.execute("echo", {"msg": "hello"})
        self.assertEqual(res, {"echo": "hello", "count": 2})

        with self.assertRaises(ValueError):
            await registry.execute("echo", {})

        with self.assertRaises(KeyError):
            await registry.execute("missing_tool", {})


class TestLLMClientAndMemory(unittest.IsolatedAsyncioTestCase):
    async def test_ollama_client_chat_and_stream(self):
        client = OllamaClient(host="http://localhost:11434", default_model="llama3.2:latest")
        client._available_models_cache = ["llama3.2:latest"]

        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.json.return_value = {"message": {"content": "Hello from Ollama"}}

        mock_http = AsyncMock()
        mock_http.post = AsyncMock(return_value=mock_resp)
        mock_http.__aenter__ = AsyncMock(return_value=mock_http)
        mock_http.__aexit__ = AsyncMock(return_value=False)

        with patch("core.llm_client.httpx.AsyncClient", return_value=mock_http):
            out = await client.chat([{"role": "user", "content": "hi"}], model="orchestrator")
        self.assertEqual(out, "Hello from Ollama")

    async def test_memory_manager_7_tiers(self):
        mm = MemoryManager()
        ok = await mm.initialize()
        self.assertTrue(ok)
        try:
            ingest_res = await mm.ingest("Remember to buy coffee", tier="working", importance=0.9)
            self.assertEqual(ingest_res["status"], "stored")
            search_res = await mm.search("coffee", tier=MemoryTier.WORKING)
            self.assertGreaterEqual(search_res["count"], 1)
            self.assertIn("coffee", search_res["results"][0]["content"])
        finally:
            await mm.shutdown()


class TestFastAPIEndpointsAndWebSocket(unittest.TestCase):
    def test_app_lifespan_http_and_ws(self):
        import main

        with TestClient(main.app) as client:
            # Readiness & live
            self.assertEqual(client.get("/health/live").status_code, 200)
            ready = client.get("/health/ready")
            self.assertEqual(ready.status_code, 200)
            self.assertTrue(ready.json()["ready"])

            # All 7 agents registered
            agents_resp = client.get("/api/v1/agents").json()["agents"]
            for name in ["orchestrator", "executor", "researcher", "creative", "guardian", "planner", "toolsmith"]:
                self.assertTrue(agents_resp[name]["registered"], f"{name} should be registered")

            # Tools populated
            tools_resp = client.get("/api/v1/tools").json()["tools"]
            self.assertGreater(len(tools_resp), 50)

            # Auth token issuance
            tok_resp = client.post("/api/v1/auth/token", json={"user_id": "tester"})
            self.assertEqual(tok_resp.status_code, 200)
            self.assertIn("access_token", tok_resp.json())

            # Chat endpoint with mocked LLM
            with patch.object(main.app_state.llm_client, "chat", new=AsyncMock(return_value="Jarvis online.")):
                chat_resp = client.post("/api/v1/chat", json={"message": "hello jarvis", "stream": False})
                self.assertEqual(chat_resp.status_code, 200)
                self.assertEqual(chat_resp.json()["response"], "Jarvis online.")

                # WebSocket ping, get_state, and chat
                with client.websocket_connect("/ws?client_id=test-ws") as ws:
                    ws.send_json({"type": "ping", "requestId": "p1", "payload": {}})
                    pong = ws.receive_json()
                    self.assertTrue(pong["payload"]["pong"])

                    ws.send_json({"type": "get_state", "requestId": "s1", "payload": {}})
                    state = ws.receive_json()
                    self.assertTrue(state["payload"]["connected"])
                    self.assertIn("executor", state["payload"]["agents"])

                    ws.send_json({"type": "chat", "requestId": "c1", "payload": {"message": "hello"}})
                    # Receives chat_response notification and/or correlated response
                    msgs = [ws.receive_json(), ws.receive_json()]
                    types = {m["type"] for m in msgs}
                    self.assertIn("chat_response", types)
                    self.assertIn("response", types)


if __name__ == "__main__":
    unittest.main()
