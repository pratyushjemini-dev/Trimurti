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
         "tools": [{"name": "echo", "description": "echo text", "permission_level": 0,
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
    assert g2.stats() == {"entities": 4, "relations": 3}  # no filesystem path leaked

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

# ------------------------------------------------------- second-pass fixes
def _sutra_with_tool(name="mystery", level=None, handler=None):
    s = Sutra()
    tool = {"name": name, "description": "t",
            "input_schema": {"type": "object", "properties": {"x": {"type": "string"}},
                             "required": ["x"]}}
    if level is not None:
        tool["permission_level"] = level
    s.register_plugin({"name": "demo", "version": "1.0.0", "tools": [tool]},
                      {name: handler or (lambda x: {"ran": x})})
    return s

def test_sutra_unknown_tool_requires_server_approval_not_confirmed_flag():
    s = _sutra_with_tool()  # unknown name -> level 2
    # Caller-asserted confirmed=true must be ignored.
    r = asyncio.run(s.jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": "demo.mystery", "arguments": {"x": "a"},
                                          "confirmed": True}}))
    sc = r["result"]["structuredContent"]
    assert sc["status"] == "approval_required" and sc["approval_id"]
    aid = sc["approval_id"]
    # Retry before approval: refused.
    r2 = asyncio.run(s.jsonrpc({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                "params": {"name": "demo.mystery", "arguments": {"x": "a"},
                                           "approval_id": aid}}))
    assert "error" in r2
    s.approve(aid)
    # Args mismatch against approved hash: refused.
    r3 = asyncio.run(s.jsonrpc({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                "params": {"name": "demo.mystery", "arguments": {"x": "DIFFERENT"},
                                           "approval_id": aid}}))
    assert "error" in r3
    ok = asyncio.run(s.call_tool("demo.mystery", {"x": "a"}, approval_id=aid))
    assert ok == {"ran": "a"}
    # Single-use: replay refused.
    with pytest.raises(SutraError):
        asyncio.run(s.call_tool("demo.mystery", {"x": "a"}, approval_id=aid))
    with pytest.raises(KeyError):
        s.approve("no-such-approval")

def test_sutra_level4_refused_and_duplicate_plugin_and_schema():
    s = _sutra_with_tool(name="delete_file")  # policy: known dangerous
    with pytest.raises(SutraError):
        asyncio.run(s.call_tool("demo.delete_file", {"x": "a"}))
    with pytest.raises(SutraError):  # duplicate registration
        s.register_plugin({"name": "demo", "version": "1.0.0",
                           "tools": [{"name": "delete_file"}]},
                          {"delete_file": lambda x: x})
    s.register_plugin({"name": "demo", "version": "2.0.0",
                       "tools": [{"name": "echo2", "permission_level": 0,
                                  "input_schema": {"type": "object",
                                                   "properties": {"x": {"type": "string"}},
                                                   "required": ["x"]}}]},
                      {"echo2": lambda x: x}, replace=True)
    with pytest.raises(SutraError, match="invalid arguments"):  # missing required
        asyncio.run(s.call_tool("demo.echo2", {}))
    with pytest.raises(SutraError, match="invalid arguments"):  # wrong type, no TypeError leak
        asyncio.run(s.call_tool("demo.echo2", {"x": 123}))

def test_sutra_sync_handler_runs_off_loop():
    import threading as _t
    main_thread = _t.get_ident()
    seen = {}
    def handler(x):
        seen["thread"] = _t.get_ident()
        return {"x": x}
    s = _sutra_with_tool(name="work", level=0, handler=handler)
    assert asyncio.run(s.call_tool("demo.work", {"x": "a"})) == {"x": "a"}
    assert seen["thread"] != main_thread

def test_kosha_reserved_names_canonical_keys_and_index_validation(tmp_path):
    v = KoshaVault(root=tmp_path / "vault")
    for evil in [".kosha_index.json", ".hidden", "a/.hidden", "x.tmp", "a/b.tmp"]:
        with pytest.raises(KoshaError):
            v.put(evil, b"x")
    meta = v.put("a/./b.txt", b"hi")  # canonicalized
    assert meta["name"] == "a/b.txt"
    assert v.get("a/b.txt") == b"hi"
    assert [f["name"] for f in v.list()] == ["a/b.txt"]
    assert stat.S_IMODE(os.stat(tmp_path / "vault" / "a").st_mode) == 0o700
    # Malformed index entries are skipped, valid ones survive, no crash.
    idx_path = tmp_path / "vault" / ".kosha_index.json"
    import json as _json
    idx = _json.loads(idx_path.read_text())
    idx["bad"] = {"name": "other", "size": "x"}
    idx["../evil"] = {"name": "../evil", "size": 1, "sha256": "0" * 64,
                      "encrypted": False, "updated_at": 1}
    idx_path.write_text(_json.dumps(idx))
    assert [f["name"] for f in v.list()] == ["a/b.txt"]
    idx_path.write_text("not json{{")
    assert v.list() == []
    assert "root" not in v.status()

def test_kosha_invalid_fernet_key_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("KOSHA_FERNET_KEY", "not-a-valid-key")
    with pytest.raises(KoshaError):
        KoshaVault(root=tmp_path / "vault")

