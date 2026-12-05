"""
JARVIS OMEGA - Core Integration Test Suite
===========================================
Verifies config, auth, tool registry, memory tiers, LLM client,
agent orchestration, FastAPI REST endpoints, and WebSocket messaging.
"""

from __future__ import annotations

import json
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient

from agents import SPECIALIST_ROSTER_SPECS, clear_audit_log
from config import get_config, get_settings
from core.llm_client import OllamaClient
from core.resource_scheduler import get_resource_scheduler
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
            # Readiness & live (/health/live is public; protected routes fail closed without token)
            self.assertEqual(client.get("/health/live").status_code, 200)
            self.assertEqual(client.get("/health/ready").status_code, 401)

            # Auth token issuance (requires configured API key)
            api_key = main.get_settings().api_key
            tok_resp = client.post(
                "/api/v1/auth/token",
                json={"user_id": "tester", "role": "admin", "api_key": api_key},
            )
            self.assertEqual(tok_resp.status_code, 200)
            access_token = tok_resp.json()["access_token"]
            headers = {"Authorization": f"Bearer {access_token}"}

            ready = client.get("/health/ready", headers=headers)
            self.assertEqual(ready.status_code, 200)
            self.assertTrue(ready.json()["ready"])

            # All 7 legacy agents + all 16 canonical specialist roles registered
            agents_resp = client.get("/api/v1/agents", headers=headers).json()["agents"]
            for name in ["orchestrator", "executor", "researcher", "creative", "guardian", "planner", "toolsmith"]:
                self.assertTrue(agents_resp[name]["registered"], f"{name} should be registered")
            self.assertEqual(len(SPECIALIST_ROSTER_SPECS), 16)
            for role in SPECIALIST_ROSTER_SPECS:
                self.assertIn(role, agents_resp)
                self.assertTrue(agents_resp[role]["registered"], f"Specialist role '{role}' should be registered")

            # Tools populated
            tools_resp = client.get("/api/v1/tools", headers=headers).json()["tools"]
            self.assertGreater(len(tools_resp), 50)

            # Chat endpoint with mocked LLM
            with patch.object(main.app_state.llm_client, "chat", new=AsyncMock(return_value="Jarvis online.")):
                chat_resp = client.post(
                    "/api/v1/chat",
                    json={"message": "hello jarvis", "stream": False},
                    headers=headers,
                )
                self.assertEqual(chat_resp.status_code, 200)
                self.assertEqual(chat_resp.json()["response"], "Jarvis online.")

                # WebSocket ping, get_state, and chat (authenticated via Authorization header)
                with client.websocket_connect("/ws?client_id=test-ws", headers=headers) as ws:
                    def _recv_correlated(req_id: str) -> dict:
                        for _ in range(10):
                            pkt = ws.receive_json()
                            if pkt.get("requestId") == req_id or pkt.get("request_id") == req_id:
                                return pkt
                        raise AssertionError(f"Did not receive correlated WS response for {req_id}")

                    ws.send_json({"type": "ping", "requestId": "p1", "payload": {}})
                    pong = _recv_correlated("p1")
                    self.assertTrue(pong["payload"]["pong"])

                    ws.send_json({"type": "get_state", "requestId": "s1", "payload": {}})
                    state = _recv_correlated("s1")
                    self.assertTrue(state["payload"]["connected"])
                    self.assertIn("executor", state["payload"]["agents"])
                    self.assertIn("coding", state["payload"]["agents"])

                    ws.send_json({"type": "chat", "requestId": "c1", "payload": {"message": "hello"}})
                    # Receives chat_response notification and/or correlated response
                    msgs = [ws.receive_json(), ws.receive_json()]
                    while "response" not in {m["type"] for m in msgs} and len(msgs) < 6:
                        msgs.append(ws.receive_json())
                    types = {m["type"] for m in msgs}
                    self.assertIn("chat_response", types)
                    self.assertIn("response", types)

    def test_audit_resources_devices_and_memory_isolation(self):
        import main

        clear_audit_log()
        with TestClient(main.app) as client:
            # Unauthenticated requests fail closed (401)
            for method, path in [
                ("GET", "/api/v1/agents/audit"),
                ("GET", "/api/v1/resources"),
                ("POST", "/api/v1/resources/evict"),
                ("GET", "/api/v1/devices"),
                ("GET", "/api/v1/memory/export"),
                ("DELETE", "/api/v1/memory/user"),
            ]:
                resp = client.request(method, path)
                self.assertEqual(resp.status_code, 401, f"{method} {path} should require auth")

            api_key = main.get_settings().api_key

            def _issue_headers(user_id: str, role: str) -> dict[str, str]:
                tok = client.post(
                    "/api/v1/auth/token",
                    json={"user_id": user_id, "role": role, "api_key": api_key},
                )
                self.assertEqual(tok.status_code, 200)
                return {"Authorization": f"Bearer {tok.json()['access_token']}"}

            admin_headers = _issue_headers("admin_tester", "admin")
            alice_id = f"alice_{uuid.uuid4().hex[:8]}"
            bob_id = f"bob_{uuid.uuid4().hex[:8]}"
            alice_headers = _issue_headers(alice_id, "user")
            bob_headers = _issue_headers(bob_id, "user")

            # Execute a specialist task (without live LLM) and verify /api/v1/agents/audit
            with patch.object(main.app_state.orchestrator.registry.get_agent("coding"), "llm_client", None):
                exec_resp = client.post(
                    "/api/v1/agents/coding/execute",
                    json={"task": "inspect module structure"},
                    headers=admin_headers,
                )
                self.assertEqual(exec_resp.status_code, 200)

            audit_resp = client.get("/api/v1/agents/audit", headers=alice_headers)
            self.assertEqual(audit_resp.status_code, 200)
            audit_data = audit_resp.json()
            self.assertIn("entries", audit_data)
            self.assertIsInstance(audit_data["entries"], list)
            self.assertGreaterEqual(len(audit_data["entries"]), 1)
            self.assertEqual(audit_data["entries"][-1]["role"], "coding")

            # /api/v1/resources & /api/v1/resources/evict
            res_resp = client.get("/api/v1/resources", headers=alice_headers)
            self.assertEqual(res_resp.status_code, 200)
            res_data = res_resp.json()
            self.assertIn(res_data["profile"], ("lightweight_8gb", "balanced_16gb", "performance_gpu"))
            self.assertIn("budget", res_data)
            self.assertIn("total_ram_gb", res_data["budget"])
            self.assertIn("available_ram_gb", res_data["budget"])
            self.assertIn("cpu_count", res_data["budget"])
            self.assertIn("gpu_available", res_data["budget"])
            self.assertIsInstance(res_data["loaded_models"], list)
            self.assertIn("offline_queue", res_data)
            self.assertIn("size", res_data["offline_queue"])

            scheduler = get_resource_scheduler()
            scheduler.mark_model_loaded("test-evict-model", provider="local_test", estimated_ram_mb=256.0)
            evict_resp = client.post(
                "/api/v1/resources/evict",
                json={"model_name": "test-evict-model"},
                headers=admin_headers,
            )
            self.assertEqual(evict_resp.status_code, 200)
            self.assertIn("test-evict-model", evict_resp.json()["evicted"])

            # /api/v1/devices
            dev_resp = client.get("/api/v1/devices", headers=alice_headers)
            self.assertEqual(dev_resp.status_code, 200)
            dev_data = dev_resp.json()
            self.assertIn("host", dev_data)
            self.assertTrue(dev_data["host"]["hostname"])
            self.assertIsInstance(dev_data["devices"], list)
            self.assertGreaterEqual(len(dev_data["devices"]), 1)
            self.assertFalse(dev_data["bridge_configured"])
            self.assertEqual(
                dev_data["smart_home_bridge"],
                {"configured": False, "status": "unconfigured", "devices": []},
            )

            # Memory isolation, ingest, search, export (json & markdown), delete & user wipe
            try:
                # Alice ingests a memory in her own scope
                ingest_resp = client.post(
                    "/api/v1/memory/ingest",
                    json={"content": "Alice quantum lattice secret", "tier": "working", "importance": 0.9},
                    headers=alice_headers,
                )
                self.assertEqual(ingest_resp.status_code, 200)
                ingest_data = ingest_resp.json()
                self.assertEqual(ingest_data["status"], "stored")
                self.assertEqual(ingest_data["user_id"], alice_id)
                alice_entry_id = ingest_data["entry_id"]

                # Non-admin cross-user requests must fail with 403
                self.assertEqual(
                    client.post(
                        "/api/v1/memory/ingest",
                        json={"content": "forbidden", "user_id": bob_id},
                        headers=alice_headers,
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.get(
                        f"/api/v1/memory/search?q=lattice&user_id={bob_id}",
                        headers=alice_headers,
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.get(
                        f"/api/v1/memory/export?format=json&user_id={bob_id}",
                        headers=alice_headers,
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.delete(
                        f"/api/v1/memory/user?user_id={bob_id}",
                        headers=alice_headers,
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.delete(
                        f"/api/v1/memory/{alice_entry_id}?user_id={bob_id}",
                        headers=alice_headers,
                    ).status_code,
                    403,
                )

                # Alice sees her memory; Bob cannot see or delete Alice's memory
                alice_search = client.get("/api/v1/memory/search?q=lattice", headers=alice_headers)
                self.assertEqual(alice_search.status_code, 200)
                self.assertGreaterEqual(alice_search.json()["count"], 1)
                self.assertEqual(alice_search.json()["results"][0]["user_id"], alice_id)

                bob_search = client.get("/api/v1/memory/search?q=lattice", headers=bob_headers)
                self.assertEqual(bob_search.status_code, 200)
                self.assertEqual(bob_search.json()["count"], 0)
                self.assertEqual(
                    client.delete(f"/api/v1/memory/{alice_entry_id}", headers=bob_headers).status_code,
                    404,
                )

                # Export JSON & Markdown
                export_json = client.get("/api/v1/memory/export?format=json", headers=alice_headers)
                self.assertEqual(export_json.status_code, 200)
                exported_payload = json.loads(export_json.text)
                self.assertEqual(exported_payload["user_id"], alice_id)
                self.assertGreaterEqual(exported_payload["count"], 1)
                self.assertTrue(
                    any("quantum lattice" in m["content"] for m in exported_payload["memories"])
                )

                export_md = client.get("/api/v1/memory/export?format=markdown", headers=alice_headers)
                self.assertEqual(export_md.status_code, 200)
                self.assertIn("text/markdown", export_md.headers["content-type"])
                self.assertIn(f"# Memory Export for `{alice_id}`", export_md.text)
                self.assertIn("Alice quantum lattice secret", export_md.text)

                # Admin can export for Alice explicitly
                admin_export = client.get(
                    f"/api/v1/memory/export?format=json&user_id={alice_id}",
                    headers=admin_headers,
                )
                self.assertEqual(admin_export.status_code, 200)
                self.assertEqual(admin_export.json()["user_id"], alice_id)

                # Single entry delete & user wipe
                del_single = client.delete(
                    f"/api/v1/memory/{alice_entry_id}?tier=working",
                    headers=alice_headers,
                )
                self.assertEqual(del_single.status_code, 200)
                self.assertEqual(del_single.json()["status"], "deleted")

                # Re-ingest then wipe all user memories
                re_ingest = client.post(
                    "/api/v1/memory/ingest",
                    json={"content": "Alice wipe verification item", "tier": "episodic"},
                    headers=alice_headers,
                )
                self.assertEqual(re_ingest.status_code, 200)

                wipe_resp = client.delete("/api/v1/memory/user", headers=alice_headers)
                self.assertEqual(wipe_resp.status_code, 200)
                self.assertEqual(wipe_resp.json()["user_id"], alice_id)
                self.assertGreaterEqual(wipe_resp.json()["deleted_total"], 1)

                post_wipe_search = client.get("/api/v1/memory/search?q=verification", headers=alice_headers)
                self.assertEqual(post_wipe_search.status_code, 200)
                self.assertEqual(post_wipe_search.json()["count"], 0)
            finally:
                client.delete(f"/api/v1/memory/user?user_id={alice_id}", headers=admin_headers)
                client.delete(f"/api/v1/memory/user?user_id={bob_id}", headers=admin_headers)


if __name__ == "__main__":
    unittest.main()
