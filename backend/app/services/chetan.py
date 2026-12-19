"""CHETAN — proactive intelligence: monitor registry over existing
scheduler_service / event_system / task_engine.

Monitors are in-process callables run on an interval by an asyncio
loop (start()/stop()) or on demand (run_monitor/run_due). Every run is
recorded in history and emitted to the event system. A failing check
is recorded as an error run — never reported as success.
"""
from __future__ import annotations
import asyncio, inspect, logging, math, threading, time, uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger("trimurti.chetan")

@dataclass
class Monitor:
    id: str
    name: str
    check: Callable[[], Any]
    interval_seconds: float = 300.0
    timeout_seconds: float = 30.0
    enabled: bool = True
    last_run_at: Optional[float] = None
    next_run_at: float = field(default_factory=time.time)
    run_count: int = 0
    failure_count: int = 0
    last_result: Any = None
    last_error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "name": self.name, "interval_seconds": self.interval_seconds,
                "enabled": self.enabled, "timeout_seconds": self.timeout_seconds,
                "last_run_at": self.last_run_at,
                "next_run_at": self.next_run_at, "run_count": self.run_count,
                "failure_count": self.failure_count, "last_result": self.last_result,
                "last_error": self.last_error}

class Chetan:
    def __init__(self, history_limit: int = 200):
        if not isinstance(history_limit, int) or isinstance(history_limit, bool) or history_limit < 1:
            raise ValueError("history_limit must be an integer >= 1")
        self._monitors: Dict[str, Monitor] = {}
        self._history: List[Dict[str, Any]] = []
        self._history_limit = history_limit
        self._lock = threading.Lock()
        self._task: Optional[asyncio.Task] = None
        self._stop = asyncio.Event()

    # -- registry -----------------------------------------------------
    def register(self, name: str, check: Callable[[], Any],
                 interval_seconds: float = 300.0, enabled: bool = True,
                 timeout_seconds: float = 30.0) -> Monitor:
        if not name.strip() or not callable(check):
            raise ValueError("monitor requires a name and a callable check")
        if not math.isfinite(interval_seconds) or interval_seconds < 1:
            raise ValueError("interval_seconds must be finite and >= 1")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and > 0")
        m = Monitor(id=uuid.uuid4().hex[:12], name=name.strip(), check=check,
                    interval_seconds=float(interval_seconds),
                    timeout_seconds=float(timeout_seconds), enabled=enabled)
        with self._lock:
            self._monitors[m.id] = m
        return m

    def unregister(self, monitor_id: str) -> bool:
        with self._lock:
            return self._monitors.pop(monitor_id, None) is not None

    def set_enabled(self, monitor_id: str, enabled: bool) -> Monitor:
        m = self._get(monitor_id); m.enabled = enabled
        if enabled: m.next_run_at = time.time()
        return m

    def _get(self, monitor_id: str) -> Monitor:
        m = self._monitors.get(monitor_id)
        if m is None: raise KeyError(f"unknown monitor: {monitor_id}")
        return m

    def list_monitors(self) -> List[Dict[str, Any]]:
        return [m.to_dict() for m in self._monitors.values()]

    def history(self, monitor_id: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        rows = [h for h in self._history if monitor_id is None or h["monitor_id"] == monitor_id]
        return rows[-max(1, limit):][::-1]

    # -- execution ----------------------------------------------------
    async def run_monitor(self, monitor_id: str) -> Dict[str, Any]:
        m = self._get(monitor_id)
        started = time.time()
        record: Dict[str, Any] = {"monitor_id": m.id, "name": m.name, "started_at": started}
        try:
            async def _run():
                if inspect.iscoroutinefunction(m.check):
                    return await m.check()
                result = await asyncio.to_thread(m.check)
                if inspect.isawaitable(result):
                    return await result
                return result
            result = await asyncio.wait_for(_run(), timeout=m.timeout_seconds)
            record.update(status="ok", result=result, error=None)
            m.last_result, m.last_error = result, None
        except asyncio.TimeoutError:
            record.update(status="error", result=None,
                          error=f"TimeoutError: check exceeded {m.timeout_seconds}s")
            m.last_error = record["error"]; m.failure_count += 1
        except Exception as e:  # recorded honestly, not swallowed as success
            record.update(status="error", result=None, error=f"{type(e).__name__}: {e}")
            m.last_error = record["error"]; m.failure_count += 1
        record["duration_s"] = round(time.time() - started, 4)
        m.last_run_at = started; m.run_count += 1
        m.next_run_at = started + m.interval_seconds
        with self._lock:
            self._history.append(record)
            del self._history[:-self._history_limit]
        self._emit(record)
        return record

    async def run_due(self, now: Optional[float] = None) -> List[Dict[str, Any]]:
        now = now or time.time()
        due = [m.id for m in list(self._monitors.values()) if m.enabled and m.next_run_at <= now]
        out = []
        for mid in due:
            try:
                out.append(await self.run_monitor(mid))
            except KeyError:
                continue  # unregistered between snapshot and run
            except Exception:
                logger.exception("chetan monitor %s crashed outside run_monitor", mid)
        return out

    @staticmethod
    def _emit(record: Dict[str, Any]) -> None:
        try:
            from app.services.event_system import event_system
            event_system.emit_event(
                "CHETAN_MONITOR_" + ("OK" if record["status"] == "ok" else "ERROR"),
                f"Monitor {record['name']}: {record['status']}",
                str(record.get("error") or record.get("result") or "")[:500],
                priority="normal" if record["status"] == "ok" else "high",
                metadata={"monitor_id": record["monitor_id"]})
        except Exception:
            pass  # event bus unavailable must not break monitoring

    # -- background loop ----------------------------------------------
    async def _loop(self, tick: float = 5.0) -> None:
        while not self._stop.is_set():
            try:
                await self.run_due()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("chetan background loop error; continuing")
            try: await asyncio.wait_for(self._stop.wait(), timeout=tick)
            except asyncio.TimeoutError: pass

    def start(self) -> bool:
        if self._task and not self._task.done():
            return False
        self._stop = asyncio.Event()
        self._task = asyncio.create_task(self._loop())
        return True

    async def stop(self) -> None:
        self._stop.set()
        task, self._task = self._task, None
        if task and task.get_loop() is not asyncio.get_running_loop():
            # Started under a previous event loop (e.g. tests): cancel thread-safely.
            try:
                task.get_loop().call_soon_threadsafe(task.cancel)
            except RuntimeError:
                pass
            task = None
        if task:
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=5)
            except asyncio.TimeoutError:
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass
            except asyncio.CancelledError:
                task.cancel()
                raise

    def status(self) -> Dict[str, Any]:
        glue: Dict[str, Any] = {}
        for label, mod, attr in (("scheduler", "app.services.scheduler", "scheduler_service"),
                                 ("event_system", "app.services.event_system", "event_system"),
                                 ("task_engine", "app.services.task_engine", None)):
            try:
                m = __import__(mod, fromlist=["x"])
                glue[label] = "available" if (attr is None or hasattr(m, attr)) else "missing-attr"
            except Exception as e:
                glue[label] = f"unavailable: {type(e).__name__}"
        return {"monitors": len(self._monitors),
                "enabled": sum(1 for m in self._monitors.values() if m.enabled),
                "background_loop_running": bool(self._task and not self._task.done()),
                "history_entries": len(self._history), "glue": glue}

chetan = Chetan()

def register_builtin_monitors() -> List[Monitor]:
    """Real checks: scheduler liveness + provider config presence (no network)."""
    def scheduler_check():
        from app.services.scheduler import scheduler_service
        return {"scheduler_running": bool(getattr(scheduler_service, "_running", False)),
                "poll_interval": scheduler_service.poll_interval}
    def provider_config_check():
        from app.core.config import settings
        keys = ["GROQ_API_KEY", "NVIDIA_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY",
                "OPENAI_API_KEY", "ANTHROPIC_API_KEY"]
        return {"configured_providers": [k for k in keys if getattr(settings, k, "")]}
    existing = {m["name"] for m in chetan.list_monitors()}
    out = []
    if "scheduler-liveness" not in existing:
        out.append(chetan.register("scheduler-liveness", scheduler_check, 120))
    if "provider-config" not in existing:
        out.append(chetan.register("provider-config", provider_config_check, 600))
    return out
