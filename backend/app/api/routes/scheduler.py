"""
Scheduler API Routes — Background Task Lifecycle Management.
"""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.scheduler import scheduler_service

router = APIRouter(prefix="/scheduler", tags=["Scheduler"])


class CreateScheduleRequest(BaseModel):
    name: str = Field(..., description="Human-readable title for the task (e.g. 'Morning System Check')")
    prompt: str = Field(..., description="Directive or goal for TRIMURTI to execute.")
    schedule_type: str = Field("interval", description="'interval' | 'cron' | 'once'")
    schedule_value: str = Field("3600", description="Seconds integer, cron string ('0 9 * * *'), or ISO timestamp.")
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict)


@router.get("/tasks", response_model=List[Dict[str, Any]])
def list_scheduled_tasks(status: Optional[str] = Query(None, description="Optional filter by status (ACTIVE, PAUSED, COMPLETED)")):
    """List all persistent background tasks."""
    return scheduler_service.list_tasks(status=status)


@router.post("/tasks")
def create_scheduled_task(req: CreateScheduleRequest):
    """Create a persistent scheduled task that survives system reboots."""
    if not req.name.strip():
        raise HTTPException(status_code=400, detail="Task name cannot be empty.")
    if not req.prompt.strip():
        raise HTTPException(status_code=400, detail="Task prompt cannot be empty.")

    task = scheduler_service.create_task(
        name=req.name,
        prompt=req.prompt,
        schedule_type=req.schedule_type,
        schedule_value=req.schedule_value,
        metadata=req.metadata,
    )
    return task


@router.get("/tasks/{task_id}")
def get_scheduled_task(task_id: str):
    """Get details of a single scheduled task."""
    task = scheduler_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Scheduled task '{task_id}' not found.")
    return task


@router.post("/tasks/{task_id}/pause")
def pause_scheduled_task(task_id: str):
    """Pause an active scheduled task."""
    res = scheduler_service.pause_task(task_id)
    if not res.get("success"):
        raise HTTPException(status_code=404, detail=res.get("error"))
    return res


@router.post("/tasks/{task_id}/resume")
def resume_scheduled_task(task_id: str):
    """Resume a paused scheduled task."""
    res = scheduler_service.resume_task(task_id)
    if not res.get("success"):
        raise HTTPException(status_code=404, detail=res.get("error"))
    return res


@router.post("/tasks/{task_id}/trigger")
async def trigger_scheduled_task_now(task_id: str):
    """Manually trigger immediate execution of a scheduled task."""
    res = await scheduler_service.trigger_task_now(task_id)
    if not res.get("success") and "not found" in str(res.get("error", "")):
        raise HTTPException(status_code=404, detail=res.get("error"))
    return res


@router.delete("/tasks/{task_id}")
def delete_scheduled_task(task_id: str):
    """Permanently delete a scheduled task."""
    res = scheduler_service.delete_task(task_id)
    if not res.get("success"):
        raise HTTPException(status_code=404, detail=res.get("error"))
    return res
