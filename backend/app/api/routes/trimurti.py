"""
TRIMURTI API Router.
Exposes endpoints for the 3 intelligence layers (Brahma, Vishnu, Shiva) and Narad Orchestrator.
"""

from typing import Any, Dict, Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.trimurti import trimurti

router = APIRouter(prefix="/trimurti", tags=["Trimurti"])


class PlanRequest(BaseModel):
    goal: str = Field(..., description="High-level goal for Brahma to decompose and plan.")


class DirectiveRequest(BaseModel):
    directive: str = Field(..., description="User prompt, task goal, or command.")
    session_id: Optional[str] = Field(None, description="Optional chat session ID for context continuity.")
    dry_run: bool = Field(False, description="Simulate execution without system mutations.")
    autonomy_mode: str = Field("SUPERVISED", description="SUPERVISED | AUTONOMOUS | CONFIRM_ALL")


@router.get("/status")
def get_trimurti_status():
    """Retrieve the live health, operational state, and active layers of TRIMURTI."""
    status = trimurti.get_status()
    return status.to_dict()


@router.post("/plan")
def plan_objective(req: PlanRequest):
    """Brahma layer: Deconstruct high-level goal into structured milestones."""
    clean_goal = req.goal.strip()
    if not clean_goal:
        raise HTTPException(status_code=400, detail="Goal cannot be empty.")
    return trimurti.brahma.plan_objective(clean_goal)


@router.post("/dispatch")
async def dispatch_directive(req: DirectiveRequest):
    """NARAD Orchestrator: Route directive to Brahma, Vishnu, and Shiva."""
    clean_dir = req.directive.strip()
    if not clean_dir:
        raise HTTPException(status_code=400, detail="Directive cannot be empty.")

    result = await trimurti.handle_directive(
        prompt=clean_dir,
        session_id=req.session_id,
        autonomy_mode=req.autonomy_mode,
        dry_run=req.dry_run
    )
    return result