def test_kosha_quota_and_parent_is_file(tmp_path):
    v = KoshaVault(root=tmp_path / "vault", max_bytes=100, max_total_bytes=10)
    v.put("a.bin", b"12345678")
    with pytest.raises(KoshaError, match="quota"):
        v.put("b.bin", b"12345")
    v.put("a.bin", b"1234567890")  # replacing same file within quota
    v2 = KoshaVault(root=tmp_path / "v2")
    v2.put("blocker", b"x")
    with pytest.raises(KoshaError):
        v2.put("blocker/child.txt", b"x")

def test_chetan_timeout_validation_and_run_due_race():
    with pytest.raises(ValueError):
        Chetan(history_limit=0)
    c = Chetan()
    with pytest.raises(ValueError):
        c.register("x", lambda: 1, interval_seconds=float("inf"))
    import time as _time
    slow = c.register("slow", lambda: _time.sleep(2), interval_seconds=60,
                      timeout_seconds=0.2)
    rec = asyncio.run(c.run_monitor(slow.id))
    assert rec["status"] == "error" and "TimeoutError" in rec["error"]
    # Unregister race inside run_due must not crash the batch.
    c2 = Chetan()
    first = c2.register("first", lambda: c2.unregister(second.id) or {"ok": 1},
                        interval_seconds=60)
    second = c2.register("second", lambda: {"ok": 2}, interval_seconds=60)
    ran = asyncio.run(c2.run_due(now=_time.time() + 10))
    assert [r["name"] for r in ran] == ["first"]

def test_chetan_loop_survives_and_stop_awaits():
    async def scenario():
        c = Chetan()
        calls = []
        c.register("tick", lambda: calls.append(1) or {"n": len(calls)},
                   interval_seconds=1)
        assert c.start() is True
        await asyncio.sleep(0.3)
        await c.stop()
        assert c.status()["background_loop_running"] is False
        return calls
    assert asyncio.run(scenario())

def test_bhuvana_cache_cap_copy_and_upstream_shapes(monkeypatch):
    import app.services.bhuvanadrishti as mod
    def fake_get(url, params=None, timeout=None):
        if "geocoding" in url:
            return _FakeResp({"results": None})  # upstream null results
        return _FakeResp({"latitude": params["latitude"], "longitude": params["longitude"],
                          "timezone": "UTC", "current": {"temperature_2m": 1}, "hourly": {}})
    monkeypatch.setattr(mod.httpx, "get", fake_get)
    b = Bhuvanadrishti(cache_max=3)
    assert b.geocode("Nowhere")["results"] == []
    for i in range(6):
        b.weather(float(i), 0.0)
    assert len(b._cache) <= 3
    w = b.weather(5.0, 0.0)
    w["current"]["temperature_2m"] = 999  # mutating return must not poison cache
    assert b.weather(5.0, 0.0)["current"]["temperature_2m"] == 1
    monkeypatch.setattr(mod.httpx, "get", lambda url, params=None, timeout=None: _FakeResp([1, 2]))
    with pytest.raises(BhuvanaError):
        Bhuvanadrishti().weather(1.0, 2.0)
    def boom(url, params=None, timeout=None):
        raise mod.httpx.ConnectError(
            "failed https://api.open-meteo.com/v1/forecast?latitude=28.61&longitude=77.2",
            request=None)
    monkeypatch.setattr(mod.httpx, "get", boom)
    with pytest.raises(BhuvanaError) as exc:
        Bhuvanadrishti().weather(28.61, 77.20)
    assert "28.61" not in str(exc.value) and "open-meteo" not in str(exc.value)

def test_graph_path_precedence_corruption_caps_and_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("SMRITI_GRAPH_PATH", str(tmp_path / "env.json"))
    g = KnowledgeGraph(path=tmp_path / "explicit.json")  # explicit wins over env
    g.add_entity("A", properties={"nested": {"n": 1}})
    assert (tmp_path / "explicit.json").exists()
    assert not (tmp_path / "env.json").exists()
    got = g.query("A")["entity"]
    got["properties"]["nested"]["n"] = 999
    assert g.query("A")["entity"]["properties"]["nested"]["n"] == 1  # deep copy
    with pytest.raises(ValueError):
        g.add_entity("x" * 500)
    with pytest.raises(ValueError):
        g.add_entity("B", properties={"blob": "y" * 20000})
    bad = tmp_path / "bad.json"
    bad.write_text("{corrupt")
    g2 = KnowledgeGraph(path=bad)
    assert g2.stats() == {"entities": 0, "relations": 0}
    assert list(tmp_path.glob("bad.json.corrupt-*"))  # quarantined, not silently dropped

def test_status_endpoint_no_paths_and_honest_states():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.routes.subsystems import router
    app = FastAPI(); app.include_router(router, prefix="/api")
    body = TestClient(app).get("/api/subsystems/status").json()
    text = str(body)
    assert "/home/" not in text and "knowledge_graph.json" not in text
    by_name = {s["name"]: s for s in body["subsystems"]}
    assert by_name["BHUVANADRISHTI"]["status"] == "partial"  # network-dependent
    assert by_name["CHETAN"]["status"] in ("operational", "partial")
    # Approval endpoint 404s cleanly for unknown id.
    r = TestClient(app).post("/api/subsystems/sutra/approvals/nope/approve")
    assert r.status_code == 404
