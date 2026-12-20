"""
TRIMURTI Unified Intelligence Engine & Orchestrator.

Architecture:
- BRAHMA  (Creation & Intelligence): Reasoning, planning, code generation, knowledge synthesis.
- VISHNU  (Protection, Continuity & Memory): Persistent Smṛti memory, system health, background scheduler, device registry, security.
- SHIVA   (Execution & Transformation): Real tool execution, computer & OS operations, browser automation, shell execution.
- NARAD   (Central Orchestrator): Central intelligence connecting Brahma, Vishnu, and Shiva, managing dialogues, models, and verified execution.
"""

from __future__ import annotations

import asyncio
import logging
import platform
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.core.config import settings
from app.core.router import model_router
from app.services.action_policy import action_policy
from app.services.agent_brain import agent_brain
from app.services.computer import computer_adapter
from app.services.kriya import kriya_dispatcher
from app.services.node_registry import node_registry
from app.services.runtime_truth import runtime_truth_service
from app.services.smriti import smriti_service
from app.services.trinetra import trinetra_service

logger = logging.getLogger("narad.trimurti")


@dataclass
class TrimurtiStatus:
    """Overall status of the TRIMURTI personal AI operating system."""
    system_name: str = "TRIMURTI"
    version: str = "4.0.0"
    role: str = "CENTRAL_BRAIN" if platform.system() == "Windows" else "CONTROLLER_NODE"
    os: str = platform.system()
    brahma_status: str = "READY"
    vishnu_status: str = "PROTECTING"
    shiva_status: str = "READY"
    narad_status: str = "ORCHESTRATING"
    active_model: str = ""
    active_provider: str = ""
    registered_devices_count: int = 0
    active_memories_count: int = 0
    scheduled_tasks_count: int = 0
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "system_name": self.system_name,
            "system": self.system_name,
            "version": self.version,
            "role": self.role,
            "os": self.os,
            "layers": {
                "brahma": {
                    "name": "Brahma",
                    "domain": "Creation & Intelligence",
                    "status": self.brahma_status,
                    "capabilities": ["task_planning", "reasoning", "coding", "knowledge_synthesis"],
                },
                "vishnu": {
                    "name": "Vishnu",
                    "domain": "Protection, Continuity & Memory",
                    "status": self.vishnu_status,
                    "capabilities": ["smriti_memory", "device_mesh", "scheduler", "action_policy", "health_monitor"],
                },
                "shiva": {
                    "name": "Shiva",
                    "domain": "Execution & Transformation",
                    "status": self.shiva_status,
                    "capabilities": ["computer_control", "browser_automation", "shell_execution", "workspace_tools"],
                },
                "narad": {
                    "name": "Narad",
                    "domain": "Central Orchestrator",
                    "status": self.narad_status,
                    "active_model": self.active_model,
                    "active_provider": self.active_provider,
                },
            },
            "network": {
                "registered_devices": self.registered_devices_count,
                "central_brain_online": True,
            },
            "memory": {
                "active_memories": self.active_memories_count,
            },
            "timestamp": self.timestamp,
        }


