"""Anthropic provider — real Messages API (api.anthropic.com).

Converts the internal OpenAI-shaped message/tool format to Anthropic's:
system messages -> top-level `system`, assistant tool_calls -> tool_use
blocks, tool results -> user tool_result blocks, function tools ->
{name, description, input_schema}. Streaming parses Anthropic SSE events.
Missing ANTHROPIC_API_KEY returns an honest "unconfigured" error dict;
it never fabricates a response and never crashes.
"""
import json
import logging
import time
from typing import Any, AsyncGenerator, Dict, List, Optional, Tuple

import httpx

from app.core.config import settings
from app.providers.base import BaseLLMProvider, HEALTH_UNAVAILABLE
from app.providers.http_common import (
    classify_http_error, error_result, redact, unconfigured_result,
)

logger = logging.getLogger("narad.providers.anthropic")

DEFAULT_BASE_URL = "https://api.anthropic.com/v1"
ANTHROPIC_VERSION = "2023-06-01"


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
            elif isinstance(block, str):
                parts.append(block)
        return "\n".join(p for p in parts if p)
    return "" if content is None else str(content)


def convert_messages(messages: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]]]:
    """OpenAI-shaped messages -> (system_prompt, anthropic_messages)."""
    system_parts: List[str] = []
    converted: List[Dict[str, Any]] = []
    for m in messages or []:
        role = m.get("role", "user")
        if role == "system":
            text = _text_of(m.get("content"))
            if text:
                system_parts.append(text)
        elif role == "tool":
            converted.append({"role": "user", "content": [{
                "type": "tool_result",
                "tool_use_id": m.get("tool_call_id") or "unknown",
                "content": _text_of(m.get("content")),
            }]})
        elif role == "assistant" and m.get("tool_calls"):
            blocks: List[Dict[str, Any]] = []
            text = _text_of(m.get("content"))
            if text:
                blocks.append({"type": "text", "text": text})
            for tc in m["tool_calls"]:
                fn = tc.get("function") or {}
                raw_args = fn.get("arguments") or "{}"
                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                except ValueError:
                    args = {"_raw": raw_args}
                blocks.append({"type": "tool_use", "id": tc.get("id") or "tool_call",
                               "name": fn.get("name", ""), "input": args})
            converted.append({"role": "assistant", "content": blocks})
        elif role in ("user", "assistant"):
            # Preserve already-Anthropic block lists; flatten anything else to text.
            content = m.get("content")
            if isinstance(content, list) and content and all(
                    isinstance(b, dict) and "type" in b for b in content):
                converted.append({"role": role, "content": content})
            else:
                text = _text_of(content)
                if text:
                    converted.append({"role": role, "content": text})
    # Anthropic requires the first message to be from the user.
    if converted and converted[0]["role"] != "user":
        converted.insert(0, {"role": "user", "content": "(continue)"})
    if not converted:
        converted = [{"role": "user", "content": ""}]
    return "\n\n".join(system_parts), converted


def convert_tools(tools: Optional[List[Dict[str, Any]]]) -> Optional[List[Dict[str, Any]]]:
    if not tools:
        return None
    converted = []
    for t in tools:
        if not isinstance(t, dict):
            continue
        if "input_schema" in t and "name" in t:  # already Anthropic-shaped
            converted.append(t)
            continue
        fn = t.get("function") or t
        if not fn.get("name"):
            continue
        converted.append({
            "name": fn["name"],
            "description": fn.get("description", ""),
            "input_schema": fn.get("parameters") or {"type": "object", "properties": {}},
        })
    return converted or None


