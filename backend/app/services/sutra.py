"""SUTRA — plugin/API infrastructure with MCP-style JSON-RPC 2.0 dispatch.

Security model: plugins are Python callables registered in-process by
trusted code; manifests are metadata only, never executed. A tool's
permission level comes from its manifest declaration (registrant is
trusted code) or the ActionPolicy classification by bare tool name.
Unknown tools default to level 2. Level>=2 calls never execute on a
caller-asserted flag: they return a server-side pending approval that
must be approved through Sutra.approve() (in-process) or the
authenticated REST approval endpoint, then retried with the approval
id. Approvals are bound to plugin/tool/arguments hash, expire after
5 minutes, and are single-use. Level>=4 is always refused. Policy
errors fail closed (call refused).
"""
from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import re
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional

_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
APPROVAL_TTL_SECONDS = 300.0
_TYPE_CHECKS = {
    "string": lambda v: isinstance(v, str),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
}


class SutraError(ValueError):
    pass


def validate_manifest(manifest: Any) -> Dict[str, Any]:
    if not isinstance(manifest, dict):
        raise SutraError("manifest must be an object")
    name = manifest.get("name", "")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise SutraError("manifest.name must match ^[a-z][a-z0-9_-]{1,63}$")
    version = manifest.get("version", "")
    if not isinstance(version, str) or not re.match(r"^\d+\.\d+\.\d+$", version):
        raise SutraError("manifest.version must be semver X.Y.Z")
    tools = manifest.get("tools", [])
    if not isinstance(tools, list) or not tools:
        raise SutraError("manifest.tools must be a non-empty list")
    seen = set()
    out_tools = []
    for t in tools:
        if not isinstance(t, dict) or not _NAME_RE.match(str(t.get("name", ""))):
            raise SutraError("each tool needs a valid name")
        if t["name"] in seen:
            raise SutraError(f"duplicate tool name: {t['name']}")
        seen.add(t["name"])
        schema = t.get("input_schema", {"type": "object"})
        if not isinstance(schema, dict) or schema.get("type", "object") != "object":
            raise SutraError(f"tool {t['name']}: input_schema must be an object schema")
        level = t.get("permission_level")
        if level is not None and (not isinstance(level, int) or isinstance(level, bool)
                                  or not 0 <= level <= 3):
            raise SutraError(f"tool {t['name']}: permission_level must be an integer 0-3")
        out_tools.append({"name": t["name"],
                          "description": str(t.get("description", ""))[:500],
                          "input_schema": schema, "permission_level": level})
    return {"name": name, "version": version,
            "description": str(manifest.get("description", ""))[:500],
            "tools": out_tools}


def _validate_arguments(schema: Dict[str, Any], arguments: Dict[str, Any]) -> None:
    for req in schema.get("required", []) or []:
        if req not in arguments:
            raise SutraError("invalid arguments: missing required field")
    props = schema.get("properties", {}) or {}
    if isinstance(props, dict):
        for key, spec in props.items():
            if key in arguments and isinstance(spec, dict):
                check = _TYPE_CHECKS.get(spec.get("type"))
                if check is not None and not check(arguments[key]):
                    raise SutraError("invalid arguments: field has wrong type")


