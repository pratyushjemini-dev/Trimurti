"""Unit tests for the real OpenAI + Anthropic providers and the removal of
simulated success. No network, no real keys: httpx.MockTransport only."""
import asyncio
import json

import httpx
import pytest

from app.providers.anthropic import AnthropicProvider, convert_messages, convert_tools
from app.providers.openai import OpenAIProvider

pytestmark = pytest.mark.unit

MSGS = [{"role": "system", "content": "You are NARAD."},
        {"role": "user", "content": "hello"}]


def run(coro):
    return asyncio.run(coro)


def transport(handler):
    return httpx.MockTransport(handler)


# ---------------- OpenAI ----------------

def test_openai_not_configured_is_honest():
    p = OpenAIProvider(api_key="")
    assert not p.is_configured()
    assert p.get_health_state() == "NOT_CONFIGURED"
    res = run(p.generate_response(MSGS))
    assert res["status"] == "unconfigured"
    assert res["is_transient"] is False
    assert "OPENAI_API_KEY" in res["content"]
    assert res["usage"] == {"prompt_tokens": 0, "completion_tokens": 0}


def test_openai_success_parsing_and_tools_passthrough():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["payload"] = json.loads(request.content)
        return httpx.Response(200, json={
            "model": "gpt-4o-mini",
            "choices": [{"message": {"content": "Hello from OpenAI",
                                     "tool_calls": [{"id": "call_1", "type": "function",
                                                     "function": {"name": "calculator",
                                                                  "arguments": "{}"}}]},
                         "finish_reason": "tool_calls"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        })

    tools = [{"type": "function", "function": {"name": "calculator", "parameters": {}}}]
    p = OpenAIProvider(api_key="test-key", transport=transport(handler))
    res = run(p.generate_response(MSGS, tools=tools))
    assert seen["url"] == "https://api.openai.com/v1/chat/completions"
    assert seen["auth"] == "Bearer test-key"
    assert seen["payload"]["tools"] == tools
    assert res["status"] == "success" and res["content"] == "Hello from OpenAI"
    assert res["tool_calls"][0]["function"]["name"] == "calculator"
    assert res["usage"] == {"prompt_tokens": 10, "completion_tokens": 5}
    assert p.get_health_state() == "AVAILABLE"


def test_openai_401_latches_auth_error():
    p = OpenAIProvider(api_key="bad", transport=transport(
        lambda r: httpx.Response(401, json={"error": {"message": "invalid key"}})))
    res = run(p.generate_response(MSGS))
    assert res["status"] == "error" and res["error_code"] == "auth_error"
    assert res["is_transient"] is False
    assert p.has_auth_error() and p.get_health_state() == "AUTH_ERROR"
    # Latched: subsequent calls fail fast without another request.
    res2 = run(p.generate_response(MSGS))
    assert res2["error_code"] == "auth_error"


def test_openai_429_rate_limit_cooldown():
    p = OpenAIProvider(api_key="k", transport=transport(
        lambda r: httpx.Response(429, text="rate limited", headers={"Retry-After": "120"})))
    res = run(p.generate_response(MSGS))
    assert res["error_code"] == "rate_limited" and res["is_transient"] is True
    assert p.get_health_state() == "RATE_LIMITED" and p.is_in_cooldown()


def test_openai_400_is_non_transient_client_error():
    p = OpenAIProvider(api_key="k", transport=transport(
        lambda r: httpx.Response(400, text="bad request: unknown field")))
    res = run(p.generate_response(MSGS))
    assert res["status"] == "client_error" and res["is_transient"] is False
    assert not p.has_auth_error()


def test_openai_streaming_parse():
    body = (b'data: {"choices":[{"delta":{"content":"Hel"}}]}\n\n'
            b'data: {"choices":[{"delta":{"content":"lo"}}]}\n\n'
            b'data: [DONE]\n\n')
    p = OpenAIProvider(api_key="k", transport=transport(
        lambda r: httpx.Response(200, content=body,
                                 headers={"content-type": "text/event-stream"})))

    async def collect():
        return [chunk async for chunk in p.stream_response(MSGS)]

    assert "".join(run(collect())) == "Hello"


def test_openai_streaming_not_configured():
    p = OpenAIProvider(api_key="")

    async def collect():
        return [chunk async for chunk in p.stream_response(MSGS)]

    out = "".join(run(collect()))
    assert "not configured" in out and "OPENAI_API_KEY" in out


# ---------------- Anthropic ----------------

def test_anthropic_not_configured_is_honest():
    p = AnthropicProvider(api_key="")
    assert not p.is_configured()
    res = run(p.generate_response(MSGS))
    assert res["status"] == "unconfigured" and res["is_transient"] is False
    assert "ANTHROPIC_API_KEY" in res["content"]


def test_anthropic_message_and_tool_conversion():
    system, converted = convert_messages([
        {"role": "system", "content": "Be terse."},
        {"role": "user", "content": "weather?"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "toolu_1", "type": "function",
             "function": {"name": "get_weather", "arguments": '{"city": "Delhi"}'}}]},
        {"role": "tool", "tool_call_id": "toolu_1", "content": "sunny"},
    ])
    assert system == "Be terse."
    assert converted[1]["content"][0]["type"] == "tool_use"
    assert converted[1]["content"][0]["input"] == {"city": "Delhi"}
    assert converted[2]["content"][0] == {
        "type": "tool_result", "tool_use_id": "toolu_1", "content": "sunny"}

    tools = convert_tools([{"type": "function", "function": {
        "name": "get_weather", "description": "d",
        "parameters": {"type": "object", "properties": {}}}}])
    assert tools == [{"name": "get_weather", "description": "d",
                      "input_schema": {"type": "object", "properties": {}}}]


