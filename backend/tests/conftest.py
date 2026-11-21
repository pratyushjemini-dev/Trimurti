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

