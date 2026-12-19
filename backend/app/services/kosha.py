"""KOSHA — secure personal file vault.

Sandboxed CRUD under a vault directory (env KOSHA_DIR, default
backend/data/kosha). Path traversal is rejected by resolving every
target and requiring it to stay inside the vault. Dotfile/reserved
names (the metadata index, temp namespace) are rejected for user
files. Index keys are canonical relative POSIX paths everywhere.
Files 0600, directories 0700, SHA-256 in a validated JSON index,
per-file and total-vault quotas enforced.

Encryption: Fernet only if `cryptography` is installed AND
KOSHA_FERNET_KEY is set. A set-but-invalid key fails closed at
construction. No key = plaintext + permissions, reported honestly.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional

logger = logging.getLogger("trimurti.kosha")
_INDEX_NAME = ".kosha_index.json"
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
        if value <= 0:
            raise ValueError("must be positive")
        return value
    except ValueError:
        logger.warning("invalid %s=%r; falling back to %d", name, raw, default)
        return default


MAX_FILE_BYTES = _env_int("KOSHA_MAX_FILE_BYTES", 25 * 1024 * 1024)
MAX_TOTAL_BYTES = _env_int("KOSHA_MAX_TOTAL_BYTES", 1024 * 1024 * 1024)


class KoshaError(ValueError):
    pass


def _default_dir() -> Path:
    env = os.environ.get("KOSHA_DIR")
    return Path(env).expanduser() if env else Path(__file__).resolve().parents[2] / "data" / "kosha"


class KoshaVault:
    def __init__(self, root: Optional[Path] = None,
                 max_bytes: Optional[int] = None,
                 max_total_bytes: Optional[int] = None):
        self.root = (root or _default_dir()).resolve()
        self.max_bytes = MAX_FILE_BYTES if max_bytes is None else max_bytes
        self.max_total_bytes = (MAX_TOTAL_BYTES if max_total_bytes is None
                                else max_total_bytes)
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
            raise KoshaError(
                "KOSHA_FERNET_KEY is set but invalid or cryptography is "
                "unavailable; refusing to start unencrypted") from None

    @property
    def encrypted(self) -> bool:
        return self._fernet is not None

    def _ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.root, 0o700)
        except OSError:
            pass

    def _resolve(self, name: str) -> Path:
        if not isinstance(name, str) or not name or "\x00" in name:
            raise KoshaError("invalid file name")
        parts = PurePosixPath(name.replace("\\", "/")).parts
        if any(part.startswith(".") for part in parts):
            raise KoshaError("reserved file name")
        if name.endswith(".tmp"):
            raise KoshaError("reserved file name")
        target = (self.root / name).resolve()
        if target != self.root and self.root not in target.parents:
            raise KoshaError("path escapes vault")
        if target == self.root:
            raise KoshaError("invalid file name")
        return target

    def _key(self, target: Path) -> str:
        return target.relative_to(self.root).as_posix()

    def _index_path(self) -> Path:
        return self.root / _INDEX_NAME

    @staticmethod
    def _valid_meta(key: Any, meta: Any) -> bool:
        if not isinstance(key, str) or not isinstance(meta, dict):
            return False
        if meta.get("name") != key:
            return False
        parts = PurePosixPath(key).parts
        if not parts or any(p.startswith(".") or p in ("", "..") for p in parts):
            return False
        if PurePosixPath(key).as_posix() != key:
            return False
        size = meta.get("size")
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            return False
        if not _SHA_RE.match(str(meta.get("sha256", ""))):
            return False
        if not isinstance(meta.get("encrypted"), bool):
            return False
        updated = meta.get("updated_at")
        if not isinstance(updated, (int, float)) or isinstance(updated, bool):
            return False
        return True

    def _load_index(self) -> Dict[str, Any]:
        p = self._index_path()
        if not p.exists():
            return {}
        try:
            raw = json.loads(p.read_text())
        except Exception:
            logger.warning("kosha index unreadable; treating as empty")
            return {}
        if not isinstance(raw, dict):
            logger.warning("kosha index is not an object; treating as empty")
            return {}
        return {k: v for k, v in raw.items() if self._valid_meta(k, v)}

    def _save_index(self, idx: Dict[str, Any]) -> None:
        self._ensure()
        tmp = self.root / f".kosha-tmp-{uuid.uuid4().hex}"
        try:
            tmp.write_text(json.dumps(idx, indent=2, sort_keys=True))
            os.chmod(tmp, 0o600)
            tmp.replace(self._index_path())
        finally:
            if tmp.exists():
                tmp.unlink()

    def _ensure_parent(self, target: Path) -> None:
        rel = target.parent.relative_to(self.root)
        current = self.root
        for part in rel.parts:
            current = current / part
            if current.exists() and not current.is_dir():
                raise KoshaError("parent path is not a directory")
            current.mkdir(exist_ok=True)
            try:
                os.chmod(current, 0o700)
            except OSError:
                pass

    def put(self, name: str, data: bytes) -> Dict[str, Any]:
        if len(data) > self.max_bytes:
            raise KoshaError(f"file exceeds size limit ({self.max_bytes} bytes)")
        with self._lock:
            self._ensure()
            target = self._resolve(name)
            key = self._key(target)
            idx = self._load_index()
            total = sum(m["size"] for k, m in idx.items() if k != key)
            if total + len(data) > self.max_total_bytes:
                raise KoshaError(
                    f"vault quota exceeded ({self.max_total_bytes} bytes total)")
            try:
                self._ensure_parent(target)
            except KoshaError:
                raise
            except OSError:
                raise KoshaError("cannot create parent directory") from None
            stored = self._fernet.encrypt(data) if self._fernet else data
            tmp = target.parent / f".kosha-tmp-{uuid.uuid4().hex}"
            try:
                tmp.write_bytes(stored)
                os.chmod(tmp, 0o600)
                tmp.replace(target)
            finally:
                if tmp.exists():
                    tmp.unlink()
            meta = {"name": key, "size": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "encrypted": self.encrypted, "updated_at": time.time()}
            idx[key] = meta
            self._save_index(idx)
            return dict(meta)

    def get(self, name: str) -> bytes:
        target = self._resolve(name)
        if not target.is_file():
            raise KoshaError("not found")
        raw = target.read_bytes()
        meta = self._load_index().get(self._key(target), {})
        if self._fernet and meta.get("encrypted"):
            try:
                data = self._fernet.decrypt(raw)
            except Exception:
                raise KoshaError("decryption failed") from None
        else:
            data = raw
        if meta.get("sha256") and hashlib.sha256(data).hexdigest() != meta["sha256"]:
            raise KoshaError("integrity check failed: sha256 mismatch")
        return data

    def list(self) -> List[Dict[str, Any]]:
        return sorted((dict(m) for m in self._load_index().values()),
                      key=lambda m: m["name"])

    def delete(self, name: str) -> bool:
        with self._lock:
            target = self._resolve(name)
            existed = target.is_file()
            if existed:
                target.unlink()
            idx = self._load_index()
            if idx.pop(self._key(target), None) is not None:
                self._save_index(idx)
                existed = True
            return existed

    def status(self) -> Dict[str, Any]:
        return {"exists": self.root.exists(),
                "files": len(self._load_index()) if self.root.exists() else 0,
                "encrypted": self.encrypted,
                "encryption_note": "Fernet at rest" if self.encrypted else
                    "plaintext; protected by 0600/0700 permissions only "
                    "(set KOSHA_FERNET_KEY to encrypt)",
                "max_file_bytes": self.max_bytes,
                "max_total_bytes": self.max_total_bytes}


kosha_vault = KoshaVault()
