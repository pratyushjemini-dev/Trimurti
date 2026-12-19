"""
NARAD FastAPI Main Application Entrypoint — Phase 2.5 Production Cloud & Local Architecture.
Prepares NARAD for standalone cloud deployment while fully preserving local Mac features.
"""

import asyncio
import logging
import os
import platform
import uuid
from pathlib import Path
from fastapi import FastAPI, Request, Response, status, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from typing import Dict, Any

from app.core.config import settings
from app.db.database import init_db, check_db_readiness, get_db_dialect
from app.core.security import SecurityMiddleware, global_exception_handler
from app.core.logging_config import StructuredLoggingMiddleware
from app.services.scheduler import scheduler_service
from app.services.chetan import chetan, register_builtin_monitors
from app.api.routes import (
    health,
    chats,
    messages,
    chat,
    knowledge,
    agent,
    tts,
    stt,
    voice,
    local_ai,
    runtime,
    memory,
    tasks,
    events,
    backup,
    trimurti,
    scheduler,
    subsystems,
)
from app.api.v1 import v1_router


logger = logging.getLogger("narad.main")
BACKEND_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIST_DIR = (BACKEND_DIR.parent / "frontend" / "dist").resolve()


_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", ""}


def _enforce_auth_configuration() -> None:
    """Refuse to start exposed without credentials (fail closed).

    Cloud mode or a non-loopback bind with no NARAD_API_KEY/NARAD_NODE_TOKEN
    would serve every route unauthenticated. ALLOW_INSECURE_NO_AUTH=True is
    the explicit local-dev override.
    """
    if getattr(settings, "ALLOW_INSECURE_NO_AUTH", False):
        return
    hosts = {str(getattr(settings, "HOST", "") or "").strip().lower(),
             str(getattr(settings, "API_HOST", "") or "").strip().lower()}
    exposed = settings.is_cloud or bool(hosts - _LOOPBACK_HOSTS)
    has_credentials = bool((getattr(settings, "NARAD_API_KEY", "") or "").strip()
                           or (getattr(settings, "NARAD_NODE_TOKEN", "") or "").strip())
    if exposed and not has_credentials:
        raise RuntimeError(
            "Refusing to start: cloud mode or non-loopback bind without "
            "NARAD_API_KEY/NARAD_NODE_TOKEN would expose all routes "
            "unauthenticated. Set a credential, bind to 127.0.0.1, or set "
            "ALLOW_INSECURE_NO_AUTH=True for local development only.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    _enforce_auth_configuration()
    init_db()
    scheduler_enabled = getattr(settings, "SUBSYSTEM_SCHEDULER_ENABLED", True)
    poll_stop_event = asyncio.Event()
    poll_task = None
    if scheduler_enabled:
        scheduler_service.start()
        register_builtin_monitors()
        chetan.start()

        async def _scheduler_poll_loop():
            while not poll_stop_event.is_set():
                try:
                    await scheduler_service.poll_due_tasks()
                except Exception:
                    logger.exception("Scheduler poll iteration failed")
                try:
                    await asyncio.wait_for(poll_stop_event.wait(),
                                           timeout=scheduler_service.poll_interval)
                except asyncio.TimeoutError:
                    pass

        poll_task = asyncio.create_task(_scheduler_poll_loop())
    try:
        yield
    finally:
        poll_stop_event.set()
        if poll_task is not None:
            poll_task.cancel()
            try:
                await poll_task
            except asyncio.CancelledError:
                pass
        await chetan.stop()
        scheduler_service.stop()


app = FastAPI(
    title="NARAD API",
    description="Neural Assistant for Rizz & Absolute Destruction — TRIMURTI AI Ecosystem",
    version=settings.APP_VERSION,
    lifespan=lifespan
)

# 1. Custom Global & Validation Exception Handlers for safe client responses
app.add_exception_handler(Exception, global_exception_handler)

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    req_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:12]}"
    if request.url.path.startswith("/api/v1"):
        first_err = exc.errors()[0] if exc.errors() else {}
        loc = " -> ".join(str(l) for l in first_err.get("loc", []))
        msg = f"Validation failed at '{loc}': {first_err.get('msg', 'Invalid input')}"
        status_422 = getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422)
        return JSONResponse(
            status_code=status_422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": msg,
                    "request_id": req_id,
                    "task_id": None,
                    "retryable": False,
                    "provider": None,
                }
            },
        )
    from fastapi.exception_handlers import request_validation_exception_handler
    return await request_validation_exception_handler(request, exc)

