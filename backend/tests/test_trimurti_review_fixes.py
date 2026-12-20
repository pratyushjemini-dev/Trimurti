"""Regression tests for second-pass review findings H1-H3, M1-M9, L2-L5, L8.
No network: httpx.MockTransport / monkeypatch only."""
import asyncio
import json
import time

import httpx
import pytest

from app.providers.anthropic import AnthropicProvider, convert_messages
from app.providers.http_common import parse_retry_after
from app.providers.openai import OpenAIProvider

pytestmark = pytest.mark.unit
MSGS = [{"role": "user", "content": "hello"}]


def run(coro):
    return asyncio.run(coro)


def collect(agen):
    async def _c():
        return [x async for x in agen]
    return asyncio.run(_c())


# H1 auth fail-open -------------------------------------------------------
def test_h1_startup_refused_cloud_without_credentials(monkeypatch):
    from app.core.config import settings
    from app.main import _enforce_auth_configuration
    monkeypatch.setattr(settings, "ENVIRONMENT", "CLOUD")
    monkeypatch.setattr(settings, "NARAD_API_KEY", "")
    monkeypatch.setattr(settings, "NARAD_NODE_TOKEN", "")
    monkeypatch.setattr(settings, "ALLOW_INSECURE_NO_AUTH", False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    with pytest.raises(RuntimeError):
        _enforce_auth_configuration()
    monkeypatch.setattr(settings, "ALLOW_INSECURE_NO_AUTH", True)
    _enforce_auth_configuration()  # explicit override passes


def test_h1_startup_refused_nonloopback_and_docs_not_public(monkeypatch):
    from app.core.config import settings
    from app.main import _enforce_auth_configuration
    monkeypatch.setattr(settings, "ENVIRONMENT", "LOCAL")
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "HOST", "0.0.0.0")
    monkeypatch.setattr(settings, "NARAD_API_KEY", "")
    monkeypatch.setattr(settings, "NARAD_NODE_TOKEN", "")
    monkeypatch.setattr(settings, "ALLOW_INSECURE_NO_AUTH", False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    with pytest.raises(RuntimeError):
        _enforce_auth_configuration()
    # /docs requires auth once credentials configured
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setattr(settings, "NARAD_API_KEY", "test-secret-key")
    client = TestClient(app, raise_server_exceptions=False)  # no lifespan
    assert client.get("/docs").status_code == 401
    assert client.get("/openapi.json").status_code == 401
    assert client.get("/health").status_code == 200


# H2 Anthropic vision ------------------------------------------------------
def test_h2_anthropic_image_url_data_and_http_conversion():
    msgs = [{"role": "user", "content": [
        {"type": "text", "text": "What is on screen?"},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}},
    ]}]
    _, converted = convert_messages(msgs)
    blocks = converted[0]["content"]
    assert {"type": "image", "source": {"type": "base64",
            "media_type": "image/jpeg", "data": "QUJD"}} in blocks
    msgs[0]["content"][1] = {"type": "image_url",
                             "image_url": {"url": "https://example.com/a.png"}}
    _, converted = convert_messages(msgs)
    assert {"type": "image", "source": {"type": "url",
            "url": "https://example.com/a.png"}} in converted[0]["content"]


# H3 explicit provider inside constraints ----------------------------------
def test_h3_explicit_provider_honoured_in_cloud_and_local(monkeypatch):
    from app.core.router import model_router
    from app.providers.manager import provider_manager
    from app.services.connectivity import connectivity_service
    monkeypatch.setattr(connectivity_service, "_cached_online", True)
    monkeypatch.setattr(connectivity_service, "_last_probe_time", time.time())
    for pid in ("groq", "anthropic", "ollama"):
        p = provider_manager.get_provider(pid)
        monkeypatch.setattr(p, "is_configured", lambda: True)
        monkeypatch.setattr(p, "has_auth_error", lambda: False)
        monkeypatch.setattr(p, "is_in_cooldown", lambda: False)
    d = model_router.resolve_route(requested_provider="anthropic",
                                   execution_constraint="CLOUD_ONLY", message="hi")
    assert d.provider_id == "anthropic" and d.is_configured
    d = model_router.resolve_route(requested_provider="ollama",
                                   execution_constraint="LOCAL_ONLY", message="hi")
    assert d.provider_id == "ollama"
    d = model_router.resolve_route(requested_provider="groq",
                                   execution_constraint="LOCAL_ONLY", message="hi")
    assert d.provider_id == "groq" and not d.is_configured  # conflict, no substitution


# M1 base URL validation ----------------------------------------------------
def test_m1_base_url_validation():
    with pytest.raises(ValueError):
        OpenAIProvider(api_key="k", base_url="http://evil.example.com/v1")
    with pytest.raises(ValueError):
        AnthropicProvider(api_key="k", base_url="ftp://x")
    assert OpenAIProvider(api_key="k", base_url="http://127.0.0.1:9999/v1")._base_url \
        == "http://127.0.0.1:9999/v1"
    from app.core.config import Settings
    with pytest.raises(Exception):
        Settings(OPENAI_BASE_URL="http://evil.example.com/v1")