class AnthropicProvider(BaseLLMProvider):
    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None,
                 default_model: Optional[str] = None, timeout_seconds: Optional[float] = None,
                 transport: Optional[httpx.AsyncBaseTransport] = None):
        super().__init__()
        self._api_key_override = api_key
        self._base_url = (base_url or getattr(settings, "ANTHROPIC_BASE_URL", "") or DEFAULT_BASE_URL).rstrip("/")
        self._default_model = default_model or getattr(settings, "ANTHROPIC_MODEL", "") or "claude-sonnet-4-5"
        self._timeout = float(timeout_seconds if timeout_seconds is not None
                              else getattr(settings, "ANTHROPIC_TIMEOUT_SECONDS", 60.0))
        self._transport = transport

    @property
    def provider_id(self) -> str:
        return "anthropic"

    @property
    def display_name(self) -> str:
        return "Anthropic Claude"

    def _api_key(self) -> str:
        key = self._api_key_override if self._api_key_override is not None \
            else getattr(settings, "ANTHROPIC_API_KEY", "")
        return (key or "").strip()

    def is_configured(self) -> bool:
        return bool(self._api_key())

    def get_available_models(self) -> List[str]:
        models = [self._default_model]
        for m in ("claude-sonnet-4-5", "claude-haiku-4-5"):
            if m not in models:
                models.append(m)
        return models

    def supports_vision(self) -> bool:
        return True

    def _headers(self) -> Dict[str, str]:
        return {"Content-Type": "application/json",
                "x-api-key": self._api_key(),
                "anthropic-version": ANTHROPIC_VERSION}

    def _payload(self, messages, model, temperature, max_tokens, tools, stream):
        system, converted = convert_messages(messages)
        payload: Dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": converted,
            "temperature": max(0.0, min(1.0, temperature)),
            "stream": stream,
        }
        if system:
            payload["system"] = system
        anthropic_tools = convert_tools(tools)
        if anthropic_tools:
            payload["tools"] = anthropic_tools
        return payload

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self._timeout, transport=self._transport)

    async def generate_response(self, messages, model=None, temperature=0.7,
                                max_tokens=2048, tools=None, **kwargs) -> Dict[str, Any]:
        target_model = model or self._default_model
        if not self.is_configured():
            return unconfigured_result(self, target_model, "ANTHROPIC_API_KEY")
        if self.has_auth_error():
            return error_result(self, target_model, 0, "error", "auth_error",
                                "Anthropic authentication previously failed; fix ANTHROPIC_API_KEY and restart.",
                                False, 401)
        t0 = time.perf_counter()
        payload = self._payload(messages, target_model, temperature, max_tokens, tools, False)
        try:
            async with self._client() as client:
                resp = await client.post(f"{self._base_url}/messages",
                                         json=payload, headers=self._headers())
            latency_ms = int((time.perf_counter() - t0) * 1000)
            if resp.status_code != 200:
                return classify_http_error(self, target_model, latency_ms,
                                           resp.status_code, resp.text, resp.headers)
            data = resp.json()
            text_parts, tool_calls = [], []
            for block in data.get("content") or []:
                if block.get("type") == "text":
                    text_parts.append(block.get("text", ""))
                elif block.get("type") == "tool_use":
                    tool_calls.append({
                        "id": block.get("id", ""),
                        "type": "function",
                        "function": {"name": block.get("name", ""),
                                     "arguments": json.dumps(block.get("input") or {})},
                    })
            content = "".join(text_parts)
            usage = data.get("usage") or {}
            if not content and not tool_calls:
                self.record_failure("Anthropic returned an empty completion",
                                    is_transient=True, cooldown_seconds=15.0,
                                    health_state=HEALTH_UNAVAILABLE)
                return error_result(self, target_model, latency_ms, "error", "empty_response",
                                    "Anthropic returned an empty completion. No response was generated.",
                                    True, 200)
            prompt_tokens = usage.get("input_tokens", 0)
            completion_tokens = usage.get("output_tokens", 0)
            self.record_success(latency_ms=latency_ms, tokens=prompt_tokens + completion_tokens)
            result = {
                "content": content,
                "provider": self.provider_id,
                "model": data.get("model") or target_model,
                "latency_ms": latency_ms,
                "status": "success",
                "finish_reason": data.get("stop_reason"),
                "usage": {"prompt_tokens": prompt_tokens,
                          "completion_tokens": completion_tokens},
            }
            if tool_calls:
                result["tool_calls"] = tool_calls
            return result
        except httpx.TimeoutException:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            self.record_failure(f"Anthropic timeout after {self._timeout}s", is_transient=True,
                                cooldown_seconds=30.0, health_state=HEALTH_UNAVAILABLE)
            return error_result(self, target_model, latency_ms, "error", "timeout",
                                f"Anthropic request timed out after {self._timeout}s.", True)
        except Exception as ex:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            self.record_failure(redact(str(ex)), is_transient=True, cooldown_seconds=20.0,
                                health_state=HEALTH_UNAVAILABLE)
            return error_result(self, target_model, latency_ms, "error", "connection_error",
                                f"Anthropic connection error: {redact(str(ex))}", True)

    async def stream_response(self, messages, model=None, temperature=0.7,
                              max_tokens=2048, **kwargs) -> AsyncGenerator[str, None]:
        target_model = model or self._default_model
        if not self.is_configured():
            yield unconfigured_result(self, target_model, "ANTHROPIC_API_KEY")["content"]
            return
        t0 = time.perf_counter()
        payload = self._payload(messages, target_model, temperature, max_tokens,
                                kwargs.get("tools"), True)
        try:
            async with self._client() as client:
                async with client.stream("POST", f"{self._base_url}/messages",
                                         json=payload, headers=self._headers()) as resp:
                    if resp.status_code != 200:
                        body = (await resp.aread()).decode("utf-8", "replace")
                        result = classify_http_error(
                            self, target_model, int((time.perf_counter() - t0) * 1000),
                            resp.status_code, body, resp.headers)
                        yield result["content"]
                        return
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        raw = line[5:].strip()
                        if not raw:
                            continue
                        try:
                            event = json.loads(raw)
                        except ValueError:
                            continue
                        etype = event.get("type")
                        if etype == "content_block_delta":
                            delta = event.get("delta") or {}
                            if delta.get("type") == "text_delta" and delta.get("text"):
                                yield delta["text"]
                        elif etype == "error":
                            err = (event.get("error") or {}).get("message", "unknown error")
                            self.record_failure(redact(err), is_transient=True,
                                                cooldown_seconds=20.0,
                                                health_state=HEALTH_UNAVAILABLE)
                            yield f"Anthropic streaming error: {redact(err)}"
                            return
                        elif etype == "message_stop":
                            break
            self.record_success(latency_ms=int((time.perf_counter() - t0) * 1000))
        except Exception as ex:
            self.record_failure(redact(str(ex)), is_transient=True, cooldown_seconds=20.0,
                                health_state=HEALTH_UNAVAILABLE)
            yield f"Anthropic streaming error: {redact(str(ex))}"