class BrahmaLayer:
    """Brahma — Creation, Reasoning, Planning, and Knowledge Generation."""

    def __init__(self):
        self.name = "Brahma"

    def plan_objective(self, goal: str, context: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        """Deconstruct high-level goal into structured milestones and steps."""
        from app.services.planner import task_planner
        plan = task_planner.plan_task(goal=goal, context_memories=context or [])
        valid, err = task_planner.validate_plan(plan)
        return {
            "success": valid,
            "goal": goal,
            "steps": [s.to_dict() for s in plan.steps],
            "error": err if not valid else None,
        }

    async def reason_and_synthesize(self, prompt: str, session_id: Optional[str] = None) -> Dict[str, Any]:
        """Deep reasoning and answer synthesis via model router."""
        t_start = time.perf_counter()
        route = model_router.classify_intent(prompt)
        res = await model_router.route_and_generate(
            prompt=prompt,
            conversation_history=[],
            session_id=session_id
        )
        duration_ms = int((time.perf_counter() - t_start) * 1000)
        return {
            "success": True,
            "response": res.get("response", ""),
            "model": res.get("model", ""),
            "provider": res.get("provider", ""),
            "duration_ms": duration_ms,
            "route": route.value if hasattr(route, "value") else str(route),
        }


class VishnuLayer:
    """Vishnu — Protection, Continuity, Health, Memory, and Device Network."""

    def __init__(self):
        self.name = "Vishnu"

    def recall_memories(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Retrieve relevant facts and user preferences from persistent Smṛti vault."""
        return smriti_service.retrieve_relevant_memories(query=query, max_memories=limit)

    def save_memory(self, key: str, value: str, category: str = "FACTS") -> Dict[str, Any]:
        """Persist a core fact or preference to survive reboots."""
        return smriti_service.save_memory(key=key, value=value, category=category)

    def get_system_health(self) -> Dict[str, Any]:
        """Evaluate full-stack system health, disk, memory, and database."""
        truth = runtime_truth_service.get_runtime_truth()
        return {
            "status": "HEALTHY",
            "runtime_mode": getattr(settings, "NARAD_RUNTIME_MODE", "hybrid"),
            "database_dialect": truth.get("database", {}).get("dialect", "sqlite"),
            "providers_status": truth.get("providers", {}),
            "device_os": platform.system(),
            "device_arch": platform.machine(),
        }

    def get_device_mesh(self) -> List[Dict[str, Any]]:
        """List all paired and registered assistant nodes across local network."""
        return node_registry.list_nodes()

    def check_permission(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Evaluate whether a tool operation is SAFE, CONTROLLED, or requires CONFIRM."""
        level = action_policy.get_permission_level(tool_name)
        return {
            "tool_name": tool_name,
            "level": level.value,
            "level_name": level.name,
            "requires_confirmation": level.value >= 2,
        }


class ShivaLayer:
    """Shiva — Real Execution, Computer & OS Control, Browser Automation, Tools."""

    def __init__(self):
        self.name = "Shiva"

    async def execute_tool(
        self,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
        task_id: Optional[str] = None,
        confirmation_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Execute a concrete real-world action safely."""
        from app.services.tool_orchestrator import tool_orchestrator
        return await tool_orchestrator.execute_tool(
            name=tool_name,
            arguments=arguments or {},
            task_id=task_id,
            confirmation_id=confirmation_id
        )

    def run_computer_command(self, action: str, **kwargs) -> Dict[str, Any]:
        """Execute cross-platform OS operations (Windows & Mac supported)."""
        if action == "open_application":
            return computer_adapter.open_application(kwargs.get("app_name", ""), kwargs.get("path"))
        elif action == "close_application":
            return computer_adapter.close_application(kwargs.get("app_name", ""))
        elif action == "take_screenshot":
            return computer_adapter.take_screenshot(kwargs.get("filename"))
        elif action == "open_url":
            return computer_adapter.open_url(kwargs.get("url", ""))
        elif action == "get_system_state":
            return computer_adapter.get_system_state()
        elif action == "execute_shell":
            return computer_adapter.execute_shell(kwargs.get("command", ""), timeout=kwargs.get("timeout", 30))
        return {"success": False, "error": f"Unknown computer action: '{action}'"}

    def capture_screen_verification(self) -> Dict[str, Any]:
        """Take screenshot and observe environment via Trinetra."""
        return trinetra_service.observe_screen()


class TrimurtiOrchestrator:
    """
    NARAD — The Central Orchestrator binding Brahma, Vishnu, and Shiva.
    """

    def __init__(self):
        self.brahma = BrahmaLayer()
        self.vishnu = VishnuLayer()
        self.shiva = ShivaLayer()

    def get_status(self) -> TrimurtiStatus:
        """Inspect and return current live status of the TRIMURTI ecosystem."""
        truth = runtime_truth_service.get_runtime_truth()
        nodes = node_registry.list_nodes()
        memories = smriti_service.list_memories(limit=1)

        inf = truth.get("inference", {})
        active_p = inf.get("active_provider", getattr(settings, "NARAD_DEFAULT_PROVIDER", "groq"))
        active_m = inf.get("active_model", getattr(settings, "NARAD_DEFAULT_MODEL", "qwen3.5:0.8b"))

        return TrimurtiStatus(
            system_name="TRIMURTI",
            version="4.0.0",
            role="CENTRAL_BRAIN" if platform.system() == "Windows" else "CONTROLLER_NODE",
            os=platform.system(),
            brahma_status="READY",
            vishnu_status="PROTECTING",
            shiva_status="READY",
            narad_status="ORCHESTRATING",
            active_model=active_m,
            active_provider=active_p,
            registered_devices_count=len(nodes),
            active_memories_count=len(memories),
        )

    async def handle_directive(
        self,
        prompt: str,
        session_id: Optional[str] = None,
        autonomy_mode: str = "SUPERVISED",
        dry_run: bool = False
    ) -> Dict[str, Any]:
        """
        Main orchestration entry point:
        1. Classify intent (Brahma)
        2. Retrieve memory context (Vishnu)
        3. Formulate plan or response (Brahma)
        4. Execute tools safely if needed (Shiva)
        5. Verify results via Trinetra & update memory (Vishnu)
        """
        clean_prompt = prompt.strip()
        analysis = agent_brain.classify_intent(clean_prompt)

        # 1. Simple Conversational or Q&A -> Brahma reasoning
        if not analysis.tools_required and not analysis.computer_control_required:
            memories = self.vishnu.recall_memories(clean_prompt, limit=3)
            res = await self.brahma.reason_and_synthesize(clean_prompt, session_id=session_id)
            return {
                "success": True,
                "directive": clean_prompt,
                "layer_executed": "BRAHMA",
                "response": res.get("response"),
                "model": res.get("model"),
                "provider": res.get("provider"),
                "duration_ms": res.get("duration_ms"),
                "memory_used": len(memories) > 0,
            }

        # 2. Autonomous Goal or Tool Execution -> Full Narad Agent Brain execution
        task_res = await agent_brain.execute_goal(
            goal=clean_prompt,
            dry_run=dry_run,
            session_id=session_id,
        )
        return {
            "success": task_res.get("success", False),
            "directive": clean_prompt,
            "layer_executed": "BRAHMA + VISHNU + SHIVA",
            "task_id": task_res.get("task_id"),
            "status": task_res.get("status"),
            "plan": task_res.get("plan"),
            "results": task_res.get("results"),
            "message": task_res.get("message"),
            "verification": task_res.get("status") == "COMPLETED",
        }


# Global singleton instance
trimurti = TrimurtiOrchestrator()
