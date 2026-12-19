"""Shared HTTP error classification for cloud LLM providers.

Classification contract (matches base.py health recording and narad.py
failover policy):
  401          -> AUTH_ERROR latched, is_transient=False (never retried)
  403          -> DEGRADED + cooldown, transient, NO permanent latch
                  (often model/region access, not a bad key)
  429          -> RATE_LIMITED cooldown (Retry-After honoured, clamped to
                  3600s); quota-flavoured 429 -> QUOTA_EXHAUSTED
  402          -> QUOTA_EXHAUSTED long cooldown, transient
  400/other 4xx-> DEGRADED, is_transient=False (surface integration bugs,
                  do not mask them with failover). A 400 mentioning quota
                  is still a client error, never quota exhaustion.
  5xx/timeout/network -> UNAVAILABLE cooldown, transient

Client-facing messages are generic; upstream bodies (redacted) go to the
server log only. Missing configuration is reported honestly as
status="unconfigured"; no provider ever fabricates a successful response.
"""
import logging
import re
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from app.providers.base import (
    HEALTH_AUTH_ERROR,
    HEALTH_DEGRADED,
    HEALTH_QUOTA_EXHAUSTED,
    HEALTH_UNAVAILABLE,
)

logger = logging.getLogger("narad.providers.http")

MAX_RETRY_AFTER_SECONDS = 3600.0

_SECRET_RE = re.compile(
    r"(sk-ant-[A-Za-z0-9_-]{10,}|sk-or-v1-[A-Za-z0-9_-]{10,}|sk-[A-Za-z0-9_-]{10,}"
    r"|gsk_[A-Za-z0-9_-]{10,}|nvapi-[A-Za-z0-9_-]{10,}|AIzaSy[A-Za-z0-9_-]{10,})"
)


def redact(text: str, limit: int = 500) -> str:
    return _SECRET_RE.sub("[REDACTED_API_KEY]", str(text or ""))[:limit]


def safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def validate_base_url(url: str, default: str, env_var: str) -> str:
    """https required; http only for loopback. Invalid -> honest default
    is NOT silently substituted: raise so misconfiguration is visible at
    provider construction in tests, but callers in production pass the
    already-validated settings value."""
    candidate = (url or "").strip().rstrip("/") or default
    parsed = urlparse(candidate)
    loopback = parsed.hostname in ("localhost", "127.0.0.1", "::1")
    if parsed.scheme == "https" and parsed.hostname:
        return candidate
    if parsed.scheme == "http" and loopback:
        return candidate
    raise ValueError(
        f"{env_var} must be an https URL (http allowed only for loopback); got {candidate!r}")


def parse_retry_after(headers: Any) -> Optional[float]:
    try:
        val = headers.get("retry-after") if headers is not None else None
        if val is None:
            return None
        secs = float(val)
        if secs <= 0:
            return None
        return min(secs, MAX_RETRY_AFTER_SECONDS)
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
    """Record health on `provider`; return generic client error dict.
    Upstream detail is logged (redacted), never returned to the client."""
    detail = redact(body_text)
    lower = detail.lower()
    logger.warning("%s upstream HTTP %s: %s", provider.display_name, status_code, detail)
    generic = f"{provider.display_name} request failed (HTTP {status_code})."
    if status_code == 401:
        provider.record_failure(generic, is_transient=False, health_state=HEALTH_AUTH_ERROR)
        return error_result(provider, model, latency_ms, "error", "auth_error",
                            generic + " Check the configured API key.", False, status_code)
    if status_code == 403:
        provider.record_failure(generic, is_transient=True, cooldown_seconds=300.0,
                                health_state=HEALTH_DEGRADED)
        return error_result(provider, model, latency_ms, "error", "forbidden",
                            generic + " Access to this model/resource was denied.",
                            True, status_code)
    if status_code == 429 and ("quota" in lower or "insufficient" in lower):
        provider.record_failure(generic, is_transient=True, cooldown_seconds=3600.0,
                                health_state=HEALTH_QUOTA_EXHAUSTED)
        return error_result(provider, model, latency_ms, "error", "quota_exhausted",
                            generic + " Provider quota exhausted.", True, status_code)
    if status_code == 429:
        provider.record_rate_limit(generic, retry_after=parse_retry_after(headers))
        return error_result(provider, model, latency_ms, "error", "rate_limited",
                            generic + " Rate limited; retry later.", True, status_code)
    if status_code == 402:
        provider.record_failure(generic, is_transient=True, cooldown_seconds=3600.0,
                                health_state=HEALTH_QUOTA_EXHAUSTED)
        return error_result(provider, model, latency_ms, "error", "quota_exhausted",
                            generic + " Provider quota exhausted.", True, status_code)
    if status_code >= 500:
        provider.record_failure(generic, is_transient=True, cooldown_seconds=30.0,
                                health_state=HEALTH_UNAVAILABLE)
        return error_result(provider, model, latency_ms, "error", "provider_unavailable",
                            generic + " Provider unavailable.", True, status_code)
    provider.record_failure(generic, is_transient=False, health_state=HEALTH_DEGRADED)
    return error_result(provider, model, latency_ms, "client_error", "client_error",
                        generic + " The request was rejected as invalid.",
                        False, status_code)