def test_anthropic_success_parsing():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("x-api-key")
        seen["version"] = request.headers.get("anthropic-version")
        seen["payload"] = json.loads(request.content)
        return httpx.Response(200, json={
            "model": "claude-sonnet-4-5", "stop_reason": "end_turn",
            "content": [{"type": "text", "text": "Hello from Claude"}],
            "usage": {"input_tokens": 12, "output_tokens": 6},
        })

    p = AnthropicProvider(api_key="test-key", transport=transport(handler))
    res = run(p.generate_response(MSGS))
    assert seen["url"] == "https://api.anthropic.com/v1/messages"
    assert seen["key"] == "test-key" and seen["version"] == "2023-06-01"
    assert seen["payload"]["system"] == "You are NARAD."
    assert seen["payload"]["messages"] == [{"role": "user", "content": "hello"}]
    assert res["status"] == "success" and res["content"] == "Hello from Claude"
    assert res["usage"] == {"prompt_tokens": 12, "completion_tokens": 6}


def test_anthropic_tool_use_becomes_tool_calls():
    p = AnthropicProvider(api_key="k", transport=transport(lambda r: httpx.Response(200, json={
        "model": "claude-sonnet-4-5", "stop_reason": "tool_use",
        "content": [{"type": "tool_use", "id": "toolu_9", "name": "calculator",
                     "input": {"expression": "2+2"}}],
        "usage": {"input_tokens": 5, "output_tokens": 3}})))
    res = run(p.generate_response(MSGS))
    assert res["status"] == "success"
    assert res["tool_calls"][0]["function"]["name"] == "calculator"
    assert json.loads(res["tool_calls"][0]["function"]["arguments"]) == {"expression": "2+2"}


def test_anthropic_401_and_429_classification():
    p = AnthropicProvider(api_key="bad", transport=transport(
        lambda r: httpx.Response(401, json={"error": {"message": "invalid x-api-key"}})))
    res = run(p.generate_response(MSGS))
    assert res["error_code"] == "auth_error" and res["is_transient"] is False
    assert p.has_auth_error()

    p2 = AnthropicProvider(api_key="k", transport=transport(
        lambda r: httpx.Response(429, text="overloaded", headers={"Retry-After": "30"})))
    res2 = run(p2.generate_response(MSGS))
    assert res2["error_code"] == "rate_limited" and res2["is_transient"] is True
    assert p2.get_health_state() == "RATE_LIMITED" and p2.is_in_cooldown()


def test_anthropic_streaming_parse():
    body = (
        b'event: message_start\ndata: {"type":"message_start"}\n\n'
        b'event: content_block_delta\ndata: {"type":"content_block_delta",'
        b'"delta":{"type":"text_delta","text":"Nam"}}\n\n'
        b'event: content_block_delta\ndata: {"type":"content_block_delta",'
        b'"delta":{"type":"text_delta","text":"aste"}}\n\n'
        b'event: message_stop\ndata: {"type":"message_stop"}\n\n')
    p = AnthropicProvider(api_key="k", transport=transport(
        lambda r: httpx.Response(200, content=body,
                                 headers={"content-type": "text/event-stream"})))

    async def collect():
        return [chunk async for chunk in p.stream_response(MSGS)]

    assert "".join(run(collect())) == "Namaste"


# ---------------- No simulated success / routing honesty ----------------

def test_no_stub_provider_registered_and_mock_unavailable():
    from app.providers.manager import provider_manager
    ids = set(provider_manager.get_all_providers())
    assert "mock-narad" not in ids
    assert {"openai", "anthropic"} <= ids
    assert provider_manager.get_provider("claude").provider_id == "anthropic"
    assert not provider_manager.has_provider("mock-narad")


def test_router_explicit_mock_request_is_honest_error():
    from app.core.router import model_router
    decision = model_router.resolve_route(requested_provider="mock-narad", message="hi")
    assert decision.is_configured is False
    assert decision.failover_candidates == []
    assert "not available" in decision.routing_reason


def test_router_offline_order_has_no_mock():
    from app.core.router import model_router
    from app.services.connectivity import connectivity_service
    original = connectivity_service.is_online
    connectivity_service.is_online = lambda: False
    try:
        order = model_router._capability_order("GENERAL_CHAT")
    finally:
        connectivity_service.is_online = original
    assert order == ["ollama", "huggingface"]


def test_secret_redaction_covers_anthropic_and_bearer():
    from app.core.security import redact_sensitive_str
    fake_ant = "sk-ant-" + "a" * 40
    out = redact_sensitive_str(f"key={fake_ant} Authorization: Bearer {'b' * 32}")
    assert fake_ant not in out and "b" * 32 not in out
    assert "[REDACTED_API_KEY]" in out
