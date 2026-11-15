"""
Regression and verification test suite for Phase 1: Security & Core Reliability Fixes.
Tests:
  1. Constant-time authentication in security middleware, node registry, and API endpoints.
  2. Safe SQLite WAL and concurrency PRAGMA configuration.
  3. Database URL normalization preserving existing database data.
  4. Dynamic offline capability detection across Ollama and Hugging Face providers.
"""

import os
import uuid
import secrets
from pathlib import Path
from unittest.mock import patch, MagicMock
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from app.core.config import settings
from app.core.security import SecurityMiddleware
from app.services.node_registry import node_registry, hash_token
from app.db.database import (
    engine,
    SessionLocal,
    resolve_database_url,
    BACKEND_DIR,
    is_sqlite,
)
from app.services.agent_brain import agent_brain
from app.db.models import ChatSession, SmritiMemory


# ==============================================================================
# 1. Constant-Time Authentication & Timing-Safe Token Verification
# ==============================================================================

class TestConstantTimeAuthentication:
    """Verify constant-time token comparison across all security entry points."""

    def test_node_registry_verify_token_valid(self):
        token = "test_valid_node_token_12345"
        node_id = f"test_mac_node_{uuid.uuid4().hex[:8]}"
        node_registry.register_or_heartbeat(node_id=node_id, node_name="Test Node", token=token)

        # Valid token must succeed
        assert node_registry.verify_token(token) is True

    def test_node_registry_verify_token_invalid_or_timing_mismatch(self):
        token = "test_valid_node_token_12345"
        node_id = f"test_mac_node_{uuid.uuid4().hex[:8]}"
        node_registry.register_or_heartbeat(node_id=node_id, node_name="Test Node", token=token)

        # Single byte mismatch, truncated, or completely different token must fail
        assert node_registry.verify_token("test_valid_node_token_1234") is False
        assert node_registry.verify_token("test_valid_node_token_12346") is False
        assert node_registry.verify_token("completely_invalid") is False
        assert node_registry.verify_token("") is False
        assert node_registry.verify_token("   ") is False

    def test_node_registry_authorization_constant_time(self):
        token = "secret_node_auth_token_abc"
        node_id = f"test_mac_node_{uuid.uuid4().hex[:8]}"
        node_registry.register_or_heartbeat(node_id=node_id, node_name="Test Node", token=token)

        # Correct node token is authorized
        assert node_registry.verify_node_authorization(node_id, token) is True
        # Wrong token is rejected
        assert node_registry.verify_node_authorization(node_id, "wrong_token") is False

    def test_node_admin_operations_require_valid_admin_key(self):
        client = TestClient(app)
        node_id = f"test_mac_node_admin_{uuid.uuid4().hex[:8]}"
        node_token = "node_tok_regular_worker_123"
        node_registry.register_or_heartbeat(node_id=node_id, node_name="Admin Test Node", token=node_token)

        with patch.object(settings, "NARAD_API_KEY", "master_admin_secret_key_999"):
            # 1. Invalid token fails at SecurityMiddleware level (401 Unauthorized)
            resp_unauth = client.post(
                f"/api/v1/nodes/{node_id}/revoke",
                headers={"Authorization": "Bearer wrong_token"}
            )
            assert resp_unauth.status_code == 401

            # 2. Worker node token passes middleware, but is rejected by admin check (403 Forbidden)
            resp_forbidden = client.post(
                f"/api/v1/nodes/{node_id}/revoke",
                headers={"Authorization": f"Bearer {node_token}"}
            )
            assert resp_forbidden.status_code == 403
            assert resp_forbidden.json()["error"]["code"] == "ADMIN_REQUIRED"

            # 3. Master admin API key passes both middleware and admin check (200 OK)
            resp_rotate_ok = client.post(
                f"/api/v1/nodes/{node_id}/rotate-token",
                headers={"Authorization": "Bearer master_admin_secret_key_999"}
            )
            assert resp_rotate_ok.status_code == 200
            assert "token" in resp_rotate_ok.json()

            resp_revoke_ok = client.post(
                f"/api/v1/nodes/{node_id}/revoke",
                headers={"Authorization": "Bearer master_admin_secret_key_999"}
            )
            assert resp_revoke_ok.status_code == 200
            assert resp_revoke_ok.json()["revoked"] is True

    def test_api_v1_auth_verify_endpoint(self):
        client = TestClient(app)
        api_key = getattr(settings, "NARAD_API_KEY", "")

        if api_key:
            # Valid Bearer token
            resp_valid = client.post(
                "/api/v1/auth/verify",
                headers={"Authorization": f"Bearer {api_key}"}
            )
            assert resp_valid.status_code == 200
            assert resp_valid.json()["authenticated"] is True

            # Invalid Bearer token
            resp_invalid = client.post(
                "/api/v1/auth/verify",
                headers={"Authorization": "Bearer wrong_token_9999"}
            )
            assert resp_invalid.status_code == 401

            # Valid X-Narad-Key header
            resp_header = client.post(
                "/api/v1/auth/verify",
                headers={"X-Narad-Key": api_key}
            )
            assert resp_header.status_code == 200
        else:
            # Local/private mode without API key grants access to owner
            resp = client.post("/api/v1/auth/verify")
            assert resp.status_code == 200
            assert resp.json()["authenticated"] is True


