"""KOSHA — secure personal file vault.

Sandboxed CRUD under a vault directory (env KOSHA_DIR, default
backend/data/kosha). Path traversal is rejected by resolving every
target and requiring it to stay inside the vault. Files are written
0600, directories 0700, SHA-256 recorded in a JSON metadata index,
per-file size limit enforced.

Encryption: Fernet is used only if `cryptography` is installed AND
KOSHA_FERNET_KEY is set. Otherwise storage is plaintext protected by
filesystem permissions only — this is reported honestly via status().
"""
from __future__ import annotations
import hashlib, json, os, threading, time
from pathlib import Path
from typing import Any, Dict, List, Optional

MAX_FILE_BYTES = int(os.environ.get("KOSHA_MAX_FILE_BYTES", str(25 * 1024 * 1024)))

class KoshaError(ValueError):
    pass

def _default_dir() -> Path:
    env = os.environ.get("KOSHA_DIR")
    return Path(env).expanduser() if env else Path(__file__).resolve().parents[2] / "data" / "kosha"

class KoshaVault:
    def __init__(self, root: Optional[Path] = None, max_bytes: int = MAX_FILE_BYTES):
        self.root = (root or _default_dir()).resolve()
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        self._fernet = self._load_fernet()

    @staticmethod
    def _load_fernet():
        key = os.environ.get("KOSHA_FERNET_KEY", "")
        if not key:
            return None
        try:
            from cryptography.fernet import Fernet
            return Fernet(key.encode())
        except Exception:
            return None

    @property
    def encrypted(self) -> bool:
        return self._fernet is not None

    def _ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        try: os.chmod(self.root, 0o700)
        except OSError: pass

    def _resolve(self, name: str) -> Path:
        if not name or "\x00" in name:
            raise KoshaError("invalid file name")
        target = (self.root / name).resolve()
        if target != self.root and self.root not in target.parents:
            raise KoshaError("path escapes vault")
        if target == self.root:
            raise KoshaError("invalid file name")
        return target

    def _index_path(self) -> Path:
        return self.root / ".kosha_index.json"

    def _load_index(self) -> Dict[str, Any]:
        p = self._index_path()
        if p.exists():
            try: return json.loads(p.read_text())
            except Exception: return {}
        return {}

    def _save_index(self, idx: Dict[str, Any]) -> None:
        self._ensure()
        tmp = self._index_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(idx, indent=2, sort_keys=True))
        os.chmod(tmp, 0o600); tmp.replace(self._index_path())

    def put(self, name: str, data: bytes) -> Dict[str, Any]:
        if len(data) > self.max_bytes:
            raise KoshaError(f"file exceeds size limit ({self.max_bytes} bytes)")
        with self._lock:
            self._ensure()
            target = self._resolve(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            stored = self._fernet.encrypt(data) if self._fernet else data
            tmp = target.with_suffix(target.suffix + ".tmp")
            tmp.write_bytes(stored); os.chmod(tmp, 0o600); tmp.replace(target)
            meta = {"name": name, "size": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "encrypted": self.encrypted, "updated_at": time.time()}
            idx = self._load_index(); idx[name] = meta; self._save_index(idx)
            return dict(meta)

    def get(self, name: str) -> bytes:
        target = self._resolve(name)
        if not target.is_file():
            raise KoshaError("not found")
        raw = target.read_bytes()
        idx = self._load_index(); meta = idx.get(name, {})
        data = self._fernet.decrypt(raw) if (self._fernet and meta.get("encrypted")) else raw
        if meta.get("sha256") and hashlib.sha256(data).hexdigest() != meta["sha256"]:
            raise KoshaError("integrity check failed: sha256 mismatch")
        return data

    def list(self) -> List[Dict[str, Any]]:
        return sorted(self._load_index().values(), key=lambda m: m["name"])

    def delete(self, name: str) -> bool:
        with self._lock:
            target = self._resolve(name)
            existed = target.is_file()
            if existed: target.unlink()
            idx = self._load_index()
            if idx.pop(name, None) is not None:
                self._save_index(idx); existed = True
            return existed

    def status(self) -> Dict[str, Any]:
        return {"root": str(self.root), "exists": self.root.exists(),
                "files": len(self._load_index()) if self.root.exists() else 0,
                "encrypted": self.encrypted,
                "encryption_note": "Fernet at rest" if self.encrypted else
                    "plaintext; protected by 0600/0700 permissions only (set KOSHA_FERNET_KEY + install cryptography to encrypt)",
                "max_file_bytes": self.max_bytes}

kosha_vault = KoshaVault()
