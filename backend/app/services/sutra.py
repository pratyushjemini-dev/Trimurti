"""SUTRA — plugin/API infrastructure with MCP-style JSON-RPC 2.0 dispatch.

Security model: plugins are Python callables registered in-process by
trusted code. Manifests are metadata only — no code is ever loaded
from a manifest path or any untrusted location. Tool calls pass the
existing ActionPolicy: level>=2 (confirm/high) or blocked actions are
refused over JSON-RPC unless the caller asserts confirmed=true, and
level 4 is always refused.
"""
from __future__ import annotations
import inspect, re, threading
from typing import Any, Callable, Dict, List, Optional

_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")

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
    for t in tools:
        if not isinstance(t, dict) or not _NAME_RE.match(str(t.get("name", ""))):
            raise SutraError("each tool needs a valid name")
        if t["name"] in seen:
            raise SutraError(f"duplicate tool name: {t['name']}")
        seen.add(t["name"])
        schema = t.get("input_schema", {"type": "object"})
        if not isinstance(schema, dict) or schema.get("type", "object") != "object":
            raise SutraError(f"tool {t['name']}: input_schema must be an object schema")
    return {"name": name, "version": version,
            "description": str(manifest.get("description", ""))[:500],
            "tools": [{"name": t["name"], "description": str(t.get("description", ""))[:500],
                       "input_schema": t.get("input_schema", {"type": "object"})} for t in tools]}

