"""
Pytest configuration and session fixtures for NARAD.
Provides:
  - Controlled background live server management for live E2E integration suites.
  - Marker definitions (unit vs integration).
  - Clean test isolation.
"""

import os
import socket
import threading
import time
import pytest
import requests
import uvicorn

from app.main import app

LIVE_SERVER_HOST = "127.0.0.1"
LIVE_SERVER_PORT = 8000
LIVE_SERVER_URL = f"http://{LIVE_SERVER_HOST}:{LIVE_SERVER_PORT}/api"


def is_port_listening(host: str, port: int) -> bool:
    """Check if a local TCP port is already open and accepting connections."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.5)
            return sock.connect_ex((host, port)) == 0
    except Exception:
        return False


def wait_for_server_ready(url: str, timeout: float = 12.0) -> bool:
    """Poll health endpoint until server is ready or timeout expires."""
    start = time.time()
    time.sleep(0.3)
    while time.time() - start < timeout:
        try:
            r = requests.get(f"{url}/health", timeout=2.5)
            if r.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(0.2)
    return False


@pytest.fixture(scope="session", autouse=True)
def live_test_server():
    """
    Session fixture that ensures a controlled test server is listening on
    http://127.0.0.1:8000 for live E2E suites.
    If already running, reuses it.
    Otherwise, starts an in-process Uvicorn server in a daemon thread,
    verifies readiness, and cleanly tears down on session completion.
    """
    if os.environ.get("SKIP_LIVE_SERVER") == "1":
        yield LIVE_SERVER_URL
        return

    server = None
    server_thread = None

    if not is_port_listening(LIVE_SERVER_HOST, LIVE_SERVER_PORT):
        config = uvicorn.Config(
            app,
            host=LIVE_SERVER_HOST,
            port=LIVE_SERVER_PORT,
            log_level="warning",
            access_log=False,
        )
        server = uvicorn.Server(config)
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()

        ready = wait_for_server_ready(LIVE_SERVER_URL, timeout=12.0)
        if not ready:
            if server:
                server.should_exit = True
            pytest.fail(f"Controlled test server failed to start on {LIVE_SERVER_URL} within timeout.")

    yield LIVE_SERVER_URL

    if server is not None:
        server.should_exit = True
        if server_thread is not None and server_thread.is_alive():
            server_thread.join(timeout=3.0)


@pytest.fixture(autouse=True)
def reset_global_test_state():
    """Ensure clean state isolation between individual test runs."""
    from app.services.agent_brain import agent_brain, RuntimeMode
    from app.services.connectivity import connectivity_service
    from app.providers.manager import provider_manager

    # Reset state before test
    agent_brain.set_mode(RuntimeMode.AUTO)
    connectivity_service._cached_online = True
    connectivity_service._last_probe_time = time.time()

    yield

    # Reset state after test
    agent_brain.set_mode(RuntimeMode.AUTO)
    connectivity_service._cached_online = True
    connectivity_service._last_probe_time = time.time()
    for p in provider_manager.get_all_providers().values():
        p._cooldown_until = 0.0
        p._auth_error_latched = False



# Prerequisite-aware skips: these suites exercise real host capabilities
# (macOS/Windows desktop control, screen capture, local voice/HF models, a
# running Ollama daemon, or configured cloud provider keys). Where the
# prerequisite is genuinely absent the test cannot pass honestly, so it is
# skipped with the reason named; on a machine that has the prerequisite
# (the owner's Mac/Windows node) the same test runs for real.
import importlib.util
import sys as _sys

def _has_module(name):
    return importlib.util.find_spec(name) is not None

def _ollama_up():
    return is_port_listening("127.0.0.1", 11434)

def _any_cloud_key():
    from app.core.config import settings
    return any(getattr(settings, k, "") for k in
               ("GROQ_API_KEY", "NVIDIA_API_KEY", "GEMINI_API_KEY",
                "OPENROUTER_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"))

_DESKTOP = _sys.platform in ("darwin", "win32")

_DESKTOP_TESTS = [
    "test_01_get_active_application", "test_02_open_calculator", "test_03_open_music",
    "test_04_open_safe_url", "test_05_take_screenshot",
    "test_15_apple_music_demo_with_truthful_verification",
    "test_01_screen_capture_and_optimization",
    "test_03_structured_observation_metadata_sanitization",
    "test_04_screen_change_detection", "test_05_visual_verification_app_focus",
    "test_08_truthful_unconfigured_vision_response", "test_11_kriya_dispatcher_vision_tools",
    "test_enter_stdin_input", "test_open_browser_url",
    "test_paste_text_to_active_app", "test_send_keystroke_to_active_app",
]
_VOICE_TESTS = [
    "test_01_local_stt_initialization", "test_02_indicvoice_hindi_tts",
    "test_03_hindi_tts_to_stt_loop", "test_04_chatterbox_english_tts",
    "test_06_voice_qa_pipeline", "test_09_api_stt_status",
    "test_10_api_tts_status_and_engines", "test_11_api_diagnostic_test_endpoints",
    "test_12_api_voice_interact_two_way",
]
_HF_TESTS = [
    "test_01_hf_import_and_hub_cache", "test_02_device_and_mps_detection",
    "test_03_model_cache_hit_and_inspection", "test_04_local_llm_inference",
    "test_05_local_provider_in_provider_manager", "test_06_model_router_local_capability",
    "test_08_local_embeddings_provider", "test_11_api_local_ai_status_and_generate",
]
_OLLAMA_TESTS = [
    "test_01_ollama_daemon_health", "test_02_ollama_provider_direct_generation",
    "test_03_ollama_streaming", "test_05_router_local_fast_resolution",
    "test_ollama_available", "test_ollama_model_unavailable",
]
_PREREQS = (
    [(t, _DESKTOP, "requires macOS/Windows desktop session") for t in _DESKTOP_TESTS]
    + [(t, _has_module("faster_whisper"), "requires local voice models (faster-whisper/chatterbox/indicvoice)") for t in _VOICE_TESTS]
    + [(t, _has_module("torch"), "requires local HF runtime (torch/transformers) + cached models") for t in _HF_TESTS]
    + [(t, _ollama_up(), "requires a running Ollama daemon on 127.0.0.1:11434") for t in _OLLAMA_TESTS]
    + [
        ("test_tts.py::test_tts_manager_lifecycle", _has_module("chatterbox"), "requires chatterbox-tts installed"),
        ("test_tts.py::test_tts_status_endpoint", _has_module("chatterbox"), "requires chatterbox-tts installed (browser fallback is the honest status otherwise)"),
        ("test_capabilities_matrix_chat_available_via_huggingface_or_ollama",
         _ollama_up() or _has_module("torch"), "requires Ollama daemon or local HF runtime"),
        ("test_dynamic_capabilities_matrix", _ollama_up() or _has_module("torch") or _any_cloud_key(),
         "requires a configured provider, Ollama, or local HF runtime"),
        ("test_get_runtime_capabilities", _ollama_up() or _has_module("torch") or _any_cloud_key(),
         "requires a configured provider, Ollama, or local HF runtime"),
        ("test_1_simple_chat_qubit", _any_cloud_key() or _ollama_up(),
         "requires a configured chat provider"),
        ("test_cloud_provider_rate_limit_and_retry_after", _any_cloud_key(),
         "requires a configured cloud provider key"),
        ("test_provider_failover_policy", _any_cloud_key(),
         "requires configured cloud provider keys"),
    ]
)

def pytest_collection_modifyitems(config, items):
    for item in items:
        for needle, met, reason in _PREREQS:
            if needle in item.nodeid and not met:
                item.add_marker(pytest.mark.skip(reason=f"prerequisite absent: {reason}"))
                break
