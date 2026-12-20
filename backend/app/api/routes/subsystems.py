"""TRIMURTI subsystem routes: CHETAN, SUTRA, KOSHA, BHUVANADRISHTI,
SMRITI knowledge graph, and an honest 10-subsystem status report."""
from __future__ import annotations
import base64, importlib.util
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.bhuvanadrishti import BhuvanaError, bhuvanadrishti
from app.services.chetan import chetan, register_builtin_monitors
from app.services.knowledge_graph import knowledge_graph
from app.services.kosha import KoshaError, kosha_vault
from app.services.sutra import register_builtin_plugins, sutra

router = APIRouter(prefix="/subsystems", tags=["TRIMURTI Subsystems"])

try:
    register_builtin_monitors()
    register_builtin_plugins()
except Exception:
    pass  # status endpoint reports real state; import must not crash app

# ---------------------------------------------------------------- status
def _spec(mod: str) -> bool:
    try: return importlib.util.find_spec(mod) is not None
    except Exception: return False

def _provider_configured() -> bool:
    try:
        from app.core.config import settings
        return any(getattr(settings, k, "") for k in
                   ("GROQ_API_KEY", "NVIDIA_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY",
                    "OPENAI_API_KEY", "ANTHROPIC_API_KEY"))
    except Exception:
        return False

@router.get("/status")
def subsystems_status() -> Dict[str, Any]:
    """Classify each subsystem from real import/config checks — no hardcoded green."""
    provider = _provider_configured()
    def entry(name, ok, detail, partial_if=None):
        if not ok: state = "blocked"
        elif partial_if: state = "partial"
        else: state = "operational"
        return {"name": name, "status": state, "detail": detail}
    subs = [
        entry("NARAD", _spec("app.core.narad"),
              "orchestrator importable" + ("" if provider else "; no cloud provider key configured (local only)"),
              partial_if=not provider),
        entry("MANTHAN", _spec("app.services.manthan"),
              "reasoning module importable" + ("" if provider else "; needs a configured provider for LLM reasoning"),
              partial_if=not provider),
        entry("SMRITI", _spec("app.services.smriti"),
              f"memory + knowledge graph ({knowledge_graph.stats()['entities']} entities, "
              f"{knowledge_graph.stats()['relations']} relations)"),
        entry("KRIYA", _spec("app.services.kriya"), "tool dispatcher package importable"),
        entry("TRINETRA", _spec("app.services.trinetra"),
              "vision module importable; screen capture is host-OS dependent and vision needs a configured provider",
              partial_if=True),
        entry("VAANI", _spec("app.services.stt") and _spec("app.services.tts"),
              "STT/TTS modules importable; local voice models are optional downloads, browser speech is the fallback",
              partial_if=True),
        entry("CHETAN", True,
              "background monitor loop running" if chetan.status()["background_loop_running"]
              else "monitor registry ready; background loop not running",
              partial_if=not chetan.status()["background_loop_running"]),
        entry("SUTRA", True,
              f"plugin registry ready ({sutra.status()['tools']} tools, "
              f"{sutra.status()['pending_approvals']} pending approvals)"),
        entry("KOSHA", True, kosha_vault.status()["encryption_note"],
              partial_if=not kosha_vault.encrypted),
        entry("BHUVANADRISHTI", True,
              "Open-Meteo (free, no key); network-dependent, errors honestly when offline",
              partial_if=True),
    ]
    return {"subsystems": subs,
            "summary": {s: sum(1 for x in subs if x["status"] == s)
                        for s in ("operational", "partial", "blocked")}}

# ---------------------------------------------------------------- CHETAN
class MonitorIn(BaseModel):
    name: str
    interval_seconds: float = 300.0
    enabled: bool = True

@router.get("/chetan/monitors")
def chetan_monitors():
    return {"monitors": chetan.list_monitors(), "status": chetan.status()}

@router.post("/chetan/monitors/{monitor_id}/run")
async def chetan_run(monitor_id: str):
    try: return await chetan.run_monitor(monitor_id)
    except KeyError as e: raise HTTPException(404, str(e)) from None

@router.post("/chetan/monitors/{monitor_id}/enable")
def chetan_enable(monitor_id: str, enabled: bool = Query(True)):
    try: return chetan.set_enabled(monitor_id, enabled).to_dict()
    except KeyError as e: raise HTTPException(404, str(e)) from None

@router.post("/chetan/run-due")
async def chetan_run_due():
    return {"ran": await chetan.run_due()}

