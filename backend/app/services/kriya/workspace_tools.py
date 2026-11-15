"""
Krīya Workspace & Filesystem Tools.
Provides sandboxed directory listing, file read/write/delete/move,
and validated development command execution under ActionPolicy constraints.
"""

import os
import shutil
import shlex
import subprocess
from typing import Dict, Any, Optional
from app.services.action_policy import action_policy


def list_directory(path: Optional[str] = None) -> Dict[str, Any]:
    """List directory contents within the authorized workspace or sandbox."""
    target_path = path or action_policy.sandbox_dir
    is_safe, canonical, err = action_policy.validate_path_sandbox(str(target_path))
    if not is_safe:
        return {"success": False, "error": err, "status": "blocked"}

    if not os.path.exists(canonical):
        return {"success": False, "error": f"Directory '{target_path}' does not exist."}
    if not os.path.isdir(canonical):
        return {"success": False, "error": f"Path '{target_path}' is not a directory."}

    try:
        entries = []
        for name in sorted(os.listdir(canonical)):
            if name in (".env", ".git", ".ssh"):
                continue
            entry_path = os.path.join(canonical, name)
            is_dir = os.path.isdir(entry_path)
            size = os.path.getsize(entry_path) if not is_dir else 0
            entries.append({"name": name, "is_directory": is_dir, "size_bytes": size})

        return {
            "success": True,
            "path": target_path,
            "canonical_path": canonical,
            "count": len(entries),
            "entries": entries[:100],
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def read_file(path: str, max_bytes: Optional[int] = 16384) -> Dict[str, Any]:
    """Read file content safely from within the authorized workspace or sandbox."""
    is_safe, canonical, err = action_policy.validate_path_sandbox(path)
    if not is_safe:
        return {"success": False, "error": err, "status": "blocked"}

    if not os.path.exists(canonical):
        return {"success": False, "error": f"File '{path}' does not exist."}
    if os.path.isdir(canonical):
        return {"success": False, "error": f"Path '{path}' is a directory, not a file."}

    limit = 16384
    if max_bytes is not None:
        try:
            limit = min(int(max_bytes), 65536)
        except (ValueError, TypeError):
            limit = 16384

    try:
        with open(canonical, "r", encoding="utf-8", errors="replace") as f:
            content = f.read(limit)
        return {
            "success": True,
            "path": path,
            "canonical_path": canonical,
            "size_bytes": os.path.getsize(canonical),
            "content": content,
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def create_file(path: str, content: str = "") -> Dict[str, Any]:
    """Create or overwrite a file within the authorized workspace or sandbox."""
    is_safe, canonical, err = action_policy.validate_path_sandbox(path)
    if not is_safe:
        return {"success": False, "error": err, "status": "blocked"}

    try:
        parent = os.path.dirname(canonical)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(canonical, "w", encoding="utf-8") as f:
            f.write(content or "")
        return {
            "success": True,
            "path": path,
            "canonical_path": canonical,
            "size_bytes": len(content or ""),
            "message": f"Successfully created file at {path}.",
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def create_folder(path: str) -> Dict[str, Any]:
    """Create a folder within the authorized workspace or sandbox."""
    is_safe, canonical, err = action_policy.validate_path_sandbox(path)
    if not is_safe:
        return {"success": False, "error": err, "status": "blocked"}

    try:
        os.makedirs(canonical, exist_ok=True)
        return {
            "success": True,
            "path": path,
            "canonical_path": canonical,
            "message": f"Successfully created directory at {path}.",
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def move_file(source: str, destination: str) -> Dict[str, Any]:
    """Move or rename a file within the authorized workspace or sandbox."""
    is_safe_src, src_canonical, err_src = action_policy.validate_path_sandbox(source)
    if not is_safe_src:
        return {"success": False, "error": err_src, "status": "blocked"}

    is_safe_dst, dst_canonical, err_dst = action_policy.validate_path_sandbox(destination)
    if not is_safe_dst:
        return {"success": False, "error": err_dst, "status": "blocked"}

    if not os.path.exists(src_canonical):
        return {"success": False, "error": f"Source path '{source}' does not exist."}

    try:
        dst_parent = os.path.dirname(dst_canonical)
        if dst_parent:
            os.makedirs(dst_parent, exist_ok=True)
        shutil.move(src_canonical, dst_canonical)
        return {
            "success": True,
            "source": source,
            "destination": destination,
            "message": f"Moved '{source}' to '{destination}'.",
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def delete_file(path: str) -> Dict[str, Any]:
    """Delete a file within the authorized workspace or sandbox."""
    is_safe, canonical, err = action_policy.validate_path_sandbox(path)
    if not is_safe:
        return {"success": False, "error": err, "status": "blocked"}

    if not os.path.exists(canonical):
        return {"success": False, "error": f"File '{path}' does not exist."}
    if os.path.isdir(canonical):
        return {"success": False, "error": f"Path '{path}' is a directory. Folder deletion requires careful handling."}

    try:
        os.remove(canonical)
        return {
            "success": True,
            "path": path,
            "canonical_path": canonical,
            "message": f"Successfully deleted file at {path}.",
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def run_development_command(command: str) -> Dict[str, Any]:
    """Run an authorized development command from the allowlist."""
    is_allowed, err = action_policy.validate_command(command)
    if not is_allowed:
        return {"success": False, "error": err, "status": "blocked"}

    try:
        cmd_args = shlex.split(command.strip())
        proc = subprocess.run(
            cmd_args,
            cwd=action_policy.workspace_root,
            capture_output=True,
            text=True,
            timeout=25,
            shell=False,
        )
        return {
            "success": proc.returncode == 0,
            "command": command,
            "stdout": proc.stdout[:8000],
            "stderr": proc.stderr[:4000],
            "exit_code": proc.returncode,
            "message": f"Command finished with exit code {proc.returncode}.",
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "command": command, "error": "Command timed out after 25s"}
    except Exception as e:
        return {"success": False, "command": command, "error": str(e)}
