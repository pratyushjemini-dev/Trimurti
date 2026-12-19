"""Shared HTTP error classification for cloud LLM providers.

Classification contract (matches base.py health recording and narad.py
failover policy):
  401/403      -> AUTH_ERROR latched, is_transient=False (never retried)
  429          -> RATE_LIMITED cooldown (Retry-After honoured), transient
  402 / quota  -> QUOTA_EXHAUSTED long cooldown, transient
  400/other 4xx-> DEGRADED, is_transient=False (surface integration bugs,
                  do not mask them with failover)
  5xx/timeout/network -> UNAVAILABLE cooldown, transient
Missing configuration is reported honestly as status="unconfigured";
no provider in this package ever fabricates a successful response.
"""
import re
from typing import Any, Dict, Optional

from app.providers.base import (
    HEALTH_AUTH_ERROR,
    HEALTH_DEGRADED,
    HEALTH_QUOTA_EXHAUSTED,
    HEALTH_UNAVAILABLE,
)

_SECRET_RE = re.compile(
    r"(sk-ant-[A-Za-z0-9_-]{10,}|sk-or-v1-[A-Za-z0-9_-]{10,}|sk-[A-Za-z0-9_-]{10,}"
    r"|gsk_[A-Za-z0-9_-]{10,}|nvapi-[A-Za-z0-9_-]{10,}|AIzaSy[A-Za-z0-9_-]{10,})"
)


def redact(text: str, limit: int = 500) -> str:
    return _SECRET_RE.sub("[REDACTED_API_KEY]", str(text or ""))[:limit]


def parse_retry_after(headers: Any) -> Optional[float]:
    try:
        val = headers.get("retry-after") if headers is not None else None
        if val is None:
            return None
        secs = float(val)
        return secs if secs > 0 else None
    except (TypeError, ValueError):
        return None  # HTTP-date form: fall back to default cooldown


def error_result(provider, model, latency_ms, status, error_code, message,
                 is_transient, http_status=None) -> Dict[str, Any]:
    return {
        "content": message,
        "error": message,
        "error_code": error_code,
        "http_status": http_status,
        "provider": provider.provider_id,
        "model": model,
        "latency_ms": latency_ms,
        "status": status,
        "is_transient": is_transient,
        "usage": {"prompt_tokens": 0, "completion_tokens": 0},
    }


def unconfigured_result(provider, model, env_var, latency_ms=0) -> Dict[str, Any]:
    return error_result(
        provider, model, latency_ms, "unconfigured", "not_configured",
        f"{provider.display_name} is not configured: set {env_var} in backend/.env. "
        "No response was generated.",
        is_transient=False,
    )


def classify_http_error(provider, model, latency_ms, status_code, body_text,
                        headers=None) -> Dict[str, Any]:
    """Record health on `provider` and return an honest error dict."""
    detail = redact(body_text)
    lower = detail.lower()
    msg = f"{provider.display_name} request failed (HTTP {status_code}): {detail}"
    if status_code in (401, 403):
        provider.record_failure(msg, is_transient=False, health_state=HEALTH_AUTH_ERROR)
        return error_result(provider, model, latency_ms, "error", "auth_error",
                            msg, False, status_code)
    if status_code == 429:
        provider.record_rate_limit(msg, retry_after=parse_retry_after(headers))
        return error_result(provider, model, latency_ms, "error", "rate_limited",
                            msg, True, status_code)
    if status_code == 402 or "quota" in lower or "insufficient" in lower and "credit" in lower:
        provider.record_failure(msg, is_transient=True, cooldown_seconds=3600.0,
                                health_state=HEALTH_QUOTA_EXHAUSTED)
        return error_result(provider, model, latency_ms, "error", "quota_exhausted",
                            msg, True, status_code)
    if status_code >= 500:
        provider.record_failure(msg, is_transient=True, cooldown_seconds=30.0,
                                health_state=HEALTH_UNAVAILABLE)
        return error_result(provider, model, latency_ms, "error", "provider_unavailable",
                            msg, True, status_code)
    # 400 and other 4xx: client/schema bug — surface, never fail over.
    provider.record_failure(msg, is_transient=False, health_state=HEALTH_DEGRADED)
    return error_result(provider, model, latency_ms, "client_error", "client_error",
                        msg, False, status_code)
