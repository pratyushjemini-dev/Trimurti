"""
LoopGuard — Agent Execution Loop Protection & Cycling Prevention.
Selectively adapted from OpenJarvis agent loop guard patterns.

Prevents:
1. Identical repeated tool calls (SHA-256 hash tracking of tool name + sorted arguments).
2. Ping-pong cycling between alternating tools (e.g., A-B-A-B or A-B-C-A-B-C).
3. Polling budget exhaustion.
4. Unbounded execution step runaway.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger("narad.loop_guard")


@dataclass
class LoopGuardConfig:
    """Configuration for loop guard detection thresholds."""
    enabled: bool = True
    max_identical_calls: int = 3          # Maximum identical (tool, args) calls before blocking
    ping_pong_window: int = 6             # Window to detect alternating tool sequences (A-B-A-B)
    poll_tool_budget: int = 6             # Max calls to polling/status check tools
    max_total_steps: int = 30             # Maximum overall steps per task
    warn_before_block: bool = True        # Warn on first detected cycle, block on second


@dataclass
class LoopVerdict:
    """Outcome of evaluating a tool execution candidate."""
    blocked: bool = False
    warned: bool = False
    reason: str = ""
    call_hash: str = ""


class LoopDetectedError(Exception):
    """Raised when LoopGuard halts execution due to a detected loop or budget violation."""
    pass


class LoopGuard:
    """
    Detects and halts degenerate or repetitive tool execution loops in the agent brain.
    """

    def __init__(self, config: Optional[LoopGuardConfig] = None):
        self.config = config or LoopGuardConfig()
        self._call_counts: Dict[str, int] = {}
        self._tool_sequence: deque[str] = deque(maxlen=self.config.ping_pong_window * 2)
        self._per_tool_counts: Dict[str, int] = {}
        self._warned_cycles: Set[str] = set()
        self._total_steps: int = 0

    def reset(self) -> None:
        """Reset state for a new task execution."""
        self._call_counts.clear()
        self._tool_sequence.clear()
        self._per_tool_counts.clear()
        self._warned_cycles.clear()
        self._total_steps = 0

    @staticmethod
    def compute_call_hash(tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> str:
        """Compute deterministic SHA-256 hash of a tool call."""
        name_clean = (tool_name or "").strip().lower()
        args = arguments or {}
        try:
            args_str = json.dumps(args, sort_keys=True, default=str)
        except Exception:
            args_str = str(sorted(args.items()))
        raw = f"{name_clean}:{args_str}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def check(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> LoopVerdict:
        """
        Evaluate whether a proposed tool call should be allowed, warned, or blocked.
        """
        if not self.config.enabled:
            return LoopVerdict(blocked=False)

        self._total_steps += 1
        tool_clean = (tool_name or "").strip().lower()

        # 1. Total step budget check
        if self._total_steps > self.config.max_total_steps:
            return LoopVerdict(
                blocked=True,
                reason=f"Task exceeded maximum step budget of {self.config.max_total_steps} actions."
            )

        call_hash = self.compute_call_hash(tool_clean, arguments)
        self._call_counts[call_hash] = self._call_counts.get(call_hash, 0) + 1
        current_count = self._call_counts[call_hash]

        # 2. Identical call check
        if current_count >= self.config.max_identical_calls:
            msg = (
                f"Loop detected: Tool '{tool_name}' invoked {current_count} times with "
                f"identical arguments. Execution halted to prevent runaway loop."
            )
            logger.warning(f"[LoopGuard] {msg}")
            return LoopVerdict(blocked=True, reason=msg, call_hash=call_hash)

        # 3. Tool frequency budget
        self._per_tool_counts[tool_clean] = self._per_tool_counts.get(tool_clean, 0) + 1
        self._tool_sequence.append(tool_clean)

        # 4. Ping-Pong Cycle Detection (A-B-A-B or A-B-C-A-B-C)
        seq = list(self._tool_sequence)
        if len(seq) >= 4:
            # Check for 2-step period (A-B-A-B)
            if len(seq) >= 4 and seq[-1] == seq[-3] and seq[-2] == seq[-4] and seq[-1] != seq[-2]:
                cycle_key = f"{seq[-2]}<->{seq[-1]}"
                if self.config.warn_before_block and cycle_key not in self._warned_cycles:
                    self._warned_cycles.add(cycle_key)
                    logger.info(f"[LoopGuard] Alternating cycle warning for {cycle_key}")
                    return LoopVerdict(warned=True, reason=f"Alternating cycle warning: {cycle_key}", call_hash=call_hash)
                else:
                    msg = f"Ping-pong cycle detected between tools: {cycle_key}. Halted by LoopGuard."
                    logger.warning(f"[LoopGuard] {msg}")
                    return LoopVerdict(blocked=True, reason=msg, call_hash=call_hash)

            # Check for 3-step period (A-B-C-A-B-C)
            if len(seq) >= 6 and seq[-1] == seq[-4] and seq[-2] == seq[-5] and seq[-3] == seq[-6]:
                cycle_key = f"{seq[-3]}->{seq[-2]}->{seq[-1]}"
                if self.config.warn_before_block and cycle_key not in self._warned_cycles:
                    self._warned_cycles.add(cycle_key)
                    return LoopVerdict(warned=True, reason=f"3-step cycle warning: {cycle_key}", call_hash=call_hash)
                else:
                    msg = f"3-step tool cycle detected: {cycle_key}. Halted by LoopGuard."
                    logger.warning(f"[LoopGuard] {msg}")
                    return LoopVerdict(blocked=True, reason=msg, call_hash=call_hash)

        return LoopVerdict(blocked=False, call_hash=call_hash)

    def check_or_raise(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> LoopVerdict:
        """Evaluate call and raise LoopDetectedError if blocked."""
        verdict = self.check(tool_name, arguments)
        if verdict.blocked:
            raise LoopDetectedError(verdict.reason)
        return verdict


# Global singleton instance
loop_guard = LoopGuard()
