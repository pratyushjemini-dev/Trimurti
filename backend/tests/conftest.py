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



# Prerequisite-aware skips: these tests exercise real host capabilities
# (macOS/Windows desktop control, screen capture, local voice/HF models, a
# running Ollama daemon with the configured model, or configured cloud
# provider keys). Where the prerequisite is genuinely absent the test cannot
# pass honestly, so it is skipped with the reason named; on a machine that
# has the prerequisite (the owner's Mac/Windows node) it runs for real.
# Rules use full nodeids so a same-named test elsewhere is never gated.
# Software-only tests (mocked HTTP, honest-status assertions, registration)
# are deliberately NOT listed here and always run.
import importlib.util
import sys as _sys

def _has_module(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False

_OLLAMA_MODEL_CACHE = {}

def _ollama_model_present():
    """True only if the daemon answers /api/tags AND lists the configured model."""
    if "value" in _OLLAMA_MODEL_CACHE:
        return _OLLAMA_MODEL_CACHE["value"]
    result = False
    try:
        import json as _json
        import urllib.request as _urlreq
        from app.core.config import settings as _settings
        base = getattr(_settings, "OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        wanted = getattr(_settings, "OLLAMA_MODEL", "")
        with _urlreq.urlopen(f"{base}/api/tags", timeout=1.5) as resp:
            names = [m.get("name", "") for m in _json.load(resp).get("models", [])]
        result = bool(wanted) and any(
            n == wanted or n.split(":")[0] == wanted.split(":")[0] for n in names)
    except Exception:
        result = False
    _OLLAMA_MODEL_CACHE["value"] = result
    return result

def _any_cloud_key():
    from app.core.config import settings
    return any(getattr(settings, k, "") for k in
               ("GROQ_API_KEY", "NVIDIA_API_KEY", "GEMINI_API_KEY",
                "OPENROUTER_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"))

_DARWIN = _sys.platform == "darwin"
_DESKTOP = _sys.platform in ("darwin", "win32")
_HF_RUNTIME = _has_module("torch") and _has_module("transformers") and _has_module("sentence_transformers")

_V4 = "tests/test_v4_computer_agent.py::TestV4ComputerAgent::"
_V5 = "tests/test_v5_trinetra.py::TestV5Trinetra::"
_V81 = "tests/test_v81_computer_execution.py::TestV81ComputerExecution::"
_V7 = "tests/test_v7_voice.py::"
_V71 = "tests/test_v71_local_ai.py::"
_OLL = "tests/test_ollama.py::"

_PREREQS = [
    # Apple-specific (AppleScript / Apple Music / MacComputerAdapter): darwin only
    (_V4 + "test_03_open_music", _DARWIN, "requires macOS (Apple Music)"),
    (_V4 + "test_15_apple_music_demo_with_truthful_verification", _DARWIN, "requires macOS (Apple Music)"),
    (_V81 + "test_open_browser_url", _DARWIN, "requires macOS (MacComputerAdapter)"),
    (_V81 + "test_paste_text_to_active_app", _DARWIN, "requires macOS (MacComputerAdapter)"),
    (_V81 + "test_send_keystroke_to_active_app", _DARWIN, "requires macOS (MacComputerAdapter)"),
    (_V81 + "test_enter_stdin_input", _DARWIN, "requires macOS (MacComputerAdapter)"),
    # Generic desktop session (macOS or Windows)
    (_V4 + "test_01_get_active_application", _DESKTOP, "requires macOS/Windows desktop session"),
    (_V4 + "test_02_open_calculator", _DESKTOP, "requires macOS/Windows desktop session"),
    (_V4 + "test_04_open_safe_url", _DESKTOP, "requires macOS/Windows desktop session"),
    (_V4 + "test_05_take_screenshot", _DESKTOP, "requires macOS/Windows desktop session"),
    (_V5 + "test_01_screen_capture_and_optimization", _DESKTOP, "requires macOS/Windows screen capture"),
    (_V5 + "test_03_structured_observation_metadata_sanitization", _DESKTOP, "requires macOS/Windows screen capture"),
    (_V5 + "test_04_screen_change_detection", _DESKTOP, "requires macOS/Windows screen capture"),
    (_V5 + "test_05_visual_verification_app_focus", _DESKTOP, "requires macOS/Windows desktop session"),
    (_V5 + "test_11_kriya_dispatcher_vision_tools", _DESKTOP, "requires macOS/Windows screen capture"),
    # VAANI per engine
    (_V7 + "test_01_local_stt_initialization", _has_module("faster_whisper"), "requires faster-whisper installed"),
    (_V7 + "test_02_indicvoice_hindi_tts", _has_module("indicvoice"), "requires indicvoice installed"),
    (_V7 + "test_03_hindi_tts_to_stt_loop", _has_module("indicvoice") and _has_module("faster_whisper"),
     "requires indicvoice + faster-whisper installed"),
    (_V7 + "test_04_chatterbox_english_tts", _has_module("chatterbox"), "requires chatterbox-tts installed"),
    (_V7 + "test_06_voice_qa_pipeline", _has_module("faster_whisper") and (_has_module("chatterbox") or _has_module("indicvoice")),
     "requires faster-whisper + a local TTS engine installed"),
    (_V7 + "test_11_api_diagnostic_test_endpoints", _has_module("chatterbox") or _has_module("indicvoice"),
     "requires a local TTS engine (chatterbox/indicvoice) installed"),
    (_V7 + "test_12_api_voice_interact_two_way", _has_module("indicvoice") and _has_module("faster_whisper"),
     "requires indicvoice + faster-whisper installed"),
    # Local HF: full runtime, not torch alone. test_05 registration always runs.
    (_V71 + "test_01_hf_import_and_hub_cache", _HF_RUNTIME, "requires torch+transformers+sentence-transformers + cached models"),
    (_V71 + "test_02_device_and_mps_detection", _HF_RUNTIME, "requires torch+transformers+sentence-transformers"),
    (_V71 + "test_03_model_cache_hit_and_inspection", _HF_RUNTIME, "requires torch+transformers+sentence-transformers + cached models"),
    (_V71 + "test_04_local_llm_inference", _HF_RUNTIME, "requires torch+transformers+sentence-transformers + cached models"),
    (_V71 + "test_06_model_router_local_capability", _HF_RUNTIME, "requires torch+transformers+sentence-transformers"),
    (_V71 + "test_08_local_embeddings_provider", _HF_RUNTIME, "requires torch+transformers+sentence-transformers + cached models"),
    (_V71 + "test_11_api_local_ai_status_and_generate", _HF_RUNTIME, "requires torch+transformers+sentence-transformers + cached models"),
    # Ollama: daemon AND configured model present. The mocked
    # test_phase2_master_upgrade ollama tests always run.
    (_OLL + "test_01_ollama_daemon_health", _ollama_model_present(), "requires Ollama daemon with the configured model pulled"),
    (_OLL + "test_02_ollama_provider_direct_generation", _ollama_model_present(), "requires Ollama daemon with the configured model pulled"),
    (_OLL + "test_03_ollama_streaming", _ollama_model_present(), "requires Ollama daemon with the configured model pulled"),
    (_OLL + "test_05_router_local_fast_resolution", _ollama_model_present(), "requires Ollama daemon with the configured model pulled"),
    # Provider / runtime dependent
    ("tests/test_phase1_security_reliability.py::TestOfflineCapabilitiesDetection::test_capabilities_matrix_chat_available_via_huggingface_or_ollama",
     _ollama_model_present() or _HF_RUNTIME, "requires Ollama model or local HF runtime"),
    ("tests/test_agent_brain_master.py::TestOperationalModes::test_dynamic_capabilities_matrix",
     _ollama_model_present() or _HF_RUNTIME or _any_cloud_key(), "requires a configured provider, Ollama model, or local HF runtime"),
    ("tests/test_agent_brain_master.py::TestIOSAPIContracts::test_get_runtime_capabilities",
     _ollama_model_present() or _HF_RUNTIME or _any_cloud_key(), "requires a configured provider, Ollama model, or local HF runtime"),
    ("tests/test_agent_brain_master.py::TestSection34RequiredE2E::test_1_simple_chat_qubit",
     _any_cloud_key() or _ollama_model_present(), "requires a configured chat provider"),
    ("tests/test_phase2_master_upgrade.py::test_cloud_provider_rate_limit_and_retry_after",
     _any_cloud_key(), "requires a configured cloud provider key"),
    ("tests/test_phase2_master_upgrade.py::test_provider_failover_policy",
     _any_cloud_key(), "requires configured cloud provider keys"),
]

def pytest_collection_modifyitems(config, items):
    rules = dict()
    for nodeid, met, reason in _PREREQS:
        rules.setdefault(nodeid, (met, reason))
    for item in items:
        rule = rules.get(item.nodeid)
        if rule and not rule[0]:
            item.add_marker(pytest.mark.skip(reason=f"prerequisite absent: {rule[1]}"))