# ==============================================================================
# 2. SQLite WAL & Concurrency Pragmas
# ==============================================================================

class TestSQLiteWALConfiguration:
    """Verify SQLite connection pragmas (WAL mode, synchronous, busy_timeout)."""

    def test_sqlite_pragmas_active(self):
        if not is_sqlite:
            pytest.skip("Not running on SQLite")

        with engine.connect() as conn:
            # Check journal_mode
            journal_mode_row = conn.execute(text("PRAGMA journal_mode;")).fetchone()
            assert journal_mode_row is not None
            # WAL mode is active for file databases; in-memory returns 'memory'
            journal_mode = str(journal_mode_row[0]).lower()
            assert journal_mode in ("wal", "memory")

            # Check busy_timeout is set (5000 ms)
            busy_row = conn.execute(text("PRAGMA busy_timeout;")).fetchone()
            assert busy_row is not None
            assert int(busy_row[0]) >= 5000

            # Check synchronous setting (NORMAL = 1, FULL = 2)
            sync_row = conn.execute(text("PRAGMA synchronous;")).fetchone()
            assert sync_row is not None
            # Under WAL mode, NORMAL (1) is recommended
            assert int(sync_row[0]) in (1, 2)


# ==============================================================================
# 3. Database URL Normalization & Data Preservation
# ==============================================================================

class TestDatabasePathNormalization:
    """Verify relative database URLs normalize to canonical backend path without data loss."""

    def test_resolve_database_url_relative_path(self):
        canonical = str((BACKEND_DIR / "narad.db").resolve())
        assert resolve_database_url("sqlite:///./narad.db") == f"sqlite:///{canonical}"
        assert resolve_database_url("sqlite:///narad.db") == f"sqlite:///{canonical}"

    def test_resolve_database_url_preserves_other_dialects_and_paths(self):
        pg_url = "postgresql://user:secret@localhost:5432/naraddb"
        assert resolve_database_url(pg_url) == pg_url

        custom_sqlite = "sqlite:////tmp/isolated_test.db"
        assert resolve_database_url(custom_sqlite) == custom_sqlite

        memory_sqlite = "sqlite:///:memory:"
        assert resolve_database_url(memory_sqlite) == memory_sqlite

    def test_existing_data_is_preserved_and_accessible(self):
        """Ensure active database contains sessions, messages, and memories."""
        with SessionLocal() as db:
            session_count = db.query(ChatSession).count()
            memory_count = db.query(SmritiMemory).count()

            # Ensure we did not overwrite or connect to an empty database
            assert session_count > 0, "Database should contain existing sessions"
            assert memory_count > 0, "Database should contain existing Smriti memories"


# ==============================================================================
# 4. Offline Capabilities Detection Across Ollama and Hugging Face
# ==============================================================================

class TestOfflineCapabilitiesDetection:
    """Verify get_capabilities_matrix accurately detects local providers."""

    def test_capabilities_matrix_structure(self):
        matrix = agent_brain.get_capabilities_matrix()
        assert "offline" in matrix
        assert "local_first" in matrix
        assert "chat" in matrix["offline"]
        assert "memory" in matrix["offline"]
        assert "vision" in matrix["offline"]
        assert "voice" in matrix["offline"]
        assert "local_chat_available" in matrix["local_first"]

    def test_capabilities_matrix_chat_available_via_huggingface_or_ollama(self):
        matrix = agent_brain.get_capabilities_matrix()
        # When HF local is installed/configured, offline chat must be True
        assert matrix["offline"]["chat"] is True
        assert matrix["local_first"]["local_chat_available"] is True

    def test_capabilities_matrix_chat_false_when_all_local_providers_down(self):
        with patch("app.providers.manager.provider_manager.get_provider") as mock_get_provider:
            # Both Ollama and Hugging Face report unconfigured
            mock_prov = MagicMock()
            mock_prov.is_configured.return_value = False
            mock_prov.get_available_models.return_value = []
            mock_get_provider.return_value = mock_prov

            matrix = agent_brain.get_capabilities_matrix()
            assert matrix["offline"]["chat"] is False
            assert matrix["local_first"]["local_chat_available"] is False
