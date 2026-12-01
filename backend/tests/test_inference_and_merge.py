"""
JARVIS OMEGA - Inference Providers, LLM Routing, and Tool Validation Tests
===========================================================================
Covers:
  1. Presets list & masked to_public_dict() API keys
  2. InferenceManager add/activate/persist/reload/remove in TemporaryDirectory
  3. Routing, payload construction & streaming for openai_compatible, anthropic,
     gemini, and custom_http (dot-path extraction + {api_key} header template)
  4. Fallback + CircuitBreaker integration & OllamaClient routing
  5. ToolRegistry parameter validation (ToolValidationError, bool rejected for
     integer, empty-schema tools still pass)
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.circuit_breaker import (
    CircuitState,
    get_circuit_breaker,
    get_circuit_breaker_registry,
)
from core.inference_providers import (
    PROVIDER_PRESETS,
    InferenceError,
    InferenceManager,
    InferenceProtocol,
    InferenceProviderConfig,
    reset_inference_manager,
)
from core.llm_client import OllamaClient, reset_llm_client
from tools.tool_registry import ToolMetadata, ToolParameter, ToolRegistry, ToolValidationError


_PROVIDER_ENV_VARS = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "OPENROUTER_API_KEY",
    "GROQ_API_KEY",
    "DEEPSEEK_API_KEY",
    "CUSTOM_INFERENCE_URL",
    "CUSTOM_INFERENCE_API_KEY",
    "CUSTOM_INFERENCE_MODEL",
)


def _clean_provider_env() -> dict[str, str]:
    """Return environment overrides clearing provider API keys for deterministic tests."""
    return {k: "" for k in _PROVIDER_ENV_VARS}


def _make_mock_http_client(
    json_response: dict | None = None,
    stream_lines: list[str] | None = None,
    get_response: dict | None = None,
    post_side_effect: Exception | None = None,
) -> AsyncMock:
    """Create a mock httpx.AsyncClient supporting post/request/get/stream."""
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    if json_response is not None:
        mock_resp.json.return_value = json_response

    mock_get_resp = MagicMock()
    mock_get_resp.raise_for_status = MagicMock()
    if get_response is not None:
        mock_get_resp.json.return_value = get_response

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    if post_side_effect is not None:
        mock_client.post = AsyncMock(side_effect=post_side_effect)
        mock_client.request = AsyncMock(side_effect=post_side_effect)
    else:
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client.request = AsyncMock(return_value=mock_resp)

    mock_client.get = AsyncMock(return_value=mock_get_resp)

    if stream_lines is not None:
        async def _aiter_lines():
            for line in stream_lines:
                yield line

        stream_resp = MagicMock()
        stream_resp.raise_for_status = MagicMock()
        stream_resp.aiter_lines = _aiter_lines

        stream_cm = MagicMock()
        stream_cm.__aenter__ = AsyncMock(return_value=stream_resp)
        stream_cm.__aexit__ = AsyncMock(return_value=False)
        mock_client.stream = MagicMock(return_value=stream_cm)

    return mock_client


class TestPresetsAndMasking(unittest.TestCase):
    def test_presets_contain_expected_providers_and_fields(self):
        required_presets = {
            "ollama",
            "openai",
            "anthropic",
            "gemini",
            "openrouter",
            "groq",
            "deepseek",
            "mistral",
            "xai",
            "together",
            "lmstudio",
            "vllm",
            "custom_openai",
            "custom_http",
        }
        self.assertTrue(required_presets.issubset(set(PROVIDER_PRESETS.keys())))
        required_keys = {"id", "name", "protocol", "base_url", "default_model", "requires_api_key", "description"}
        for pid in required_presets:
            preset = PROVIDER_PRESETS[pid]
            self.assertTrue(required_keys.issubset(preset.keys()), f"Missing keys in preset '{pid}'")

        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = InferenceManager(storage_path=Path(tmpdir) / "providers.json")
            listed = mgr.list_presets()
            self.assertEqual(len(listed), len(PROVIDER_PRESETS))

    def test_to_public_dict_masks_api_key(self):
        long_cfg = InferenceProviderConfig(
            id="openai",
            name="OpenAI",
            protocol=InferenceProtocol.OPENAI_COMPATIBLE,
            base_url="https://api.openai.com/v1",
            api_key="sk-secret-value-9876",
        )
        pub = long_cfg.to_public_dict()
        self.assertTrue(pub["has_api_key"])
        self.assertNotIn("secret-value", pub["api_key"])
        self.assertEqual(pub["api_key"], "sk-...9876")

        short_cfg = InferenceProviderConfig(
            id="custom",
            name="Custom",
            protocol=InferenceProtocol.CUSTOM_HTTP,
            base_url="https://example.com/infer",
            api_key="tinykey",
        )
        short_pub = short_cfg.to_public_dict()
        self.assertTrue(short_pub["has_api_key"])
        self.assertEqual(short_pub["api_key"], "***")

        empty_cfg = InferenceProviderConfig(
            id="ollama",
            name="Ollama",
            protocol=InferenceProtocol.OLLAMA,
            base_url="http://localhost:11434",
            api_key="",
        )
        empty_pub = empty_cfg.to_public_dict()
        self.assertFalse(empty_pub["has_api_key"])
        self.assertEqual(empty_pub["api_key"], "")


class TestInferenceManagerLifecycle(unittest.TestCase):
    def setUp(self):
        reset_inference_manager()
        self._env_patch = patch.dict(os.environ, _clean_provider_env(), clear=False)
        self._env_patch.start()

    def tearDown(self):
        self._env_patch.stop()
        reset_inference_manager()

    def test_add_activate_persist_reload_remove(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = Path(tmpdir) / "inference_providers.json"
            mgr = InferenceManager(storage_path=store)
            self.assertEqual(mgr.active_provider_id, "ollama")

            added = mgr.upsert_provider(
                {
                    "id": "my-groq",
                    "preset": "groq",
                    "api_key": "gsk_super_secret_1234",
                    "default_model": "llama-3.3-70b-versatile",
                    "priority": 5,
                }
            )
            self.assertEqual(added.protocol, InferenceProtocol.OPENAI_COMPATIBLE)
            self.assertEqual(added.base_url, "https://api.groq.com/openai/v1")

            mgr.set_active("my-groq")
            self.assertEqual(mgr.active_provider_id, "my-groq")
            self.assertTrue(store.exists())

            # Reload from disk into a fresh InferenceManager
            reloaded = InferenceManager(storage_path=store)
            self.assertEqual(reloaded.active_provider_id, "my-groq")
            got = reloaded.get_provider("my-groq")
            self.assertIsNotNone(got)
            self.assertEqual(got.api_key, "gsk_super_secret_1234")
            self.assertEqual(got.default_model, "llama-3.3-70b-versatile")

            # Remove provider and verify persistence
            self.assertTrue(reloaded.remove_provider("my-groq"))
            self.assertFalse(reloaded.remove_provider("my-groq"))
            self.assertEqual(reloaded.active_provider_id, "ollama")

            reloaded_again = InferenceManager(storage_path=store)
            self.assertIsNone(reloaded_again.get_provider("my-groq"))
            self.assertEqual(reloaded_again.active_provider_id, "ollama")

    def test_env_var_seeding_does_not_persist_plain_env_secrets(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = Path(tmpdir) / "inference_providers.json"
            with patch.dict(os.environ, {"OPENAI_API_KEY": "sk-env-only-secret-9999"}, clear=False):
                mgr = InferenceManager(storage_path=store)
                openai_cfg = mgr.get_provider("openai")
                self.assertIsNotNone(openai_cfg)
                self.assertEqual(openai_cfg.api_key, "sk-env-only-secret-9999")

                # Trigger save via setting custom provider
                mgr.upsert_provider(
                    {
                        "id": "local-vllm",
                        "protocol": "openai_compatible",
                        "base_url": "http://localhost:8000/v1",
                    }
                )
                saved_text = store.read_text(encoding="utf-8")
                self.assertNotIn("sk-env-only-secret-9999", saved_text)


class TestProtocolsAndRouting(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        reset_inference_manager()
        reset_llm_client()
        self._env_patch = patch.dict(os.environ, _clean_provider_env(), clear=False)
        self._env_patch.start()
        await get_circuit_breaker_registry().reset_all()

    async def asyncTearDown(self):
        self._env_patch.stop()
        reset_inference_manager()
        reset_llm_client()

    async def test_openai_compatible_complete_and_stream(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = InferenceManager(storage_path=Path(tmpdir) / "providers.json")
            mgr.upsert_provider(
                {
                    "id": "openrouter",
                    "preset": "openrouter",
                    "api_key": "or-key-123456",
                    "default_model": "openai/gpt-4o-mini",
                }
            )
            mgr.set_active("openrouter")

            mock_http = _make_mock_http_client(
                json_response={"choices": [{"message": {"content": "OpenRouter reply"}}]},
                stream_lines=[
                    'data: {"choices": [{"delta": {"content": "Hello "}}]}',
                    'data: {"choices": [{"delta": {"content": "world"}}]}',
                    "data: [DONE]",
                ],
            )
            with patch("core.inference_providers.httpx.AsyncClient", return_value=mock_http):
                out = await mgr.complete([{"role": "user", "content": "hi"}], temperature=0.2, max_tokens=256)
                self.assertEqual(out, "OpenRouter reply")

                call_args = mock_http.post.call_args
                self.assertEqual(call_args.args[0], "https://openrouter.ai/api/v1/chat/completions")
                self.assertEqual(call_args.kwargs["headers"]["Authorization"], "Bearer or-key-123456")
                self.assertEqual(call_args.kwargs["json"]["model"], "openai/gpt-4o-mini")
                self.assertEqual(call_args.kwargs["json"]["temperature"], 0.2)
                self.assertEqual(call_args.kwargs["json"]["max_tokens"], 256)

                chunks = []
                async for c in mgr.stream([{"role": "user", "content": "hi"}]):
                    chunks.append(c)
                self.assertEqual("".join(chunks), "Hello world")

    async def test_anthropic_separates_system_prompt_and_streams(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = InferenceManager(storage_path=Path(tmpdir) / "providers.json")
            mgr.upsert_provider(
                {
                    "id": "anthropic",
                    "preset": "anthropic",
                    "api_key": "ant-key-999999",
                    "default_model": "claude-3-5-sonnet-latest",
                }
            )
            mgr.set_active("anthropic")

            mock_http = _make_mock_http_client(
                json_response={"content": [{"type": "text", "text": "Claude response"}]},
                stream_lines=[
                    "event: content_block_delta",
                    'data: {"type": "content_block_delta", "delta": {"text": "Part 1 "}}',
                    'data: {"type": "content_block_delta", "delta": {"text": "Part 2"}}',
                    'data: {"type": "message_stop"}',
                ],
            )
            messages = [
                {"role": "system", "content": "Be concise."},
                {"role": "user", "content": "Explain gravity."},
            ]
            with patch("core.inference_providers.httpx.AsyncClient", return_value=mock_http):
                out = await mgr.complete(messages, max_tokens=512)
                self.assertEqual(out, "Claude response")

                call_args = mock_http.post.call_args
                self.assertEqual(call_args.args[0], "https://api.anthropic.com/v1/messages")
                self.assertEqual(call_args.kwargs["headers"]["x-api-key"], "ant-key-999999")
                self.assertEqual(call_args.kwargs["headers"]["anthropic-version"], "2023-06-01")
                sent_json = call_args.kwargs["json"]
                self.assertEqual(sent_json["system"], "Be concise.")
                self.assertEqual(sent_json["messages"], [{"role": "user", "content": "Explain gravity."}])

                chunks = [c async for c in mgr.stream(messages)]
                self.assertEqual("".join(chunks), "Part 1 Part 2")

    async def test_gemini_payload_and_stream(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = InferenceManager(storage_path=Path(tmpdir) / "providers.json")
            mgr.upsert_provider(
                {
                    "id": "gemini",
                    "preset": "gemini",
                    "api_key": "gem-key-abc1234",
                    "default_model": "gemini-2.0-flash",
                }
            )
            mgr.set_active("gemini")

            mock_http = _make_mock_http_client(
                json_response={
                    "candidates": [{"content": {"parts": [{"text": "Gemini says hi"}]}}]
                },
                stream_lines=[
                    'data: {"candidates": [{"content": {"parts": [{"text": "Gem "}]}}]}',
                    'data: {"candidates": [{"content": {"parts": [{"text": "stream"}]}}]}',
                ],
            )
            messages = [
                {"role": "system", "content": "You are helpful."},
                {"role": "user", "content": "Hello"},
                {"role": "assistant", "content": "Hi there"},
                {"role": "user", "content": "How are you?"},
            ]
            with patch("core.inference_providers.httpx.AsyncClient", return_value=mock_http):
                out = await mgr.complete(messages, temperature=0.4, max_tokens=1024)
                self.assertEqual(out, "Gemini says hi")

                call_args = mock_http.post.call_args
                self.assertEqual(
                    call_args.args[0],
                    "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent",
                )
                self.assertEqual(call_args.kwargs["headers"]["x-goog-api-key"], "gem-key-abc1234")
                sent_json = call_args.kwargs["json"]
                self.assertEqual(sent_json["systemInstruction"], {"parts": [{"text": "You are helpful."}]})
                self.assertEqual(sent_json["contents"][1]["role"], "model")
                self.assertEqual(sent_json["generationConfig"]["maxOutputTokens"], 1024)

                chunks = [c async for c in mgr.stream(messages)]
                self.assertEqual("".join(chunks), "Gem stream")

    async def test_custom_http_templates_and_dot_path_extraction(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = InferenceManager(storage_path=Path(tmpdir) / "providers.json")
            mgr.upsert_provider(
                {
                    "id": "my-custom",
                    "name": "Internal Inference",
                    "protocol": "custom_http",
                    "base_url": "https://inference.internal.local/v2/run",
                    "http_method": "POST",
                    "api_key": "tok-custom-8888",
                    "default_model": "internal-llm-v2",
                    "headers": {
                        "X-Custom-Auth": "Token {api_key}",
                        "X-Target-Model": "{model}",
                    },
                    "request_template": {
                        "model_id": "{model}",
                        "system_text": "{system}",
                        "user_prompt": "{prompt}",
                        "history": "{messages}",
                        "params": {
                            "temp": "{temperature}",
                            "limit": "{max_tokens}",
                        },
                    },
                    "response_path": "output.nested.0.text",
                }
            )
            mgr.set_active("my-custom")

            mock_http = _make_mock_http_client(
                json_response={
                    "output": {"nested": [{"text": "Custom endpoint answer"}]}
                }
            )
            messages = [
                {"role": "system", "content": "Sys rule"},
                {"role": "user", "content": "Run query"},
            ]
            with patch("core.inference_providers.httpx.AsyncClient", return_value=mock_http):
                out = await mgr.complete(messages, temperature=0.3, max_tokens=200)
                self.assertEqual(out, "Custom endpoint answer")

                call_args = mock_http.request.call_args
                self.assertEqual(call_args.args[0], "POST")
                self.assertEqual(call_args.args[1], "https://inference.internal.local/v2/run")
                self.assertEqual(call_args.kwargs["headers"]["X-Custom-Auth"], "Token tok-custom-8888")
                self.assertEqual(call_args.kwargs["headers"]["X-Target-Model"], "internal-llm-v2")
                sent = call_args.kwargs["json"]
                self.assertEqual(sent["model_id"], "internal-llm-v2")
                self.assertEqual(sent["system_text"], "Sys rule")
                self.assertEqual(sent["user_prompt"], "Run query")
                self.assertEqual(sent["history"], messages)
                self.assertEqual(sent["params"], {"temp": 0.3, "limit": 200})

    async def test_ollama_client_routes_through_active_inference_manager(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = InferenceManager(storage_path=Path(tmpdir) / "providers.json")
            mgr.upsert_provider(
                {
                    "id": "groq",
                    "preset": "groq",
                    "api_key": "gsk-route-test-1234",
                    "default_model": "llama-3.3-70b-versatile",
                }
            )
            mgr.set_active("groq")

            mock_http = _make_mock_http_client(
                json_response={"choices": [{"message": {"content": "Routed via Groq"}}]},
                stream_lines=[
                    'data: {"choices": [{"delta": {"content": "Streamed Groq"}}]}',
                    "data: [DONE]",
                ],
            )
            client = OllamaClient()
            with patch("core.llm_client.get_inference_manager", return_value=mgr):
                with patch("core.inference_providers.httpx.AsyncClient", return_value=mock_http):
                    res = await client.chat([{"role": "user", "content": "hello"}], model="orchestrator")
                    self.assertEqual(res, "Routed via Groq")
                    chunks = [c async for c in client.chat_stream([{"role": "user", "content": "hello"}])]
                    self.assertEqual("".join(chunks), "Streamed Groq")

    async def test_provider_probe_returns_latency_models_and_sample(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = InferenceManager(storage_path=Path(tmpdir) / "providers.json")
            mgr.upsert_provider(
                {
                    "id": "openai",
                    "preset": "openai",
                    "api_key": "sk-test-probe-1234",
                }
            )
            mock_http = _make_mock_http_client(
                get_response={"data": [{"id": "gpt-4o-mini"}, {"id": "gpt-4o"}]},
                json_response={"choices": [{"message": {"content": "OK"}}]},
            )
            with patch("core.inference_providers.httpx.AsyncClient", return_value=mock_http):
                res = await mgr.test_provider("openai")
            self.assertTrue(res["ok"])
            self.assertIsNone(res["error"])
            self.assertGreaterEqual(res["latency_ms"], 0.0)
            self.assertEqual(res["models"], ["gpt-4o-mini", "gpt-4o"])
            self.assertEqual(res["sample_response"], "OK")


class TestFallbackAndCircuitBreaker(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        reset_inference_manager()
        self._env_patch = patch.dict(os.environ, _clean_provider_env(), clear=False)
        self._env_patch.start()
        await get_circuit_breaker_registry().reset_all()

    async def asyncTearDown(self):
        self._env_patch.stop()
        reset_inference_manager()

    async def test_fallback_and_circuit_breaker_trips_open(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = InferenceManager(storage_path=Path(tmpdir) / "providers.json")
            # Disable default ollama so only primary and secondary participate
            mgr.upsert_provider({"id": "ollama", "enabled": False})
            mgr.upsert_provider(
                {
                    "id": "primary-bad",
                    "name": "Primary",
                    "protocol": "openai_compatible",
                    "base_url": "https://primary.invalid/v1",
                    "api_key": "key-1",
                    "default_model": "m1",
                    "priority": 1,
                }
            )
            mgr.upsert_provider(
                {
                    "id": "secondary-good",
                    "name": "Secondary",
                    "protocol": "openai_compatible",
                    "base_url": "https://secondary.valid/v1",
                    "api_key": "key-2",
                    "default_model": "m2",
                    "priority": 2,
                }
            )
            mgr.set_active("primary-bad")

            cb = get_circuit_breaker("inference:primary-bad")
            await cb.reset()
            primary_calls = 0

            async def _post_side_effect(url, **kwargs):
                nonlocal primary_calls
                if "primary.invalid" in url:
                    primary_calls += 1
                    raise RuntimeError("Primary connection refused")
                resp = MagicMock()
                resp.raise_for_status = MagicMock()
                resp.json.return_value = {"choices": [{"message": {"content": "Fallback succeeded"}}]}
                return resp

            mock_http = AsyncMock()
            mock_http.__aenter__ = AsyncMock(return_value=mock_http)
            mock_http.__aexit__ = AsyncMock(return_value=False)
            mock_http.post = AsyncMock(side_effect=_post_side_effect)

            with patch("core.inference_providers.httpx.AsyncClient", return_value=mock_http):
                # Default failure_threshold=5: 5 failures open the circuit breaker
                for _ in range(5):
                    out = await mgr.complete([{"role": "user", "content": "ping"}])
                    self.assertEqual(out, "Fallback succeeded")

                self.assertEqual(primary_calls, 5)
                self.assertEqual(cb.state, CircuitState.OPEN)

                # Subsequent call skips primary-bad while circuit is OPEN
                out_after_open = await mgr.complete([{"role": "user", "content": "ping"}])
                self.assertEqual(out_after_open, "Fallback succeeded")
                self.assertEqual(primary_calls, 5)

                # When all enabled providers fail, InferenceError is raised
                mgr.upsert_provider({"id": "secondary-good", "enabled": False})
                with self.assertRaises(InferenceError):
                    await mgr.complete([{"role": "user", "content": "ping"}])


class TestToolRegistryValidation(unittest.IsolatedAsyncioTestCase):
    async def test_tool_validation_errors_bool_for_int_and_empty_schema(self):
        registry = ToolRegistry()

        async def typed_tool(params: dict) -> dict:
            return {"count": params["count"], "label": params.get("label", "none")}

        registry.register(
            "typed_tool",
            typed_tool,
            ToolMetadata(
                name="typed_tool",
                description="Tool with typed params",
                parameters=[
                    ToolParameter("count", "integer", "Item count", required=True),
                    ToolParameter("label", "string", "Optional label", default="ok"),
                ],
            ),
        )

        # Valid call works and applies defaults
        ok = await registry.execute("typed_tool", {"count": 3})
        self.assertEqual(ok, {"count": 3, "label": "ok"})

        # Missing required param raises ToolValidationError
        with self.assertRaises(ToolValidationError):
            await registry.execute("typed_tool", {})

        # bool is NOT accepted for integer
        with self.assertRaises(ToolValidationError):
            await registry.execute("typed_tool", {"count": True})

        with self.assertRaises(ToolValidationError):
            await registry.execute("typed_tool", {"count": False})

        # Unexpected parameter raises ToolValidationError
        with self.assertRaises(ToolValidationError):
            await registry.execute("typed_tool", {"count": 1, "extra": "nope"})

        # Tool with empty parameter schema still passes validation
        async def open_tool(params: dict) -> dict:
            return {"received": params}

        registry.register(
            "open_tool",
            open_tool,
            ToolMetadata(name="open_tool", description="No schema", parameters=[]),
        )
        res = await registry.execute("open_tool", {"anything": 42, "flag": True})
        self.assertEqual(res, {"received": {"anything": 42, "flag": True}})


if __name__ == "__main__":
    unittest.main()