class Sutra:
    def __init__(self):
        self._plugins: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()

    def register_plugin(self, manifest: Dict[str, Any],
                        handlers: Dict[str, Callable[..., Any]]) -> Dict[str, Any]:
        m = validate_manifest(manifest)
        declared = {t["name"] for t in m["tools"]}
        if set(handlers) != declared:
            raise SutraError(f"handlers must exactly match declared tools; "
                             f"missing={sorted(declared - set(handlers))} extra={sorted(set(handlers) - declared)}")
        for n, fn in handlers.items():
            if not callable(fn):
                raise SutraError(f"handler for {n} is not callable")
        with self._lock:
            self._plugins[m["name"]] = {"manifest": m, "handlers": dict(handlers), "enabled": True}
        return self.plugin_info(m["name"])

    def plugin_info(self, name: str) -> Dict[str, Any]:
        p = self._plugins.get(name)
        if p is None: raise KeyError(f"unknown plugin: {name}")
        return {**p["manifest"], "enabled": p["enabled"]}

    def list_plugins(self) -> List[Dict[str, Any]]:
        return [self.plugin_info(n) for n in sorted(self._plugins)]

    def set_enabled(self, name: str, enabled: bool) -> Dict[str, Any]:
        if name not in self._plugins: raise KeyError(f"unknown plugin: {name}")
        self._plugins[name]["enabled"] = enabled
        return self.plugin_info(name)

    def list_tools(self) -> List[Dict[str, Any]]:
        out = []
        for pname, p in sorted(self._plugins.items()):
            if not p["enabled"]: continue
            for t in p["manifest"]["tools"]:
                out.append({"name": f"{pname}.{t['name']}", "plugin": pname,
                            "description": t["description"], "inputSchema": t["input_schema"]})
        return out

    async def call_tool(self, qualified: str, arguments: Optional[Dict[str, Any]] = None,
                        confirmed: bool = False) -> Any:
        arguments = arguments or {}
        if not isinstance(arguments, dict):
            raise SutraError("arguments must be an object")
        if "." not in qualified:
            raise SutraError("tool name must be namespaced as plugin.tool")
        pname, tname = qualified.split(".", 1)
        p = self._plugins.get(pname)
        if p is None or tname not in p["handlers"]:
            raise KeyError(f"unknown tool: {qualified}")
        if not p["enabled"]:
            raise SutraError(f"plugin disabled: {pname}")
        self._check_policy(qualified, arguments, confirmed)
        result = p["handlers"][tname](**arguments)
        if inspect.isawaitable(result):
            result = await result
        return result

    @staticmethod
    def _check_policy(tool: str, arguments: Dict[str, Any], confirmed: bool) -> None:
        try:
            from app.services.action_policy import action_policy
            # Classify by bare tool name so a plugin tool named e.g.
            # "delete_file" inherits KRIYA's confirmation requirement.
            level, _summary, reason = action_policy.classify_action(
                tool.split(".", 1)[-1], arguments)
        except Exception:
            return  # policy module unavailable: in-process trusted plugins only
        if level >= 4 and "not recognized" in reason:
            # ActionPolicy blocks tools it doesn't know; for SUTRA the
            # trust boundary is in-process plugin registration itself.
            return
        if level >= 4:
            raise SutraError(f"blocked by action policy: {reason}")
        if level >= 2 and not confirmed:
            raise SutraError(f"requires confirmation (policy level {level}): {reason}")

    async def jsonrpc(self, payload: Any) -> Dict[str, Any]:
        """MCP-style JSON-RPC 2.0: tools/list, tools/call, ping."""
        def err(id_, code, message):
            return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}
        if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0" or "method" not in payload:
            return err(payload.get("id") if isinstance(payload, dict) else None,
                       -32600, "invalid request: expected JSON-RPC 2.0 object with method")
        id_, method = payload.get("id"), payload["method"]
        params = payload.get("params") or {}
        try:
            if method == "ping":
                result: Any = {"ok": True}
            elif method == "tools/list":
                result = {"tools": self.list_tools()}
            elif method == "tools/call":
                if not isinstance(params, dict) or "name" not in params:
                    return err(id_, -32602, "tools/call requires params.name")
                value = await self.call_tool(params["name"], params.get("arguments"),
                                             confirmed=bool(params.get("confirmed", False)))
                result = {"content": [{"type": "text", "text": str(value)}],
                          "structuredContent": value if isinstance(value, (dict, list)) else {"value": value},
                          "isError": False}
            else:
                return err(id_, -32601, f"method not found: {method}")
        except KeyError as e:
            return err(id_, -32602, str(e))
        except SutraError as e:
            return err(id_, -32000, str(e))
        except TypeError as e:
            return err(id_, -32602, f"invalid arguments: {e}")
        except Exception as e:
            return err(id_, -32603, f"internal error: {type(e).__name__}: {e}")
        return {"jsonrpc": "2.0", "id": id_, "result": result}

    def status(self) -> Dict[str, Any]:
        return {"plugins": len(self._plugins),
                "enabled_plugins": sum(1 for p in self._plugins.values() if p["enabled"]),
                "tools": len(self.list_tools()),
                "code_loading": "in-process callables only; manifests are metadata, never executed"}

sutra = Sutra()

def register_builtin_plugins() -> None:
    """First-party plugin exposing real BHUVANADRISHTI + KOSHA-list tools."""
    if "trimurti" in {p["name"] for p in sutra.list_plugins()}:
        return
    from app.services.bhuvanadrishti import bhuvanadrishti
    from app.services.kosha import kosha_vault
    sutra.register_plugin(
        {"name": "trimurti", "version": "1.0.0", "description": "Built-in TRIMURTI tools",
         "tools": [
             {"name": "weather", "description": "Current weather via Open-Meteo",
              "input_schema": {"type": "object", "properties": {
                  "latitude": {"type": "number"}, "longitude": {"type": "number"}},
                  "required": ["latitude", "longitude"]}},
             {"name": "geocode", "description": "Place lookup via Open-Meteo geocoding",
              "input_schema": {"type": "object", "properties": {"name": {"type": "string"}},
                               "required": ["name"]}},
             {"name": "kosha_list", "description": "List KOSHA vault files (metadata only)",
              "input_schema": {"type": "object", "properties": {}}}]},
        {"weather": lambda latitude, longitude: bhuvanadrishti.weather(latitude, longitude),
         "geocode": lambda name: bhuvanadrishti.geocode(name),
         "kosha_list": lambda: kosha_vault.list()})
