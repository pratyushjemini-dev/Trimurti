"""SMRITI knowledge graph — entity/relation store (JSON in data dir).

Separate from smriti.py so existing memory behaviour is untouched.
Env SMRITI_GRAPH_PATH overrides location (default backend/data/).
"""
from __future__ import annotations
import json, os, threading, time
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional

class KnowledgeGraph:
    def __init__(self, path: Optional[Path] = None):
        env = os.environ.get("SMRITI_GRAPH_PATH")
        self.path = Path(env) if env else (path or Path(__file__).resolve().parents[2] / "data" / "knowledge_graph.json")
        self._lock = threading.Lock()
        self._entities: Dict[str, Dict[str, Any]] = {}
        self._relations: List[Dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        if self.path.exists():
            try:
                d = json.loads(self.path.read_text())
                self._entities = d.get("entities", {})
                self._relations = d.get("relations", [])
            except Exception:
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
        k = name.strip().lower()
        if not k: raise ValueError("entity name required")
        return k

    def add_entity(self, name: str, kind: str = "entity", properties: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        with self._lock:
            k = self._key(name)
            e = self._entities.get(k, {"name": name.strip(), "kind": kind, "properties": {}, "created_at": time.time()})
            e["kind"] = kind or e["kind"]
            if properties: e["properties"].update(properties)
            e["updated_at"] = time.time()
            self._entities[k] = e; self._save()
            return dict(e)

    def add_relation(self, source: str, relation: str, target: str) -> Dict[str, Any]:
        if not relation.strip(): raise ValueError("relation required")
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
        return {"entity": self._entities.get(k),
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
                "entities": [self._entities[k] for k in sorted(seen) if k in self._entities],
                "relations": edges}

    def stats(self) -> Dict[str, Any]:
        return {"entities": len(self._entities), "relations": len(self._relations), "path": str(self.path)}

knowledge_graph = KnowledgeGraph()
