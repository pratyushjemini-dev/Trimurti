"""
Krīya System, Application & Diagnostic Tools.
Provides application lifecycle control, URL opening, Apple Music control,
system state inspection, process inspection, and network port checking.
"""

import socket
import subprocess
from typing import Dict, Any, Optional
from app.services.computer import computer_adapter


def open_application(application: str, path: Optional[str] = None) -> Dict[str, Any]:
    """Launch or focus an application on the Mac, optionally with a target path."""
    return computer_adapter.open_application(application, path=path)


def close_application(application: str) -> Dict[str, Any]:
    """Gracefully close an application on the Mac."""
    return computer_adapter.close_application(application)


def focus_application(application: str) -> Dict[str, Any]:
    """Bring an application to the foreground on the Mac."""
    return computer_adapter.focus_application(application)


def get_active_application() -> Dict[str, Any]:
    """Query the frontmost application process currently visible on the Mac."""
    return computer_adapter.get_active_application()


def open_url(url: str) -> Dict[str, Any]:
    """Open an authorized HTTP or HTTPS URL in the default browser."""
    return computer_adapter.open_url(url)


def control_apple_music(action: str, track: Optional[str] = None) -> Dict[str, Any]:
    """Control Apple Music playback and return actual verified player state."""
    return computer_adapter.control_apple_music(action=action, track=track)


def get_system_state() -> Dict[str, Any]:
    """Get current host platform, active application, and system state."""
    return computer_adapter.get_system_state()


def check_process_running(process_name: str) -> Dict[str, Any]:
    """Check if a specific process is currently running on the system."""
    if not process_name or not str(process_name).strip():
        return {"success": False, "error": "Process name cannot be empty."}

    clean_proc = str(process_name).strip()
    try:
        proc = subprocess.run(
            ["/usr/bin/pgrep", "-f", clean_proc],
            capture_output=True,
            text=True,
            timeout=5,
            shell=False,
        )
        pids = [p.strip() for p in proc.stdout.strip().splitlines() if p.strip()]
        is_running = (proc.returncode == 0 and len(pids) > 0)

        if is_running:
            msg = f"Process '{clean_proc}' is running (PID(s): {', '.join(pids[:5])})."
        else:
            msg = f"Process '{clean_proc}' is not currently running."

        return {
            "success": True,
            "process_name": clean_proc,
            "is_running": is_running,
            "pids": pids[:10],
            "message": msg,
        }
    except Exception as e:
        return {"success": False, "process_name": clean_proc, "error": str(e)}


def check_service_port(port: int, host: str = "127.0.0.1") -> Dict[str, Any]:
    """Check whether a TCP port is open and listening locally."""
    try:
        port_num = int(port)
        if port_num < 1 or port_num > 65535:
            return {"success": False, "error": f"Invalid port number: {port}"}

        target_host = host.strip() if host and str(host).strip() else "127.0.0.1"
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(1.5)
        result = sock.connect_ex((target_host, port_num))
        sock.close()

        is_open = (result == 0)
        return {
            "success": True,
            "host": target_host,
            "port": port_num,
            "is_listening": is_open,
            "message": f"Port {port_num} on {target_host} is {'actively listening / online' if is_open else 'not responding / port closed'}.",
        }
    except Exception as e:
        return {"success": False, "port": port, "error": str(e)}