def _args_hash(arguments: Dict[str, Any]) -> str:
    canonical = json.dumps(arguments, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


class Sutra:
    def __init__(self):
        self._plugins: Dict[str, Dict[str, Any]] = {}
        self._approvals: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()

    def register_plugin(self, manifest: Dict[str, Any],
                        handlers: Dict[str, Callable[..., Any]],
                        replace: bool = False) -> Dict[str, Any]:
        m = validate_manifest(manifest)
        declared = {t["name"] for t in m["tools"]}
        if set(handlers) != declared:
            raise SutraError("handlers must exactly match declared tools; "
                             f"missing={sorted(declared - set(handlers))} "
                             f"extra={sorted(set(handlers) - declared)}")
        for n, fn in handlers.items():
            if not callable(fn):
                raise SutraError(f"handler for {n} is not callable")
        with self._lock:
            if m["name"] in self._plugins and not replace:
                raise SutraError(f"plugin already registered: {m['name']} "
                                 "(pass replace=True to overwrite)")
            self._plugins[m["name"]] = {"manifest": m, "handlers": dict(handlers),
                                        "enabled": True}
        return self.plugin_info(m["name"])

    def plugin_info(self, name: str) -> Dict[str, Any]:
        p = self._plugins.get(name)
        if p is None:
            raise KeyError(f"unknown plugin: {name}")
        return {**p["manifest"], "enabled": p["enabled"]}

    def list_plugins(self) -> List[Dict[str, Any]]:
        return [self.plugin_info(n) for n in sorted(self._plugins)]

    def set_enabled(self, name: str, enabled: bool) -> Dict[str, Any]:
        if name not in self._plugins:
            raise KeyError(f"unknown plugin: {name}")
        self._plugins[name]["enabled"] = enabled
        return self.plugin_info(name)

    def list_tools(self) -> List[Dict[str, Any]]:
        out = []
        for pname, p in sorted(self._plugins.items()):
            if not p["enabled"]:
                continue
            for t in p["manifest"]["tools"]:
                out.append({"name": f"{pname}.{t['name']}", "plugin": pname,
                            "description": t["description"],
                            "inputSchema": t["input_schema"]})
        return out

    # -- approvals ----------------------------------------------------
    def _purge_approvals(self, now: float) -> None:
        expired = [aid for aid, a in self._approvals.items() if a["expires_at"] <= now]
        for aid in expired:
            del self._approvals[aid]

    def _request_approval(self, qualified: str, arguments: Dict[str, Any],
                          level: int) -> Dict[str, Any]:
        now = time.time()
        aid = uuid.uuid4().hex
        with self._lock:
            self._purge_approvals(now)
            self._approvals[aid] = {
                "tool": qualified, "args_hash": _args_hash(arguments),
                "level": level, "approved": False, "used": False,
                "created_at": now, "expires_at": now + APPROVAL_TTL_SECONDS}
        return {"status": "approval_required", "approval_id": aid,
                "tool": qualified, "permission_level": level,
                "expires_at": now + APPROVAL_TTL_SECONDS}

    def approve(self, approval_id: str) -> Dict[str, Any]:
        """Approve a pending call. In-process / authenticated REST only."""
        now = time.time()
        with self._lock:
            self._purge_approvals(now)
            a = self._approvals.get(approval_id)
            if a is None:
                raise KeyError("unknown or expired approval")
            a["approved"] = True
            return {"approval_id": approval_id, "tool": a["tool"],
                    "approved": True, "expires_at": a["expires_at"]}

    def _consume_approval(self, approval_id: str, qualified: str,
                          arguments: Dict[str, Any]) -> None:
        now = time.time()
        with self._lock:
            self._purge_approvals(now)
            a = self._approvals.get(approval_id)
            if a is None:
                raise SutraError("approval unknown or expired")
            if a["tool"] != qualified or a["args_hash"] != _args_hash(arguments):
                raise SutraError("approval does not match this tool call")
            if not a["approved"]:
                raise SutraError("approval not granted")
            if a["used"]:
                raise SutraError("approval already used")
            a["used"] = True
            del self._approvals[approval_id]

    # -- execution ------------------------------------------------------
    def _policy_level(self, tool_meta: Dict[str, Any], tname: str,
                      arguments: Dict[str, Any]) -> int:
        if tool_meta.get("permission_level") is not None:
            return int(tool_meta["permission_level"])
        try:
            from app.services.action_policy import action_policy
            level, _summary, reason = action_policy.classify_action(tname, arguments)
        except Exception:
            raise SutraError("action policy unavailable; call refused") from None
        if int(level) >= 4 and "not recognized" in str(reason):
            return 2  # unknown-named tools require approval, never auto-run
        return int(level)

    async def call_tool(self, qualified: str,
                        arguments: Optional[Dict[str, Any]] = None,
                        approval_id: Optional[str] = None) -> Any:
        arguments = arguments or {}
        if not isinstance(arguments, dict):
            raise SutraError("arguments must be an object")
        if not isinstance(qualified, str) or "." not in qualified:
            raise SutraError("tool name must be namespaced as plugin.tool")
        pname, tname = qualified.split(".", 1)
        p = self._plugins.get(pname)
        if p is None or tname not in p["handlers"]:
            raise KeyError(f"unknown tool: {qualified}")
        if not p["enabled"]:
            raise SutraError(f"plugin disabled: {pname}")
        tool_meta = next(t for t in p["manifest"]["tools"] if t["name"] == tname)
        _validate_arguments(tool_meta["input_schema"], arguments)
        level = self._policy_level(tool_meta, tname, arguments)
        if level >= 4:
            raise SutraError("blocked by action policy")
        if level >= 2:
            if not approval_id:
                return self._request_approval(qualified, arguments, level)
            self._consume_approval(approval_id, qualified, arguments)
        handler = p["handlers"][tname]
        try:
            if inspect.iscoroutinefunction(handler):
                result = await handler(**arguments)
            else:
                result = await asyncio.to_thread(handler, **arguments)
                if inspect.isawaitable(result):
                    result = await result
        except TypeError:
            raise SutraError("invalid arguments") from None
        return result

    async def jsonrpc(self, payload: Any) -> Dict[str, Any]:
        """MCP-style JSON-RPC 2.0: tools/list, tools/call, ping."""
        def err(id_, code, message):
            return {"jsonrpc": "2.0", "id": id_,
                    "error": {"code": code, "message": message}}
        if (not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0"
                or "method" not in payload):
            return err(payload.get("id") if isinstance(payload, dict) else None,
                       -32600, "invalid request")
        id_, method = payload.get("id"), payload["method"]
        params = payload.get("params") or {}
        try:
            if method == "ping":
                result: Any = {"ok": True}
            elif method == "tools/list":
                result = {"tools": self.list_tools()}
            elif method == "tools/call":
                if not isinstance(params, dict) or "name" not in params:
                    return err(id_, -32602, "invalid params")
                # A caller-asserted "confirmed" flag is deliberately ignored.
                value = await self.call_tool(
                    params["name"], params.get("arguments"),
                    approval_id=params.get("approval_id"))
                result = {"content": [{"type": "text", "text": str(value)}],
                          "structuredContent": value if isinstance(value, (dict, list))
                          else {"value": value},
                          "isError": False}
            else:
                return err(id_, -32601, "method not found")
        except KeyError:
            return err(id_, -32602, "unknown tool or plugin")
        except SutraError as e:
            return err(id_, -32000, str(e))
        except Exception:
            return err(id_, -32603, "internal error")
        return {"jsonrpc": "2.0", "id": id_, "result": result}

    def status(self) -> Dict[str, Any]:
        with self._lock:
            self._purge_approvals(time.time())
            pending = len(self._approvals)
        return {"plugins": len(self._plugins),
                "enabled_plugins": sum(1 for p in self._plugins.values() if p["enabled"]),
                "tools": len(self.list_tools()),
                "pending_approvals": pending,
                "code_loading": "in-process callables only; manifests are metadata, never executed"}


sutra = Sutra()


def register_builtin_plugins() -> None:
    """First-party read-only tools, explicitly permission level 0."""
    if "trimurti" in {p["name"] for p in sutra.list_plugins()}:
        return
    from app.services.bhuvanadrishti import bhuvanadrishti
    from app.services.kosha import kosha_vault
    sutra.register_plugin(
        {"name": "trimurti", "version": "1.0.0", "description": "Built-in TRIMURTI tools",
         "tools": [
             {"name": "weather", "description": "Current weather via Open-Meteo",
              "permission_level": 0,
              "input_schema": {"type": "object", "properties": {
                  "latitude": {"type": "number"}, "longitude": {"type": "number"}},
                  "required": ["latitude", "longitude"]}},
             {"name": "geocode", "description": "Place lookup via Open-Meteo geocoding",
              "permission_level": 0,
              "input_schema": {"type": "object", "properties": {"name": {"type": "string"}},
                               "required": ["name"]}},
             {"name": "kosha_list", "description": "List KOSHA vault files (metadata only)",
              "permission_level": 0,
              "input_schema": {"type": "object", "properties": {}}}]},
        {"weather": lambda latitude, longitude: bhuvanadrishti.weather(latitude, longitude),
         "geocode": lambda name: bhuvanadrishti.geocode(name),
         "kosha_list": lambda: kosha_vault.list()})
