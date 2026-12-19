"""OpenAI provider — real Chat Completions API (api.openai.com).

Streaming (SSE), tool-call passthrough, timeouts and base.py health
recording. Missing OPENAI_API_KEY returns an honest "unconfigured"
error dict; it never fabricates a response and never crashes.
"""
import json
import logging
import time
from typing import Any, AsyncGenerator, Dict, List, Optional

import httpx

from app.core.config import settings
from app.providers.base import BaseLLMProvider, HEALTH_UNAVAILABLE
from app.providers.http_common import (
    classify_http_error, error_result, redact, safe_int, unconfigured_result,
    validate_base_url,
)

logger = logging.getLogger("narad.providers.openai")

DEFAULT_BASE_URL = "https://api.openai.com/v1"
# Models that require max_completion_tokens and reject custom temperature.
_COMPLETION_TOKEN_PREFIXES = ("gpt-5", "o1", "o3", "o4")


class OpenAIProvider(BaseLLMProvider):
    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None,
                 default_model: Optional[str] = None, timeout_seconds: Optional[float] = None,
                 transport: Optional[httpx.AsyncBaseTransport] = None):
        super().__init__()
        self._api_key_override = api_key
        self._base_url = validate_base_url(base_url or getattr(settings, "OPENAI_BASE_URL", ""), DEFAULT_BASE_URL, "OPENAI_BASE_URL")
        self._default_model = default_model or getattr(settings, "OPENAI_MODEL", "") or "gpt-4o-mini"
        self._timeout = float(timeout_seconds if timeout_seconds is not None
                              else getattr(settings, "OPENAI_TIMEOUT_SECONDS", None) or getattr(settings, "PROVIDER_TIMEOUT_SECONDS", 60.0))
        self._transport = transport  # injectable for tests (httpx.MockTransport)

    @property
    def provider_id(self) -> str:
        return "openai"

    @property
    def display_name(self) -> str:
        return "OpenAI"

    def _api_key(self) -> str:
        key = self._api_key_override if self._api_key_override is not None \
            else getattr(settings, "OPENAI_API_KEY", "")
        return (key or "").strip()

    def is_configured(self) -> bool:
        return bool(self._api_key())

    def get_available_models(self) -> List[str]:
        models = [self._default_model]
        for m in ("gpt-4o-mini", "gpt-4o"):
            if m not in models:
                models.append(m)
        return models

    def supports_vision(self) -> bool:
        return True  # gpt-4o family accepts image input

    def _headers(self) -> Dict[str, str]:
        return {"Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key()}"}

    def _payload(self, messages, model, temperature, max_tokens, tools, stream, kwargs):
        payload: Dict[str, Any] = {"model": model, "messages": messages, "stream": stream}
        if model.startswith(_COMPLETION_TOKEN_PREFIXES):
            payload["max_completion_tokens"] = max_tokens
        else:
            payload["max_tokens"] = max_tokens
            payload["temperature"] = max(0.0, min(2.0, float(temperature)))
        if tools:
            payload["tools"] = tools
            if kwargs.get("tool_choice") is not None:
                payload["tool_choice"] = kwargs["tool_choice"]
        return payload

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self._timeout, transport=self._transport)

    async def generate_response(self, messages, model=None, temperature=0.7,
                                max_tokens=2048, tools=None, **kwargs) -> Dict[str, Any]:
        target_model = model or self._default_model
        if not self.is_configured():
            return unconfigured_result(self, target_model, "OPENAI_API_KEY")
        if self.has_auth_error():
            return error_result(self, target_model, 0, "error", "auth_error",
                                "OpenAI authentication previously failed; fix OPENAI_API_KEY and restart.",
                                False, 401)
        t0 = time.perf_counter()
        payload = self._payload(messages, target_model, temperature, max_tokens, tools, False, kwargs)
        try:
            async with self._client() as client:
                resp = await client.post(f"{self._base_url}/chat/completions",
                                         json=payload, headers=self._headers())
            latency_ms = int((time.perf_counter() - t0) * 1000)
            if resp.status_code != 200:
                return classify_http_error(self, target_model, latency_ms,
                                           resp.status_code, resp.text, resp.headers)
            data = resp.json()
            choice = (data.get("choices") or [{}])[0]
            message = choice.get("message") or {}
            refusal = message.get("refusal")
            raw_content = message.get("content")
            if isinstance(raw_content, list):
                content = "".join(
                    b.get("text", "") for b in raw_content
                    if isinstance(b, dict) and b.get("type") in ("text", "output_text"))
            else:
                content = raw_content or ""
            if refusal:
                content = content or str(refusal)
            tool_calls = message.get("tool_calls") or []
            usage = data.get("usage") or {}
            if not content and not tool_calls:
                self.record_failure("OpenAI returned an empty completion",
                                    is_transient=True, cooldown_seconds=15.0,
                                    health_state=HEALTH_UNAVAILABLE)
                return error_result(self, target_model, latency_ms, "error", "empty_response",
                                    "OpenAI returned an empty completion. No response was generated.",
                                    True, 200)
            self.record_success(latency_ms=latency_ms, tokens=safe_int(usage.get("total_tokens")))
            result = {
                "content": content,
                "provider": self.provider_id,
                "model": data.get("model") or target_model,
                "latency_ms": latency_ms,
                "status": "success",
                "finish_reason": choice.get("finish_reason"),
                "usage": {"prompt_tokens": safe_int(usage.get("prompt_tokens")),
                          "completion_tokens": safe_int(usage.get("completion_tokens"))},
            }
            if tool_calls:
                result["tool_calls"] = tool_calls
            return result
        except httpx.TimeoutException:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            self.record_failure(f"OpenAI timeout after {self._timeout}s", is_transient=True,
                                cooldown_seconds=30.0, health_state=HEALTH_UNAVAILABLE)
            return error_result(self, target_model, latency_ms, "error", "timeout",
                                f"OpenAI request timed out after {self._timeout}s.", True)
        except Exception as ex:  # network / malformed JSON — honest error, no crash
            latency_ms = int((time.perf_counter() - t0) * 1000)
            logger.warning("OpenAI connection error: %s", redact(str(ex)))
            self.record_failure("OpenAI connection error", is_transient=True, cooldown_seconds=20.0,
                                health_state=HEALTH_UNAVAILABLE)
            return error_result(self, target_model, latency_ms, "error", "connection_error",
                                "OpenAI connection error. No response was generated.", True)

    async def stream_response(self, messages, model=None, temperature=0.7,
                              max_tokens=2048, **kwargs) -> AsyncGenerator[str, None]:
        target_model = model or self._default_model
        if not self.is_configured():
            yield unconfigured_result(self, target_model, "OPENAI_API_KEY")["content"]
            return
        if self.has_auth_error():
            yield "OpenAI authentication previously failed; fix OPENAI_API_KEY and restart."
            return
        t0 = time.perf_counter()
        pieces = 0
        payload = self._payload(messages, target_model, temperature, max_tokens,
                                kwargs.get("tools"), True, kwargs)
        try:
            async with self._client() as client:
                async with client.stream("POST", f"{self._base_url}/chat/completions",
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
                        if raw == "[DONE]":
                            break
                        try:
                            chunk = json.loads(raw)
                        except ValueError:
                            continue
                        if chunk.get("error"):
                            err = chunk["error"]
                            detail = err.get("message") if isinstance(err, dict) else str(err)
                            logger.warning("OpenAI stream error chunk: %s", redact(str(detail)))
                            self.record_failure("OpenAI stream error", is_transient=True,
                                                cooldown_seconds=20.0,
                                                health_state=HEALTH_UNAVAILABLE)
                            yield "OpenAI streaming error. The response may be incomplete."
                            return
                        choices = chunk.get("choices") or [{}]
                        delta = choices[0].get("delta") or {}
                        piece = delta.get("content") or delta.get("refusal")
                        if piece:
                            pieces += 1
                            yield piece
            if pieces == 0:
                self.record_failure("OpenAI stream returned no content", is_transient=True,
                                    cooldown_seconds=15.0, health_state=HEALTH_UNAVAILABLE)
                yield "OpenAI returned an empty stream. No response was generated."
                return
            self.record_success(latency_ms=int((time.perf_counter() - t0) * 1000))
        except Exception as ex:
            logger.warning("OpenAI streaming error: %s", redact(str(ex)))
            self.record_failure("OpenAI streaming error", is_transient=True, cooldown_seconds=20.0,
                                health_state=HEALTH_UNAVAILABLE)
            yield "OpenAI streaming error. The response may be incomplete."