# 2. Production Security & Observability Middlewares
app.add_middleware(StructuredLoggingMiddleware)
app.add_middleware(SecurityMiddleware)

# 3. CORS Configuration
# Least-privilege CORS: explicit origins (never "*"), only the methods and
# headers the frontend actually uses. allow_credentials stays True because
# origins are an explicit allowlist, not a wildcard.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o for o in settings.CORS_ORIGINS if o != "*"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Narad-Key", "X-Node-Token", "X-Request-ID"],
)

# 4. Register Subsystem API Routers (Internal / Phase 2 HUD)
app.include_router(health.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(chats.router, prefix="/api")
app.include_router(messages.router, prefix="/api")
app.include_router(knowledge.router, prefix="/api")
app.include_router(agent.router, prefix="/api")
if getattr(settings, "SUBSYSTEM_VOICE_ENABLED", True):
    app.include_router(tts.router, prefix="/api")
    app.include_router(stt.router, prefix="/api")
    app.include_router(voice.router, prefix="/api")
if getattr(settings, "SUBSYSTEM_LOCAL_AI_ENABLED", True):
    app.include_router(local_ai.router, prefix="/api")
app.include_router(runtime.router, prefix="/api")
app.include_router(memory.router, prefix="/api")
app.include_router(tasks.router, prefix="/api")
app.include_router(events.router, prefix="/api")
app.include_router(backup.router, prefix="/api")
app.include_router(trimurti.router, prefix="/api")
app.include_router(scheduler.router, prefix="/api")
app.include_router(subsystems.router, prefix="/api")

# 5. Register Mobile-Facing Version 1 API
app.include_router(v1_router, prefix="/api/v1")


# 6. Cloud Platform Health, Readiness, and Version Probes
@app.get("/health", tags=["Cloud Probe"])
def root_health():
    """Root health probe for cloud platform load balancers (Render, Fly.io, Railway, Kubernetes)."""
    ok, db_status = check_db_readiness()
    return {
        "status": "online" if ok else "degraded",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "database": db_status,
        "dialect": get_db_dialect(),
    }


@app.get("/ready", tags=["Cloud Probe"])
@app.get("/api/ready", tags=["Cloud Probe"])
def readiness_probe(response: Response) -> Dict[str, Any]:
    """Readiness probe verifying database connectivity and core model routing readiness."""
    db_ok, db_status = check_db_readiness()
    if not db_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {
            "status": "not_ready",
            "ready": False,
            "database": db_status,
            "detail": "Database is unreachable",
        }
    return {
        "status": "ready",
        "ready": True,
        "app": settings.APP_NAME,
        "database": db_status,
        "dialect": get_db_dialect(),
        "environment": settings.APP_ENV,
        "runtime_mode": settings.NARAD_RUNTIME_MODE,
    }


@app.get("/version", tags=["Cloud Probe"])
@app.get("/api/version", tags=["Cloud Probe"])
def version_probe():
    """Version metadata endpoint."""
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "phase": "4.0 TRIMURTI Personal AI OS",
        "environment": settings.APP_ENV,
        "runtime_mode": settings.NARAD_RUNTIME_MODE,
        "database_dialect": get_db_dialect(),
    }


# 7. Production Frontend Command Center & PWA Serving
@app.get("/", include_in_schema=False)
async def root_index():
    index_file = FRONTEND_DIST_DIR / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "online",
        "role": "CENTRAL_BRAIN" if platform.system() == "Windows" else "CONTROLLER_NODE",
        "documentation": "/docs",
        "health": "/health",
        "ready": "/ready",
        "trimurti": "/api/trimurti/status",
    }


if FRONTEND_DIST_DIR.is_dir():
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend_assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_frontend_spa(full_path: str):
        # Exclude reserved API, docs, and probe paths
        if (
            full_path.startswith("api")
            or full_path.startswith("docs")
            or full_path.startswith("redoc")
            or full_path in ("health", "ready", "version", "openapi.json")
        ):
            raise HTTPException(status_code=404, detail="Endpoint not found")

        # Path-traversal guard: resolved target must stay inside dist/
        target_file = (FRONTEND_DIST_DIR / full_path).resolve()
        if target_file.is_relative_to(FRONTEND_DIST_DIR) and target_file.is_file():
            return FileResponse(target_file)

        index_file = FRONTEND_DIST_DIR / "index.html"
        if index_file.is_file():
            return FileResponse(index_file)

        raise HTTPException(status_code=404, detail="Frontend file not found")
