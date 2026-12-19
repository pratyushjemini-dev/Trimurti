"""Tests for CHETAN, SUTRA, KOSHA, BHUVANADRISHTI, SMRITI knowledge graph."""
import asyncio, hashlib, os, stat

import pytest

from app.services.bhuvanadrishti import BhuvanaError, Bhuvanadrishti, validate_coordinates
from app.services.chetan import Chetan
from app.services.knowledge_graph import KnowledgeGraph
from app.services.kosha import KoshaError, KoshaVault
from app.services.sutra import Sutra, SutraError, validate_manifest

# ------------------------------------------------------------------ KOSHA
def test_kosha_roundtrip_hash_and_permissions(tmp_path):
    v = KoshaVault(root=tmp_path / "vault")
    meta = v.put("notes/hello.txt", b"namaste")
    assert meta["sha256"] == hashlib.sha256(b"namaste").hexdigest()
    assert meta["size"] == 7 and meta["encrypted"] is False  # honest: no Fernet key in test env
    assert v.get("notes/hello.txt") == b"namaste"
    assert [f["name"] for f in v.list()] == ["notes/hello.txt"]
    mode = stat.S_IMODE(os.stat(tmp_path / "vault" / "notes" / "hello.txt").st_mode)
    assert mode == 0o600
    assert v.delete("notes/hello.txt") is True
    with pytest.raises(KoshaError):
        v.get("notes/hello.txt")

@pytest.mark.parametrize("evil", ["../escape.txt", "../../etc/passwd", "/etc/passwd", "a/../../escape.txt"])
def test_kosha_traversal_blocked(tmp_path, evil):
    v = KoshaVault(root=tmp_path / "vault")
    with pytest.raises(KoshaError):
        v.put(evil, b"x")
    with pytest.raises(KoshaError):
        v.get(evil)
    assert not (tmp_path / "escape.txt").exists()

def test_kosha_size_limit_and_integrity(tmp_path):
    v = KoshaVault(root=tmp_path / "vault", max_bytes=4)
    with pytest.raises(KoshaError):
        v.put("big.bin", b"12345")
    v.put("ok.bin", b"1234")
    (tmp_path / "vault" / "ok.bin").write_bytes(b"tampered!")
    with pytest.raises(KoshaError, match="integrity"):
        v.get("ok.bin")

# ------------------------------------------------------------------ SUTRA
def _sutra_with_echo():
    s = Sutra()
    s.register_plugin(
        {"name": "demo", "version": "1.0.0", "description": "demo",
         "tools": [{"name": "echo", "description": "echo text",
                    "input_schema": {"type": "object", "properties": {"text": {"type": "string"}}}}]},
        {"echo": lambda text: {"echoed": text}})
    return s

def test_sutra_manifest_validation():
    with pytest.raises(SutraError):
        validate_manifest({"name": "Bad Name!", "version": "1.0.0", "tools": [{"name": "x"}]})
    with pytest.raises(SutraError):
        validate_manifest({"name": "ok", "version": "not-semver", "tools": [{"name": "x"}]})
    with pytest.raises(SutraError):
        validate_manifest({"name": "ok", "version": "1.0.0", "tools": []})
    with pytest.raises(SutraError):  # handler/declared mismatch
        Sutra().register_plugin({"name": "ok", "version": "1.0.0", "tools": [{"name": "a"}]}, {})

def test_sutra_jsonrpc_list_call_and_errors():
    s = _sutra_with_echo()
    listed = asyncio.run(s.jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}))
    assert [t["name"] for t in listed["result"]["tools"]] == ["demo.echo"]
    called = asyncio.run(s.jsonrpc({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                    "params": {"name": "demo.echo", "arguments": {"text": "hi"}}}))
    assert called["result"]["structuredContent"] == {"echoed": "hi"}
    assert called["result"]["isError"] is False
    unknown = asyncio.run(s.jsonrpc({"jsonrpc": "2.0", "id": 3, "method": "nope/nope"}))
    assert unknown["error"]["code"] == -32601
    bad_tool = asyncio.run(s.jsonrpc({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                      "params": {"name": "demo.missing", "arguments": {}}}))
    assert "error" in bad_tool
    invalid = asyncio.run(s.jsonrpc({"method": "tools/list"}))
    assert invalid["error"]["code"] == -32600
    s.set_enabled("demo", False)
    disabled = asyncio.run(s.jsonrpc({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                                      "params": {"name": "demo.echo", "arguments": {"text": "x"}}}))
    assert "error" in disabled and s.list_tools() == []

