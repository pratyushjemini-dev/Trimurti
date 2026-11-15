"""
NARAD V7.2 — Live Ollama Integration Test Suite.
Requires an active Ollama daemon listening on http://localhost:11434 with model installed.
Marked as 'integration'. Skips with a clear report when the daemon is not running.
"""

import asyncio
import socket
import pytest
import httpx

from app.providers.ollama import OllamaProvider
from app.core.config import settings


def is_ollama_daemon_running(base_url: str = "http://localhost:11434") -> bool:
    """Synchronously ping the Ollama daemon tags endpoint to check availability."""
    try:
        with httpx.Client(timeout=1.0) as client:
            resp = client.get(f"{base_url.rstrip('/')}/api/tags")
            return resp.status_code == 200
    except Exception:
        return False


pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def require_live_ollama():
    """Skip tests if the real Ollama daemon is not running."""
    base_url = settings.OLLAMA_BASE_URL
    if not is_ollama_daemon_running(base_url):
        pytest.skip(
            f"Ollama daemon unavailable at {base_url}. "
            "Start Ollama with 'ollama serve' to run live integration tests."
        )


def test_live_ollama_daemon_health():
    """Verify live Ollama daemon responds with healthy status and models."""
    provider = OllamaProvider()
    health = asyncio.run(provider.check_health_async())
    assert health["healthy"] is True
    assert health["status"] in ("ONLINE", "MODEL_MISSING")
    assert isinstance(health["models"], list)


def test_live_ollama_generation_if_model_present():
    """Verify live token generation if target model is installed."""
    provider = OllamaProvider()
    health = asyncio.run(provider.check_health_async())
    if not health.get("model_ready"):
        pytest.skip(f"Model '{settings.OLLAMA_MODEL}' not pulled in Ollama. Pull with 'ollama pull {settings.OLLAMA_MODEL}'.")

    response = asyncio.run(
        provider.generate_response(
            messages=[
                {"role": "user", "content": "Extract city: I live in Berlin."},
            ],
            temperature=0.1,
            max_tokens=32,
        )
    )
    assert response["status"] == "success"
    assert response["provider"] == "ollama"
    assert len(response["content"]) > 0
    assert response["latency_ms"] > 0
