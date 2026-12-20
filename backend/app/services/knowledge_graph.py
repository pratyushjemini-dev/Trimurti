"""SMRITI knowledge graph — entity/relation store (JSON in data dir).

Separate from smriti.py so existing memory behaviour is untouched.
Env SMRITI_GRAPH_PATH overrides location (default backend/data/).
"""
from __future__ import annotations
import copy, json, logging, os, threading, time
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("trimurti.knowledge_graph")
MAX_NAME_CHARS = 200
MAX_KIND_CHARS = 100
MAX_RELATION_CHARS = 100
MAX_PROPERTIES_BYTES = 16384

class KnowledgeGraph:
    def __init__(self, path: Optional[Path] = None):
        env = os.environ.get("SMRITI_GRAPH_PATH")
        # Explicit path argument wins over the environment.
        self.path = Path(path) if path else (
            Path(env) if env else
            Path(__file__).resolve().parents[2] / "data" / "knowledge_graph.json")
        self._lock = threading.Lock()
        self._entities: Dict[str, Dict[str, Any]] = {}
        self._relations: List[Dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        if self.path.exists():
            try:
                d = json.loads(self.path.read_text())
                if not isinstance(d, dict):
                    raise ValueError("graph file is not an object")
                entities, relations = d.get("entities", {}), d.get("relations", [])
                if not isinstance(entities, dict) or not isinstance(relations, list):
                    raise ValueError("graph file schema invalid")
                self._entities = {k: v for k, v in entities.items()
                                  if isinstance(k, str) and isinstance(v, dict)}
                self._relations = [r for r in relations if isinstance(r, dict)
                                   and all(isinstance(r.get(f), str)
                                           for f in ("source", "relation", "target"))]
            except Exception:
                quarantine = self.path.with_name(
                    f"{self.path.name}.corrupt-{int(time.time())}")
                try:
                    self.path.replace(quarantine)
                    logger.warning("corrupt knowledge graph quarantined")
                except OSError:
                    logger.warning("corrupt knowledge graph could not be quarantined")
                self._entities, self._relations = {}, []

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"entities": self._entities, "relations": self._relations}, indent=2))
        try: os.chmod(tmp, 0o600)
        except OSError: pass
        tmp.replace(self.path)

    @staticmethod
    def _key(name: str) -> str:
        if not isinstance(name, str):
            raise ValueError("entity name required")
        k = name.strip().lower()
        if not k: raise ValueError("entity name required")
        if len(k) > MAX_NAME_CHARS: raise ValueError("entity name too long")
        return k

    def add_entity(self, name: str, kind: str = "entity", properties: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if kind and len(str(kind)) > MAX_KIND_CHARS:
            raise ValueError("entity kind too long")
        if properties:
            if not isinstance(properties, dict):
                raise ValueError("properties must be an object")
            if len(json.dumps(properties, default=str)) > MAX_PROPERTIES_BYTES:
                raise ValueError("properties too large")
            properties = copy.deepcopy(properties)
        with self._lock:
            k = self._key(name)
            e = self._entities.get(k, {"name": name.strip(), "kind": kind, "properties": {}, "created_at": time.time()})
            e["kind"] = kind or e["kind"]
            if properties: e["properties"].update(properties)
            e["updated_at"] = time.time()
            self._entities[k] = e; self._save()
            return copy.deepcopy(e)

    def add_relation(self, source: str, relation: str, target: str) -> Dict[str, Any]:
        if not isinstance(relation, str) or not relation.strip():
            raise ValueError("relation required")
        if len(relation.strip()) > MAX_RELATION_CHARS:
            raise ValueError("relation too long")
        self._key(source); self._key(target)
        with self._lock:
            for n in (source, target):
                if self._key(n) not in self._entities:
                    self._entities[self._key(n)] = {"name": n.strip(), "kind": "entity", "properties": {}, "created_at": time.time()}
            r = {"source": source.strip(), "relation": relation.strip(), "target": target.strip(), "created_at": time.time()}
            if not any(x["source"].lower() == r["source"].lower() and x["relation"] == r["relation"]
                       and x["target"].lower() == r["target"].lower() for x in self._relations):
                self._relations.append(r)
            self._save(); return dict(r)

    def query(self, name: str) -> Dict[str, Any]:
        k = self._key(name)
        return {"entity": copy.deepcopy(self._entities.get(k)),
                "outgoing": [r for r in self._relations if r["source"].lower() == k],
                "incoming": [r for r in self._relations if r["target"].lower() == k]}

    def traverse(self, start: str, max_depth: int = 3) -> Dict[str, Any]:
        """BFS over outgoing+incoming edges; returns visited entities and edges."""
        max_depth = max(0, min(int(max_depth), 10))
        seen = {self._key(start)}; edges: List[Dict[str, Any]] = []
        frontier = deque([(self._key(start), 0)])
        while frontier:
            node, depth = frontier.popleft()
            if depth >= max_depth: continue
            for r in self._relations:
                s, t = r["source"].lower(), r["target"].lower()
                nxt = t if s == node else (s if t == node else None)
                if nxt is None: continue
                if r not in edges: edges.append(r)
                if nxt not in seen:
                    seen.add(nxt); frontier.append((nxt, depth + 1))
        return {"start": start, "max_depth": max_depth,
                "entities": [copy.deepcopy(self._entities[k]) for k in sorted(seen) if k in self._entities],
                "relations": edges}

    def stats(self) -> Dict[str, Any]:
        return {"entities": len(self._entities), "relations": len(self._relations)}

knowledge_graph = KnowledgeGraph()
