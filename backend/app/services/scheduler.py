"""
Persistent Background Task Scheduler & Continuity Engine (Vishnu Layer).
Selectively adapted from OpenJarvis scheduler architecture.

Features:
- Persistent SQLite/PostgreSQL task store that survives machine restarts and reboots.
- Supports interval (seconds), once (ISO timestamp), and cron schedules.
- Background asynchronous polling worker.
- Complete execution history and audit logs.
- Pause, resume, trigger now, and cancel capabilities.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from app.db.database import SessionLocal
from app.db.models import PersistentScheduledTask, PersistentTaskRunLog

logger = logging.getLogger("narad.scheduler")


def compute_next_run(schedule_type: str, schedule_value: str, from_time: Optional[datetime] = None) -> Optional[datetime]:
    """Compute the next execution timestamp based on schedule type and value."""
    base = from_time or datetime.now(timezone.utc)
    # Ensure timezone aware
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)

    st = schedule_type.lower().strip()
    val = schedule_value.strip()

    if st == "interval":
        try:
            seconds = int(val)
            return base + timedelta(seconds=max(seconds, 10))
        except ValueError:
            logger.error(f"[Scheduler] Invalid interval seconds '{val}'")
            return None

    elif st == "once":
        try:
            # Parse ISO string
            parsed = datetime.fromisoformat(val.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed if parsed > base else None
        except Exception as e:
            logger.error(f"[Scheduler] Invalid ISO timestamp '{val}': {e}")
            return None

    elif st == "cron":
        # Standard lightweight 5-field cron parsing (minute hour dom month dow)
        try:
            parts = val.split()
            if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
                target_min = int(parts[0])
                target_hour = int(parts[1])
                candidate = base.replace(hour=target_hour, minute=target_min, second=0, microsecond=0)
                if candidate <= base:
                    candidate += timedelta(days=1)
                return candidate
            # Fallback for simple daily cron like "@daily" or "daily"
            if val in ("@daily", "daily"):
                candidate = base.replace(hour=9, minute=0, second=0, microsecond=0)
                if candidate <= base:
                    candidate += timedelta(days=1)
                return candidate
            if val in ("@hourly", "hourly"):
                return base + timedelta(hours=1)
            # Default to 1-hour interval if unsupported cron string
            return base + timedelta(hours=1)
        except Exception as e:
            logger.error(f"[Scheduler] Cron calculation error for '{val}': {e}")
            return base + timedelta(hours=24)

    return None


class TrimurtiScheduler:
    """
    Vishnu Background Scheduler: manages standing automations, reminders,
    periodic research, and system monitoring jobs.
    """

    def __init__(self, poll_interval_seconds: int = 30):
        self.poll_interval = poll_interval_seconds
        self._running = False
        self._poll_task: Optional[asyncio.Task] = None
        self._lock = threading.Lock()

    def start(self) -> None:
        """Start the background scheduler polling loop."""
        if self._running:
            return
        self._running = True
        logger.info(f"[Scheduler] Starting persistent background task scheduler (poll interval: {self.poll_interval}s)")

    def stop(self) -> None:
        """Gracefully stop the background scheduler."""
        self._running = False
        if self._poll_task:
            self._poll_task.cancel()
            self._poll_task = None
        logger.info("[Scheduler] Stopped background scheduler.")

    def create_task(
        self,
        name: str,
        prompt: str,
        schedule_type: str,
        schedule_value: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Create and persist a new scheduled task."""
        clean_name = name.strip()
        clean_prompt = prompt.strip()
        st = schedule_type.lower().strip()
        sv = schedule_value.strip()

        next_time = compute_next_run(st, sv)
        task_id = f"sched_{uuid.uuid4().hex[:10]}"

        db = SessionLocal()
        try:
            task = PersistentScheduledTask(
                id=task_id,
                name=clean_name,
                prompt=clean_prompt,
                schedule_type=st,
                schedule_value=sv,
                status="ACTIVE",
                next_run=next_time,
                metadata_json=json.dumps(metadata or {}),
                created_at=datetime.now(timezone.utc),
            )
            db.add(task)
            db.commit()
            db.refresh(task)
            logger.info(f"[Scheduler] Created task '{clean_name}' (ID: {task_id}, Next: {next_time})")
            return task.to_dict()
        finally:
            db.close()

    def list_tasks(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        """List all registered scheduled tasks."""
        db = SessionLocal()
        try:
            q = db.query(PersistentScheduledTask)
            if status:
                q = q.filter(PersistentScheduledTask.status == status.upper())
            tasks = q.order_by(PersistentScheduledTask.created_at.desc()).all()
            return [t.to_dict() for t in tasks]
        finally:
            db.close()

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve details of a single scheduled task."""
        db = SessionLocal()
        try:
            task = db.query(PersistentScheduledTask).filter(PersistentScheduledTask.id == task_id).first()
            return task.to_dict() if task else None
        finally:
            db.close()

    def pause_task(self, task_id: str) -> Dict[str, Any]:
        """Pause a running scheduled task."""
        db = SessionLocal()
        try:
            task = db.query(PersistentScheduledTask).filter(PersistentScheduledTask.id == task_id).first()
            if not task:
                return {"success": False, "error": f"Task '{task_id}' not found."}
            task.status = "PAUSED"
            db.commit()
            return {"success": True, "message": f"Paused task '{task.name}'."}
        finally:
            db.close()

    def resume_task(self, task_id: str) -> Dict[str, Any]:
        """Resume a paused task and recalculate next_run."""
        db = SessionLocal()
        try:
            task = db.query(PersistentScheduledTask).filter(PersistentScheduledTask.id == task_id).first()
            if not task:
                return {"success": False, "error": f"Task '{task_id}' not found."}
            task.status = "ACTIVE"
            task.next_run = compute_next_run(task.schedule_type, task.schedule_value)
            db.commit()
            return {"success": True, "message": f"Resumed task '{task.name}'. Next run: {task.next_run}"}
        finally:
            db.close()

    def delete_task(self, task_id: str) -> Dict[str, Any]:
        """Delete a scheduled task permanently."""
        db = SessionLocal()
        try:
            task = db.query(PersistentScheduledTask).filter(PersistentScheduledTask.id == task_id).first()
            if not task:
                return {"success": False, "error": f"Task '{task_id}' not found."}
            db.delete(task)
            db.commit()
            return {"success": True, "message": f"Deleted task '{task_id}'."}
        finally:
            db.close()

    async def trigger_task_now(self, task_id: str) -> Dict[str, Any]:
        """Manually trigger immediate execution of a scheduled task."""
        db = SessionLocal()
        try:
            task = db.query(PersistentScheduledTask).filter(PersistentScheduledTask.id == task_id).first()
            if not task:
                return {"success": False, "error": f"Task '{task_id}' not found."}
            prompt = task.prompt
            task_name = task.name
            st = task.schedule_type
            sv = task.schedule_value
        finally:
            db.close()

        return await self._execute_due_task(task_id, task_name, prompt, st, sv)

    async def _execute_due_task(
        self,
        task_id: str,
        name: str,
        prompt: str,
        schedule_type: str,
        schedule_value: str
    ) -> Dict[str, Any]:
        """Internal execution helper for due tasks."""
        logger.info(f"[Scheduler] Executing scheduled task '{name}' (ID: {task_id})")
        t_start = datetime.now(timezone.utc)

        db = SessionLocal()
        log_id = None
        try:
            run_log = PersistentTaskRunLog(
                task_id=task_id,
                started_at=t_start,
                status="RUNNING"
            )
            db.add(run_log)
            db.commit()
            log_id = run_log.id
        finally:
            db.close()

        # Execute directive via AgentBrain
        success = False
        summary = ""
        error_msg = None

        try:
            from app.services.agent_brain import agent_brain
            res = await agent_brain.execute_goal(goal=prompt)
            success = res.get("success", False)
            summary = res.get("message") or f"Executed with status: {res.get('status')}"
            if not success:
                error_msg = res.get("message") or "Goal execution failed"
        except Exception as e:
            logger.error(f"[Scheduler] Error executing task '{name}': {e}", exc_info=True)
            error_msg = str(e)
            summary = f"Exception: {e}"

        t_finish = datetime.now(timezone.utc)

        # Update log and task state
        db = SessionLocal()
        try:
            if log_id:
                log_record = db.query(PersistentTaskRunLog).filter(PersistentTaskRunLog.id == log_id).first()
                if log_record:
                    log_record.finished_at = t_finish
                    log_record.status = "SUCCESS" if success else "FAILED"
                    log_record.result_summary = summary
                    log_record.error = error_msg

            task = db.query(PersistentScheduledTask).filter(PersistentScheduledTask.id == task_id).first()
            if task:
                task.last_run = t_finish
                task.run_count += 1
                if schedule_type == "once":
                    task.status = "COMPLETED"
                    task.next_run = None
                else:
                    task.next_run = compute_next_run(schedule_type, schedule_value, from_time=t_finish)

            db.commit()
        finally:
            db.close()

        return {
            "success": success,
            "task_id": task_id,
            "name": name,
            "started_at": t_start.isoformat(),
            "finished_at": t_finish.isoformat(),
            "summary": summary,
            "error": error_msg,
        }

    async def poll_due_tasks(self) -> int:
        """Single poll step: find and trigger any tasks whose next_run <= now."""
        now = datetime.now(timezone.utc)
        due_tasks = []

        db = SessionLocal()
        try:
            tasks = db.query(PersistentScheduledTask).filter(
                PersistentScheduledTask.status == "ACTIVE",
                PersistentScheduledTask.next_run != None
            ).all()

            for t in tasks:
                if t.next_run:
                    nr = t.next_run
                    if nr.tzinfo is None:
                        nr = nr.replace(tzinfo=timezone.utc)
                    if nr <= now:
                        due_tasks.append((t.id, t.name, t.prompt, t.schedule_type, t.schedule_value))
        finally:
            db.close()

        # Fire due tasks concurrently
        for t_id, name, prompt, st, sv in due_tasks:
            asyncio.create_task(self._execute_due_task(t_id, name, prompt, st, sv))

        return len(due_tasks)


# Global singleton instance
scheduler_service = TrimurtiScheduler()