# M2 streaming guards -------------------------------------------------------
def test_m2_stream_zero_pieces_and_error_chunk_are_failures():
    def empty(req):
        return httpx.Response(200, text="data: [DONE]\n\n",
                              headers={"content-type": "text/event-stream"})
    p = OpenAIProvider(api_key="k", transport=httpx.MockTransport(empty))
    out = collect(p.stream_response(MSGS))
    assert any("empty stream" in x for x in out)
    assert p.get_health_state() != "AVAILABLE" or p._consecutive_failures > 0

    def err(req):
        return httpx.Response(200, text='data: {"error": {"message": "boom sk-secretsecretsecret"}}\n\n',
                              headers={"content-type": "text/event-stream"})
    p2 = OpenAIProvider(api_key="k", transport=httpx.MockTransport(err))
    out = collect(p2.stream_response(MSGS))
    assert any("streaming error" in x for x in out)
    assert "boom" not in "".join(out)  # M9: upstream detail not leaked


def test_m2_stream_auth_latch_short_circuits():
    calls = []
    def handler(req):
        calls.append(1)
        return httpx.Response(401, json={"error": {"message": "bad"}})
    p = AnthropicProvider(api_key="k", transport=httpx.MockTransport(handler))
    run(p.generate_response(MSGS))
    assert p.has_auth_error()
    out = collect(p.stream_response(MSGS))
    assert any("authentication previously failed" in x for x in out)
    assert len(calls) == 1  # no second request


# M3/M4/M5/L2 classification ------------------------------------------------
def test_m3_null_usage_and_l4_openai_content():
    def handler(req):
        return httpx.Response(200, json={
            "choices": [{"message": {"content": [{"type": "text", "text": "hi"}]},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": None, "completion_tokens": None, "total_tokens": None}})
    p = OpenAIProvider(api_key="k", transport=httpx.MockTransport(handler))
    res = run(p.generate_response(MSGS, temperature=99))
    assert res["status"] == "success" and res["content"] == "hi"
    assert res["usage"] == {"prompt_tokens": 0, "completion_tokens": 0}


def test_m4_retry_after_clamped():
    assert parse_retry_after({"retry-after": "999999"}) == 3600.0
    assert parse_retry_after({"retry-after": "30"}) == 30.0


def test_m5_quota_only_402_429_and_l2_403_no_latch():
    def quota400(req):
        return httpx.Response(400, json={"error": {"message": "quota exceeded"}})
    p = OpenAIProvider(api_key="k", transport=httpx.MockTransport(quota400))
    res = run(p.generate_response(MSGS))
    assert res["error_code"] == "client_error" and res["is_transient"] is False

    def forbidden(req):
        return httpx.Response(403, json={"error": {"message": "model access denied"}})
    p2 = OpenAIProvider(api_key="k", transport=httpx.MockTransport(forbidden))
    res = run(p2.generate_response(MSGS))
    assert res["error_code"] == "forbidden" and not p2.has_auth_error()
    assert p2.is_in_cooldown()


def test_m9_upstream_body_not_in_client_message():
    def handler(req):
        return httpx.Response(500, text="internal db password hunter2 detail")
    p = AnthropicProvider(api_key="k", transport=httpx.MockTransport(handler))
    res = run(p.generate_response(MSGS))
    assert "hunter2" not in res["content"] and res["error_code"] == "provider_unavailable"


# M7 get_provider ------------------------------------------------------------
def test_m7_unknown_provider_returns_none():
    from app.providers.manager import provider_manager
    assert provider_manager.get_provider("no-such-provider") is None
    assert provider_manager.get_provider() is not None
    assert provider_manager.get_provider("claude").provider_id == "anthropic"


# M8 connectivity non-blocking ------------------------------------------------
def test_m8_connectivity_probe_does_not_block(monkeypatch):
    import app.services.connectivity as conn
    svc = conn.ConnectivityService(timeout=2.0)
    svc._cached_online = True
    svc._last_probe_time = 0.0  # stale
    monkeypatch.setattr(svc, "_socket_probe", lambda h, p: (time.sleep(1.5), True)[1])
    t0 = time.time()
    assert svc.is_online() is True
    assert time.time() - t0 < 0.5


# L3 Anthropic batching/tool_choice -------------------------------------------
def test_l3_tool_results_batched_and_tool_choice():
    msgs = [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "t1", "function": {"name": "a", "arguments": "{}"}},
            {"id": "t2", "function": {"name": "b", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "t1", "content": "one"},
        {"role": "tool", "tool_call_id": "t2", "content": ""},
    ]
    _, converted = convert_messages(msgs)
    tool_msgs = [m for m in converted if isinstance(m["content"], list)
                 and m["content"] and m["content"][0].get("type") == "tool_result"]
    assert len(tool_msgs) == 1 and len(tool_msgs[0]["content"]) == 2
    seen = {}
    def handler(req):
        seen.update(json.loads(req.content))
        return httpx.Response(200, json={"content": [{"type": "text", "text": "ok"}],
                                         "usage": {"input_tokens": None, "output_tokens": 1}})
    p = AnthropicProvider(api_key="k", transport=httpx.MockTransport(handler))
    tools = [{"type": "function", "function": {"name": "a", "parameters": {}}}]
    res = run(p.generate_response(MSGS, tools=tools, tool_choice="required"))
    assert seen["tool_choice"] == {"type": "any"}
    assert res["usage"]["prompt_tokens"] == 0


# L5/L8 -----------------------------------------------------------------------
def test_l5_unknown_endpoint_not_fabricated():
    from app.core.provider_truth import get_provider_endpoint
    assert get_provider_endpoint("mystery-provider") == "unknown"
    assert get_provider_endpoint("custom_gateway") in ("unknown",) or \
        get_provider_endpoint("custom_gateway").startswith("http")


def test_l8_cors_origin_validation():
    from app.core.config import Settings
    s = Settings(CORS_ORIGINS="https://ok.example,null,*,https://*.evil.example,ftp://x")
    assert s.CORS_ORIGINS == ["https://ok.example"]
