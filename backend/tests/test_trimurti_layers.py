"""
Tests for TRIMURTI Three-Intelligence Architecture & Safeguards.
Covers:
  - LoopGuard: Duplicate calls, ping-pong cycle detection, step limits (OpenJarvis pattern)
  - Windows & Unified Computer Adapters: Cross-platform command execution & system state
  - Brahma, Vishnu, Shiva & Trimurti Orchestrator (Brahma planning, Vishnu policy, Shiva execution)
  - Persistent Background Scheduler: Interval & cron calculations
"""

import sys
import os
import pytest
from datetime import datetime, timezone

from app.services.loop_guard import LoopGuard, LoopGuardConfig, LoopDetectedError
from app.services.computer import WindowsComputerAdapter, MacComputerAdapter, UnifiedComputerAdapter
from app.services.trimurti import (
    BrahmaLayer,
    VishnuLayer,
    ShivaLayer,
    TrimurtiOrchestrator,
    trimurti,
)
from app.services.scheduler import TrimurtiScheduler, compute_next_run


# ------------------------------------------------------------------------------
# 1. LoopGuard Safeguard Tests
# ------------------------------------------------------------------------------

def test_loop_guard_duplicate_detection():
    config = LoopGuardConfig(max_identical_calls=2)
    guard = LoopGuard(config=config)
    
    # First call: OK
    assert guard.check_or_raise("search_web", {"query": "weather in Mumbai"}).blocked is False
    
    # Second identical call: Detected duplicate loop (reaches max_identical_calls=2)
    with pytest.raises(LoopDetectedError) as exc_info:
        guard.check_or_raise("search_web", {"query": "weather in Mumbai"})
    
    assert "search_web" in str(exc_info.value)
    assert "invoked 2 times" in str(exc_info.value)


def test_loop_guard_ping_pong_cycle_detection():
    config = LoopGuardConfig(warn_before_block=False)
    guard = LoopGuard(config=config)
    
    # Simulate A -> B -> A -> B ping pong
    guard.check_or_raise("list_directory", {"path": "/workspace"})
    guard.check_or_raise("read_file", {"path": "/workspace/main.py"})
    guard.check_or_raise("list_directory", {"path": "/workspace"})
    
    with pytest.raises(LoopDetectedError) as exc_info:
        guard.check_or_raise("read_file", {"path": "/workspace/main.py"})
        
    assert "Ping-pong cycle detected" in str(exc_info.value)


def test_loop_guard_max_steps():
    config = LoopGuardConfig(max_total_steps=5)
    guard = LoopGuard(config=config)
    
    for i in range(5):
        guard.check_or_raise(f"tool_{i}", {"arg": i})
        
    with pytest.raises(LoopDetectedError) as exc_info:
        guard.check_or_raise("tool_final", {})
        
    assert "exceeded maximum step budget" in str(exc_info.value).lower()


def test_loop_guard_reset():
    config = LoopGuardConfig(max_identical_calls=2)
    guard = LoopGuard(config=config)
    guard.check_or_raise("tool_a", {"x": 1})
    
    # Resetting clears history
    guard.reset()
    assert guard._total_steps == 0
    assert len(guard._call_counts) == 0
    # Should now succeed without throwing
    assert guard.check_or_raise("tool_a", {"x": 1}).blocked is False


# ------------------------------------------------------------------------------
# 2. Windows & Unified Computer Adapter Tests
# ------------------------------------------------------------------------------

def test_windows_computer_adapter_command_execution():
    adapter = WindowsComputerAdapter()
    
    # Test execute_shell returns a dict with expected keys
    res = adapter.execute_shell("echo 'Trimurti Windows Test'")
    assert isinstance(res, dict)
    assert "success" in res


def test_windows_computer_adapter_system_state():
    adapter = WindowsComputerAdapter()
    
    state = adapter.get_system_state()
    assert isinstance(state, dict)
    assert state.get("success") is True
    assert state.get("platform") == "Windows"
    assert "active_application" in state


def test_unified_computer_adapter_routing():
    adapter = UnifiedComputerAdapter()
    
    if sys.platform == "win32":
        assert adapter.active_adapter == adapter.windows_adapter
    else:
        assert adapter.active_adapter == adapter.mac_adapter


# ------------------------------------------------------------------------------
# 3. TRIMURTI Three-Intelligence Layer Tests
# ------------------------------------------------------------------------------

def test_trimurti_layers_initialization():
    orchestrator = TrimurtiOrchestrator()
    
    assert isinstance(orchestrator.brahma, BrahmaLayer)
    assert isinstance(orchestrator.vishnu, VishnuLayer)
    assert isinstance(orchestrator.shiva, ShivaLayer)
    
    # Status inspection
    status = orchestrator.get_status()
    status_dict = status.to_dict()
    assert status_dict["system"] == "TRIMURTI"
    assert "role" in status_dict
    assert "layers" in status_dict
    assert "brahma" in status_dict["layers"]
    assert "vishnu" in status_dict["layers"]
    assert "shiva" in status_dict["layers"]


def test_brahma_planning():
    orchestrator = TrimurtiOrchestrator()
    plan_res = orchestrator.brahma.plan_objective("Backup SQLite database to archive folder")
    
    assert isinstance(plan_res, dict)
    assert plan_res.get("success") is True
    assert "steps" in plan_res
    assert len(plan_res["steps"]) > 0


def test_vishnu_policy_and_health():
    orchestrator = TrimurtiOrchestrator()
    
    # Safe tool permission
    safe_perm = orchestrator.vishnu.check_permission("search_web")
    assert safe_perm["requires_confirmation"] is False
    
    # Destructive tool permission
    dangerous_perm = orchestrator.vishnu.check_permission("execute_bash")
    assert dangerous_perm["requires_confirmation"] is True
    
    # System health check
    health = orchestrator.vishnu.get_system_health()
    assert "status" in health
    assert "database_dialect" in health


def test_shiva_computer_command():
    orchestrator = TrimurtiOrchestrator()
    
    # State inspection
    state = orchestrator.shiva.run_computer_command("get_system_state")
    assert isinstance(state, dict)
    assert state.get("success") is True


# ------------------------------------------------------------------------------
# 4. Persistent Background Scheduler Tests
# ------------------------------------------------------------------------------

def test_scheduler_interval_calculation():
    now = datetime.now(timezone.utc)
    
    # 300 seconds
    next_run = compute_next_run("interval", "300", now)
    assert next_run is not None
    diff = (next_run - now).total_seconds()
    assert 295 <= diff <= 305


def test_scheduler_once_calculation():
    now = datetime.now(timezone.utc)
    target_time_str = (now.replace(year=now.year + 1)).strftime("%Y-12-01T10:00:00Z")
    
    next_run = compute_next_run("once", target_time_str, now)
    assert next_run is not None
    assert next_run.year == now.year + 1
    assert next_run.month == 12
    assert next_run.day == 1