@router.get("/chetan/history")
def chetan_history(monitor_id: Optional[str] = None, limit: int = 50):
    return {"history": chetan.history(monitor_id, limit)}

# ---------------------------------------------------------------- SUTRA
@router.get("/sutra/plugins")
def sutra_plugins():
    return {"plugins": sutra.list_plugins(), "status": sutra.status()}

@router.post("/sutra/plugins/{name}/enable")
def sutra_enable(name: str, enabled: bool = Query(True)):
    try: return sutra.set_enabled(name, enabled)
    except KeyError as e: raise HTTPException(404, str(e)) from None

@router.get("/sutra/tools")
def sutra_tools():
    return {"tools": sutra.list_tools()}

@router.post("/sutra/jsonrpc")
async def sutra_jsonrpc(payload: Dict[str, Any]):
    return await sutra.jsonrpc(payload)

@router.post("/sutra/approvals/{approval_id}/approve")
def sutra_approve(approval_id: str):
    """Approve a pending level>=2 tool call (inherits app auth middleware)."""
    try:
        return sutra.approve(approval_id)
    except KeyError:
        raise HTTPException(404, "unknown or expired approval") from None

# ---------------------------------------------------------------- KOSHA
class KoshaPut(BaseModel):
    name: str = Field(max_length=1024)
    # ~25MB binary as base64 is ~34M chars; cap before decoding.
    content_base64: Optional[str] = Field(default=None, max_length=36_000_000)
    content_text: Optional[str] = Field(default=None, max_length=25_000_000)

@router.get("/kosha")
def kosha_list():
    return {"files": kosha_vault.list(), "status": kosha_vault.status()}

@router.post("/kosha")
def kosha_put(body: KoshaPut):
    if body.content_base64 is not None:
        try: data = base64.b64decode(body.content_base64, validate=True)
        except Exception: raise HTTPException(422, "content_base64 is not valid base64") from None
    elif body.content_text is not None:
        data = body.content_text.encode()
    else:
        raise HTTPException(422, "provide content_base64 or content_text")
    try: return kosha_vault.put(body.name, data)
    except KoshaError as e: raise HTTPException(400, str(e)) from None

@router.get("/kosha/{name:path}")
def kosha_get(name: str):
    try: data = kosha_vault.get(name)
    except KoshaError as e:
        raise HTTPException(404 if str(e) == "not found" else 400, str(e)) from None
    return {"name": name, "size": len(data),
            "content_base64": base64.b64encode(data).decode()}

@router.delete("/kosha/{name:path}")
def kosha_delete(name: str):
    try: deleted = kosha_vault.delete(name)
    except KoshaError as e: raise HTTPException(400, str(e)) from None
    if not deleted: raise HTTPException(404, "not found")
    return {"deleted": name}

# --------------------------------------------------------- BHUVANADRISHTI
@router.get("/bhuvanadrishti/weather")
def bhuvana_weather(latitude: float, longitude: float):
    try: return bhuvanadrishti.weather(latitude, longitude)
    except BhuvanaError as e: raise HTTPException(502, str(e)) from None

@router.get("/bhuvanadrishti/geocode")
def bhuvana_geocode(name: str, count: int = 5):
    try: return bhuvanadrishti.geocode(name, count)
    except BhuvanaError as e: raise HTTPException(502, str(e)) from None

@router.get("/bhuvanadrishti/place")
def bhuvana_place(name: str):
    try: return bhuvanadrishti.weather_for_place(name)
    except BhuvanaError as e: raise HTTPException(502, str(e)) from None

# ------------------------------------------------------- SMRITI graph
class EntityIn(BaseModel):
    name: str
    kind: str = "entity"
    properties: Dict[str, Any] = Field(default_factory=dict)

class RelationIn(BaseModel):
    source: str
    relation: str
    target: str

@router.post("/smriti/graph/entities")
def graph_add_entity(body: EntityIn):
    try: return knowledge_graph.add_entity(body.name, body.kind, body.properties)
    except ValueError as e: raise HTTPException(422, str(e)) from None

@router.post("/smriti/graph/relations")
def graph_add_relation(body: RelationIn):
    try: return knowledge_graph.add_relation(body.source, body.relation, body.target)
    except ValueError as e: raise HTTPException(422, str(e)) from None

@router.get("/smriti/graph/query")
def graph_query(name: str):
    return knowledge_graph.query(name)

@router.get("/smriti/graph/traverse")
def graph_traverse(start: str, max_depth: int = 3):
    return knowledge_graph.traverse(start, max_depth)

@router.get("/smriti/graph/stats")
def graph_stats():
    return knowledge_graph.stats()