# ----------------------------------------------------------------- CHETAN
def test_chetan_monitor_run_history_and_failure():
    c = Chetan()
    calls = []
    m = c.register("counter", lambda: calls.append(1) or {"n": len(calls)}, interval_seconds=60)
    rec = asyncio.run(c.run_monitor(m.id))
    assert rec["status"] == "ok" and rec["result"] == {"n": 1}
    bad = c.register("boom", lambda: (_ for _ in ()).throw(RuntimeError("kaput")), interval_seconds=60)
    rec2 = asyncio.run(c.run_monitor(bad.id))
    assert rec2["status"] == "error" and "kaput" in rec2["error"]  # honest failure
    hist = c.history()
    assert len(hist) == 2 and hist[0]["name"] == "boom"
    assert c.history(monitor_id=m.id)[0]["result"] == {"n": 1}
    c.set_enabled(m.id, False)
    due = asyncio.run(c.run_due(now=m.next_run_at + 10_000))
    assert all(r["monitor_id"] != m.id for r in due)  # disabled monitors never run
    with pytest.raises(ValueError):
        c.register("x", lambda: 1, interval_seconds=0)

# ----------------------------------------------------------- BHUVANADRISHTI
def test_bhuvana_coordinate_validation():
    validate_coordinates(28.61, 77.20)
    for lat, lon in [(91, 0), (-91, 0), (0, 181), (0, -181)]:
        with pytest.raises(BhuvanaError):
            validate_coordinates(lat, lon)
    with pytest.raises(BhuvanaError):
        Bhuvanadrishti().weather(999, 0)

class _FakeResp:
    def __init__(self, payload): self._payload = payload
    def raise_for_status(self): pass
    def json(self): return self._payload

def test_bhuvana_mocked_http_success_cache_and_failure(monkeypatch):
    import app.services.bhuvanadrishti as mod
    calls = []
    def fake_get(url, params=None, timeout=None):
        calls.append(url)
        if "geocoding" in url:
            return _FakeResp({"results": [{"name": "Delhi", "country": "India", "admin1": "Delhi",
                                           "latitude": 28.61, "longitude": 77.20, "timezone": "Asia/Kolkata"}]})
        return _FakeResp({"latitude": 28.61, "longitude": 77.20, "timezone": "Asia/Kolkata",
                          "current": {"temperature_2m": 31.5}, "hourly": {"temperature_2m": [31.5]}})
    monkeypatch.setattr(mod.httpx, "get", fake_get)
    b = Bhuvanadrishti()
    w = b.weather(28.61, 77.20)
    assert w["current"]["temperature_2m"] == 31.5 and w["source"] == "open-meteo"
    b.weather(28.61, 77.20)
    assert len(calls) == 1  # TTL cache hit, no second HTTP call
    assert b.geocode("Delhi")["results"][0]["name"] == "Delhi"
    assert b.weather_for_place("Delhi")["place"]["name"] == "Delhi"

    def failing_get(url, params=None, timeout=None):
        raise mod.httpx.ConnectError("offline", request=None)
    monkeypatch.setattr(mod.httpx, "get", failing_get)
    with pytest.raises(BhuvanaError, match="failed"):  # honest error, no fake data
        Bhuvanadrishti().weather(28.61, 77.20)

# ------------------------------------------------------------ knowledge graph
def test_knowledge_graph_traverse_and_persistence(tmp_path):
    g = KnowledgeGraph(path=tmp_path / "graph.json")
    g.add_entity("Pratyush", kind="person")
    g.add_relation("Pratyush", "owns", "BHUMAVID")
    g.add_relation("BHUMAVID", "publishes", "The Care Companion")
    g.add_relation("Pratyush", "builds", "TRIMURTI")
    q = g.query("pratyush")
    assert q["entity"]["kind"] == "person" and len(q["outgoing"]) == 2
    t1 = g.traverse("Pratyush", max_depth=1)
    assert {e["name"] for e in t1["entities"]} == {"Pratyush", "BHUMAVID", "TRIMURTI"}
    t2 = g.traverse("Pratyush", max_depth=2)
    assert "The Care Companion" in {e["name"] for e in t2["entities"]}
    g2 = KnowledgeGraph(path=tmp_path / "graph.json")  # persisted
    assert g2.stats() == {"entities": 4, "relations": 3, "path": str(tmp_path / "graph.json")}

# ------------------------------------------------------------- status endpoint
def test_subsystems_status_endpoint_shape():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.routes.subsystems import router
    app = FastAPI(); app.include_router(router, prefix="/api")
    r = TestClient(app).get("/api/subsystems/status")
    assert r.status_code == 200
    body = r.json()
    names = [s["name"] for s in body["subsystems"]]
    assert names == ["NARAD", "MANTHAN", "SMRITI", "KRIYA", "TRINETRA", "VAANI",
                     "CHETAN", "SUTRA", "KOSHA", "BHUVANADRISHTI"]
    assert all(s["status"] in ("operational", "partial", "blocked") and s["detail"]
               for s in body["subsystems"])
    assert sum(body["summary"].values()) == 10
    # RPC + kosha roundtrip through HTTP layer
    rpc = TestClient(app).post("/api/subsystems/sutra/jsonrpc",
                               json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert rpc.status_code == 200 and "tools" in rpc.json()["result"]
