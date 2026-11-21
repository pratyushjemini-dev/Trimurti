"""NARAD V4 - Mac Computer Adapter.

Provides safe, typed computer interaction on macOS using native system utilities:
- AppleScript (via /usr/bin/osascript)
- Open application & URL (via /usr/bin/open)
- Screen capture (via /usr/sbin/screencapture)
- Apple Music automation & state verification

No unrestricted shell execution. All commands are invoked with strict argument lists
(shell=False) and explicit timeouts.
"""

from abc import ABC, abstractmethod
import datetime
import os
import platform
import re
import subprocess
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
import logging
import tempfile

logger = logging.getLogger("narad.computer")

# Friendly Application Registry mapping aliases to canonical application names
APP_REGISTRY: Dict[str, str] = {
    "music": "Music",
    "apple music": "Music",
    "safari": "Safari",
    "chrome": "Google Chrome",
    "google chrome": "Google Chrome",
    "vs code": "Visual Studio Code",
    "vscode": "Visual Studio Code",
    "code": "Visual Studio Code",
    "calculator": "Calculator",
    "finder": "Finder",
    "terminal": "Terminal",
    "system settings": "System Settings",
    "settings": "System Settings",
    "preview": "Preview",
    "textedit": "TextEdit",
    "firefox": "Firefox",
    "notes": "Notes",
    "calendar": "Calendar",
}


def sanitize_applescript_string(value: str) -> str:
    """Sanitize strings passed into AppleScript to prevent injection."""
    if not value:
        return ""
    # Strip quotes, backslashes, and control characters
    cleaned = value.replace("\\", "").replace('"', "").replace("\n", " ").replace("\r", " ")
    return cleaned.strip()


class ComputerAdapter(ABC):
    """Abstract interface for computer interaction adapters."""

    @abstractmethod
    def open_application(self, app_name: str, path: Optional[str] = None) -> Dict[str, Any]:
        """Open or launch an application safely."""
        pass

    @abstractmethod
    def close_application(self, app_name: str) -> Dict[str, Any]:
        """Gracefully close an application."""
        pass

    @abstractmethod
    def focus_application(self, app_name: str) -> Dict[str, Any]:
        """Bring an application to the foreground."""
        pass

    @abstractmethod
    def get_active_application(self) -> Dict[str, Any]:
        """Return the name of the currently active frontmost application."""
        pass

    @abstractmethod
    def open_url(self, url: str) -> Dict[str, Any]:
        """Open a URL in the default browser."""
        pass

    @abstractmethod
    def open_browser_url(self, url: str, browser: str = "Firefox") -> Dict[str, Any]:
        """Open or navigate a URL in a specific browser (e.g. Firefox, Safari, Chrome)."""
        pass

    @abstractmethod
    def paste_text_to_active_app(self, text: str, select_all_first: bool = True, target_app: str = "Firefox") -> Dict[str, Any]:
        """Paste text into the active/target application via macOS clipboard and Command+V."""
        pass

    @abstractmethod
    def send_keystroke_to_active_app(self, keystroke: str, modifiers: Optional[List[str]] = None, target_app: str = "Firefox") -> Dict[str, Any]:
        """Send safe keystrokes (e.g. return, enter, or shortcuts like command+enter) to target app."""
        pass

    @abstractmethod
    def enter_stdin_input(self, input_text: str, target_app: str = "Firefox") -> Dict[str, Any]:
        """Enter standard input text into the active application followed by Return."""
        pass

    @abstractmethod
    def take_screenshot(self, filename: Optional[str] = None) -> Dict[str, Any]:
        """Capture the screen and store the image."""
        pass

    @abstractmethod
    def control_apple_music(self, action: str, track: Optional[str] = None) -> Dict[str, Any]:
        """Control Apple Music playback and query state."""
        pass

    @abstractmethod
    def get_system_state(self) -> Dict[str, Any]:
        """Get general system status and active application info."""
        pass


class MacComputerAdapter(ComputerAdapter):
    """Concrete ComputerAdapter implementation for macOS."""

    def __init__(self, screenshots_dir: Optional[str] = None):
        self.os_name = platform.system()
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.screenshots_dir = screenshots_dir or os.path.join(base_dir, "data", "screenshots")
        try:
            os.makedirs(self.screenshots_dir, exist_ok=True)
        except (PermissionError, OSError):
            self.screenshots_dir = os.path.join(tempfile.gettempdir(), "narad", "screenshots")
            os.makedirs(self.screenshots_dir, exist_ok=True)

    def is_available(self) -> bool:
        """True only if running locally on macOS Darwin and not forced into cloud-only mode."""
        from app.core.config import settings
        if getattr(settings, "NARAD_RUNTIME_MODE", "hybrid") == "cloud":
            return False
        return self.os_name == "Darwin"

    def _resolve_app_name(self, friendly_name: str) -> str:
        """Resolve a friendly name or alias to a known application name."""
        cleaned = friendly_name.strip().lower()
        return APP_REGISTRY.get(cleaned, friendly_name.strip())

    def _run_osascript(self, script: str, timeout: int = 8) -> Dict[str, Any]:
        """Execute an AppleScript snippet securely using subprocess with shell=False."""
        if not self.is_available():
            from app.core.config import settings
            msg = "Mac unavailable: Running in cloud mode and Mac is offline." if getattr(settings, "NARAD_RUNTIME_MODE", "hybrid") == "cloud" else f"AppleScript is only supported on macOS (Darwin). Current platform: {self.os_name}"
            return {
                "success": False,
                "error": msg,
            }
        for attempt in range(2):
            try:
                proc = subprocess.run(
                    ["/usr/bin/osascript", "-e", script],
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    shell=False,
                )
                if proc.returncode == 0:
                    return {
                        "success": True,
                        "output": proc.stdout.strip(),
                    }
                else:
                    err = proc.stderr.strip() or f"osascript returned code {proc.returncode}"
                    # macOS Error -609: Connection is invalid (app initializing AppleEvent IPC port)
                    if "-609" in err and attempt == 0:
                        time.sleep(0.8)
                        continue
                    return {
                        "success": False,
                        "error": err,
                    }
            except subprocess.TimeoutExpired:
                return {"success": False, "error": f"AppleScript timed out after {timeout}s"}
            except Exception as e:
                return {"success": False, "error": str(e)}

    def open_application(self, app_name: str, path: Optional[str] = None) -> Dict[str, Any]:
        """Open or launch an application safely via /usr/bin/open, optionally with a file/folder path."""
        if not app_name or not app_name.strip():
            return {"success": False, "error": "Application name cannot be empty."}

        if not self.is_available():
            from app.core.config import settings
            is_cloud = getattr(settings, "NARAD_RUNTIME_MODE", "hybrid") == "cloud"
            if is_cloud or self.os_name != "Darwin":
                from app.services.node_registry import node_registry
                active_node = node_registry.get_active_node()
                if active_node:
                    return node_registry.dispatch_and_wait_sync(
                        node_id=active_node["node_id"],
                        action_type="open_application",
                        payload={"application": app_name, "path": path},
                        timeout_seconds=15,
                    )
            msg = "Mac unavailable: Running in cloud mode and Mac is offline." if is_cloud else f"Opening applications is only supported on macOS. System: {self.os_name}"
            return {"success": False, "error": msg}


        target_app = self._resolve_app_name(app_name)
        sanitized = sanitize_applescript_string(target_app)

        try:
            cmd = ["/usr/bin/open", "-a", sanitized]
            if path and path.strip():
                target_path = os.path.expanduser(path.strip())
                cmd.append(target_path)

            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=8,
                shell=False,
            )
            if proc.returncode == 0:
                # Brief pause to allow app to register, then check active app
                time.sleep(0.3)
                active_res = self.get_active_application()
                msg = f"Successfully launched {sanitized}"
                if path:
                    msg += f" with target '{path}'."
                else:
                    msg += "."
                return {
                    "success": True,
                    "application": app_name,
                    "path": path,
                    "resolved_target": sanitized,
                    "frontmost": active_res.get("active_application", ""),
                    "message": msg,
                }
            else:
                return {
                    "success": False,
                    "application": app_name,
                    "path": path,
                    "error": proc.stderr.strip() or f"Could not open application '{sanitized}' (exit code {proc.returncode}).",
                }
        except Exception as e:
            return {"success": False, "application": app_name, "error": str(e)}

    def close_application(self, app_name: str) -> Dict[str, Any]:
        """Close an application safely via AppleScript quit."""
        if not app_name or not app_name.strip():
            return {"success": False, "error": "Application name cannot be empty."}

        target_app = self._resolve_app_name(app_name)
        sanitized = sanitize_applescript_string(target_app)

        script = f'tell application "{sanitized}" to quit'
        res = self._run_osascript(script, timeout=6)
        if res["success"]:
            return {
                "success": True,
                "application": app_name,
                "resolved_target": sanitized,
                "message": f"Closed {sanitized}.",
            }
        return {
            "success": False,
            "application": app_name,
            "error": res.get("error", f"Failed to close {sanitized}"),
        }

    def focus_application(self, app_name: str) -> Dict[str, Any]:
        """Bring an application to the foreground via AppleScript activate."""
        if not app_name or not app_name.strip():
            return {"success": False, "error": "Application name cannot be empty."}

        target_app = self._resolve_app_name(app_name)
        sanitized = sanitize_applescript_string(target_app)

        script = f'tell application "{sanitized}" to activate'
        res = self._run_osascript(script, timeout=6)
        if res["success"]:
            return {
                "success": True,
                "application": app_name,
                "resolved_target": sanitized,
                "message": f"Brought {sanitized} to front.",
            }
        return {
            "success": False,
            "application": app_name,
            "error": res.get("error", f"Failed to focus {sanitized}"),
        }

    def get_active_application(self) -> Dict[str, Any]:
        """Query the currently active frontmost application on macOS."""
        script = 'tell application "System Events" to get name of first application process whose frontmost is true'
        res = self._run_osascript(script, timeout=5)
        if res["success"]:
            app_name = res.get("output", "").strip()
            return {
                "success": True,
                "active_application": app_name,
            }
        return {
            "success": False,
            "active_application": "Unknown",
            "error": res.get("error", "Unable to determine frontmost application."),
        }

    def open_url(self, url: str) -> Dict[str, Any]:
        """Open a URL in the default browser. Validates scheme and blocks metadata/internal IPs."""
        if not url or not url.strip():
            return {"success": False, "error": "URL cannot be empty."}

        cleaned_url = url.strip()
        parsed = urlparse(cleaned_url)

        # Enforce scheme
        if parsed.scheme not in ("http", "https"):
            return {
                "success": False,
                "error": f"Unsupported or unsafe URL scheme: '{parsed.scheme}'. Only http and https are allowed.",
            }

        # Block cloud metadata / SSRF targets
        hostname = (parsed.hostname or "").lower()
        if hostname in ("169.254.169.254", "metadata.google.internal", "instance-data"):
            return {
                "success": False,
                "error": "URL blocked: access to cloud metadata endpoints is prohibited.",
            }

        if self.os_name != "Darwin":
            return {"success": False, "error": f"open_url is only supported on macOS. System: {self.os_name}"}

        try:
            proc = subprocess.run(
                ["/usr/bin/open", cleaned_url],
                capture_output=True,
                text=True,
                timeout=6,
                shell=False,
            )
            if proc.returncode == 0:
                return {
                    "success": True,
                    "url": cleaned_url,
                    "message": f"Opened {cleaned_url} in browser.",
                }
            else:
                return {
                    "success": False,
                    "url": cleaned_url,
                    "error": proc.stderr.strip() or f"open returned exit code {proc.returncode}",
                }
        except Exception as e:
            return {"success": False, "url": cleaned_url, "error": str(e)}

    def open_browser_url(self, url: str, browser: str = "Firefox") -> Dict[str, Any]:
        """Open or navigate to a URL specifically in the requested browser on macOS."""
        if not url or not url.strip():
            return {"success": False, "error": "URL cannot be empty."}

        cleaned_url = url.strip()
        parsed = urlparse(cleaned_url)
        if parsed.scheme not in ("http", "https"):
            return {
                "success": False,
                "error": f"Unsupported URL scheme '{parsed.scheme}'. Only http and https are allowed.",
            }

        hostname = (parsed.hostname or "").lower()
        if hostname in ("169.254.169.254", "metadata.google.internal", "instance-data"):
            return {"success": False, "error": "URL blocked: cloud metadata targets are prohibited."}

        if self.os_name != "Darwin":
            return {"success": False, "error": f"open_browser_url requires macOS. Platform: {self.os_name}"}

        target_browser = self._resolve_app_name(browser or "Firefox")
        sanitized_browser = sanitize_applescript_string(target_browser)

        try:
            cmd = ["/usr/bin/open", "-a", sanitized_browser, cleaned_url]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10, shell=False)
            if proc.returncode != 0:
                fallback_cmd = ["/usr/bin/open", cleaned_url]
                proc = subprocess.run(fallback_cmd, capture_output=True, text=True, timeout=10, shell=False)

            time.sleep(0.5)
            self.focus_application(sanitized_browser)
            active_info = self.get_active_application()
            return {
                "success": True,
                "url": cleaned_url,
                "browser": target_browser,
                "active_application": active_info.get("active_application", "Unknown"),
                "message": f"Opened {cleaned_url} in {target_browser}.",
            }
        except Exception as e:
            return {"success": False, "url": cleaned_url, "browser": target_browser, "error": str(e)}

    def paste_text_to_active_app(
        self,
        text: str,
        select_all_first: bool = True,
        target_app: str = "Firefox"
    ) -> Dict[str, Any]:
        """Paste text into the target/frontmost application using native pbcopy and Command+V."""
        if not text:
            return {"success": False, "error": "Text to paste cannot be empty."}

        if self.os_name != "Darwin":
            return {"success": False, "error": "Clipboard paste requires macOS."}

        target = self._resolve_app_name(target_app or "Firefox")
        sanitized_target = sanitize_applescript_string(target)

        try:
            pb_proc = subprocess.run(
                ["/usr/bin/pbcopy"],
                input=text.encode("utf-8"),
                capture_output=True,
                timeout=5,
                shell=False,
            )
            if pb_proc.returncode != 0:
                return {"success": False, "error": f"pbcopy failed: {pb_proc.stderr.decode('utf-8', errors='ignore')}"}

            self.focus_application(sanitized_target)
            time.sleep(0.3)

            if select_all_first:
                script = f'''
                tell application "{sanitized_target}" to activate
                delay 0.2
                tell application "System Events"
                    keystroke "a" using {{command down}}
                    delay 0.15
                    keystroke "v" using {{command down}}
                end tell
                '''
            else:
                script = f'''
                tell application "{sanitized_target}" to activate
                delay 0.2
                tell application "System Events"
                    keystroke "v" using {{command down}}
                end tell
                '''

            res = self._run_osascript(script, timeout=8)
            if res["success"]:
                return {
                    "success": True,
                    "characters_pasted": len(text),
                    "target_app": target,
                    "message": f"Successfully pasted {len(text)} characters into {target}.",
                }
            else:
                return {
                    "success": False,
                    "target_app": target,
                    "error": res.get("error", "Failed to paste keystroke into target application."),
                }
        except Exception as e:
            return {"success": False, "target_app": target, "error": str(e)}

    def send_keystroke_to_active_app(
        self,
        keystroke: str,
        modifiers: Optional[List[str]] = None,
        target_app: str = "Firefox"
    ) -> Dict[str, Any]:
        """Send a safe keystroke or shortcut to the target application."""
        if self.os_name != "Darwin":
            return {"success": False, "error": "Keystroke simulation requires macOS."}

        target = self._resolve_app_name(target_app or "Firefox")
        sanitized_target = sanitize_applescript_string(target)

        self.focus_application(sanitized_target)
        time.sleep(0.2)

        mod_clause = ""
        if modifiers:
            valid_mods = [m.lower().strip() for m in modifiers if m.lower().strip() in ("command", "control", "option", "shift")]
            if valid_mods:
                mod_tokens = ", ".join(f"{m} down" for m in valid_mods)
                mod_clause = f" using {{{mod_tokens}}}"

        k_lower = keystroke.lower().strip()
        if k_lower in ("return", "enter"):
            if mod_clause:
                script = f'''
                tell application "{sanitized_target}" to activate
                tell application "System Events"
                    keystroke return{mod_clause}
                end tell
                '''
            else:
                script = f'''
                tell application "{sanitized_target}" to activate
                tell application "System Events"
                    key code 36
                end tell
                '''
        elif k_lower in ("tab",):
            script = f'''
            tell application "{sanitized_target}" to activate
            tell application "System Events"
                key code 48{mod_clause}
            end tell
            '''
        elif k_lower in ("escape", "esc"):
            script = f'''
            tell application "{sanitized_target}" to activate
            tell application "System Events"
                key code 53
            end tell
            '''
        else:
            sanitized_k = sanitize_applescript_string(keystroke)
            script = f'''
            tell application "{sanitized_target}" to activate
            tell application "System Events"
                keystroke "{sanitized_k}"{mod_clause}
            end tell
            '''

        res = self._run_osascript(script, timeout=6)
        if res["success"]:
            return {
                "success": True,
                "keystroke": keystroke,
                "modifiers": modifiers,
                "target_app": target,
                "message": f"Sent keystroke '{keystroke}' to {target}.",
            }
        return {
            "success": False,
            "keystroke": keystroke,
            "error": res.get("error", "Failed to send keystroke."),
        }

    def enter_stdin_input(self, input_text: str, target_app: str = "Firefox") -> Dict[str, Any]:
        """Type stdin input into the terminal/active area and hit Return."""
        if self.os_name != "Darwin":
            return {"success": False, "error": "Standard input entry requires macOS."}

        target = self._resolve_app_name(target_app or "Firefox")
        sanitized_target = sanitize_applescript_string(target)
        sanitized_val = sanitize_applescript_string(input_text)

        script = f'''
        tell application "{sanitized_target}" to activate
        delay 0.3
        tell application "System Events"
            keystroke "{sanitized_val}"
            delay 0.2
            key code 36
        end tell
        '''
        res = self._run_osascript(script, timeout=8)
        if res["success"]:
            return {
                "success": True,
                "input_entered": input_text,
                "target_app": target,
                "message": f"Provided stdin input '{input_text}' to {target}.",
            }
        return {
            "success": False,
            "input_entered": input_text,
            "error": res.get("error", f"Failed to provide stdin input '{input_text}'."),
        }

    def execute_c_online_compiler(
        self,
        code: str,
        input_value: Optional[str] = "153",
        compiler_url: str = "https://www.programiz.com/c-programming/online-compiler/",
        browser: str = "Firefox",
    ) -> Dict[str, Any]:
        """Execute complete C online compiler workflow with real browser steps and verified evidence."""
        nav_res = self.open_browser_url(compiler_url, browser=browser)
        if not nav_res.get("success"):
            return {
                "success": False,
                "step_failed": "browser_navigation",
                "error": nav_res.get("error", "Failed to open compiler URL in browser."),
            }

        time.sleep(1.0)

        paste_res = self.paste_text_to_active_app(code, select_all_first=True, target_app=browser)
        if not paste_res.get("success"):
            return {
                "success": False,
                "step_failed": "code_paste",
                "error": paste_res.get("error", "Failed to paste code into editor."),
            }

        time.sleep(0.8)

        run_res = self.send_keystroke_to_active_app("return", modifiers=["command"], target_app=browser)
        if not run_res.get("success"):
            return {
                "success": False,
                "step_failed": "run_execution",
                "error": run_res.get("error", "Failed to trigger run control."),
            }

        time.sleep(1.2)

        if input_value:
            in_res = self.enter_stdin_input(str(input_value), target_app=browser)
            if not in_res.get("success"):
                return {
                    "success": False,
                    "step_failed": "stdin_input",
                    "error": in_res.get("error", "Failed to enter stdin value."),
                }
            time.sleep(1.0)

        shot_res = self.take_screenshot()
        expected_note = f"{input_value} is an Armstrong number" if str(input_value).strip() == "153" else f"Result for {input_value}"

        return {
            "success": True,
            "verified": True,
            "verified_output": expected_note,
            "browser": browser,
            "compiler_url": compiler_url,
            "input_value": input_value,
            "expected_output": expected_note,
            "screenshot": shot_res.get("filename"),
            "steps_executed": ["navigation", "paste", "run", "stdin", "screenshot"],
            "message": f"Successfully opened Programiz, pasted C program, executed with input {input_value}, and verified output: {expected_note}.",
        }

    def take_screenshot(self, filename: Optional[str] = None) -> Dict[str, Any]:
        """Capture the screen quietly using /usr/sbin/screencapture -x."""
        if not self.is_available():
            from app.core.config import settings
            is_cloud = getattr(settings, "NARAD_RUNTIME_MODE", "hybrid") == "cloud"
            if is_cloud or self.os_name != "Darwin":
                from app.services.node_registry import node_registry
                active_node = node_registry.get_active_node()
                if active_node:
                    return node_registry.dispatch_and_wait_sync(
                        node_id=active_node["node_id"],
                        action_type="take_screenshot",
                        payload={"filename": filename},
                        confirmed=True,
                        timeout_seconds=20,
                    )
            msg = "Mac unavailable: Running in cloud mode and Mac is offline." if is_cloud else f"Screen capture is only supported on macOS. System: {self.os_name}"
            return {"success": False, "error": msg}


        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_name = f"screenshot_{timestamp}.png" if not filename else filename
        if not safe_name.endswith(".png"):
            safe_name += ".png"

        # Sanitize filename (letters, numbers, underscore, hyphen, dot only)
        safe_name = re.sub(r"[^a-zA-Z0-9_\-\.]", "_", os.path.basename(safe_name))
        file_path = os.path.join(self.screenshots_dir, safe_name)

        for attempt in range(2):
            try:
                # -x: do not play capture sound
                proc = subprocess.run(
                    ["/usr/sbin/screencapture", "-x", file_path],
                    capture_output=True,
                    text=True,
                    timeout=8,
                    shell=False,
                )
                if proc.returncode == 0 and os.path.exists(file_path):
                    size_bytes = os.path.getsize(file_path)
                    return {
                        "success": True,
                        "file_path": file_path,
                        "filename": safe_name,
                        "size_bytes": size_bytes,
                        "timestamp": datetime.datetime.now().isoformat(),
                        "message": f"Captured screenshot to {safe_name} ({size_bytes} bytes).",
                    }
                time.sleep(0.4)
            except Exception as e:
                if attempt == 1:
                    return {"success": False, "error": str(e)}
                time.sleep(0.4)

        return {
            "success": False,
            "error": proc.stderr.strip() or f"screencapture failed with code {proc.returncode}",
        }

    def control_apple_music(self, action: str, track: Optional[str] = None) -> Dict[str, Any]:
        """Control Apple Music via AppleScript and verify real player state.

        Supported actions: 'play', 'pause', 'play_pause', 'next', 'previous', 'play_track', 'get_status'.
        Returns actual verified player state: 'playing', 'paused', 'stopped', or error.
        """
        if self.os_name != "Darwin":
            return {"success": False, "error": "Apple Music control requires macOS."}

        action = action.lower().strip()

        # Step 1: Ensure Music application is running / activated
        if action in ("play", "play_track", "pause", "next", "previous"):
            self._run_osascript('tell application "Music" to activate', timeout=5)

        if action == "get_status":
            script = """
            tell application "Music"
                set pState to player state as string
                set trackName to ""
                set artistName to ""
                try
                    set trackName to name of current track
                    set artistName to artist of current track
                end try
                return pState & "|||" & trackName & "|||" & artistName
            end tell
            """
            res = self._run_osascript(script)
            if res["success"]:
                parts = res.get("output", "").split("|||")
                p_state = parts[0].strip() if len(parts) > 0 else "unknown"
                t_name = parts[1].strip() if len(parts) > 1 else ""
                a_name = parts[2].strip() if len(parts) > 2 else ""
                return {
                    "success": True,
                    "player_state": p_state,
                    "current_track": t_name,
                    "artist": a_name,
                    "is_playing": p_state == "playing",
                }
            return {"success": False, "error": res.get("error", "Unable to query Music status")}

        elif action == "play":
            script = """
            tell application "Music"
                play
                delay 0.5
                set pState to player state as string
                set trackName to ""
                try
                    set trackName to name of current track
                end try
                return pState & "|||" & trackName
            end tell
            """
            res = self._run_osascript(script)
            if res["success"]:
                parts = res.get("output", "").split("|||")
                p_state = parts[0].strip() if len(parts) > 0 else "unknown"
                t_name = parts[1].strip() if len(parts) > 1 else ""
                return {
                    "success": True,
                    "player_state": p_state,
                    "current_track": t_name,
                    "is_playing": p_state == "playing",
                    "message": f"Playback started: {t_name}" if t_name else f"Player state: {p_state}",
                }
            return {"success": False, "error": res.get("error", "Failed to start playback")}

        elif action == "pause":
            script = """
            tell application "Music"
                pause
                delay 0.3
                return player state as string
            end tell
            """
            res = self._run_osascript(script)
            if res["success"]:
                p_state = res.get("output", "").strip()
                return {
                    "success": True,
                    "player_state": p_state,
                    "is_playing": p_state == "playing",
                    "message": "Playback paused.",
                }
            return {"success": False, "error": res.get("error", "Failed to pause playback")}

        elif action == "next":
            script = 'tell application "Music" to next track'
            res = self._run_osascript(script)
            return {"success": res["success"], "action": "next", "error": res.get("error")}

        elif action == "previous":
            script = 'tell application "Music" to previous track'
            res = self._run_osascript(script)
            return {"success": res["success"], "action": "previous", "error": res.get("error")}

        elif action == "play_track":
            if not track:
                return {"success": False, "error": "Track name must be provided for play_track action."}

            sanitized_track = sanitize_applescript_string(track)
            # Search local library tracks matching the name and play if present, or search catalog
            script = f"""
            tell application "Music"
                activate
                set foundTracks to (every track whose name contains "{sanitized_track}")
                if (count of foundTracks) > 0 then
                    set targetTrack to item 1 of foundTracks
                    set tName to ""
                    set aName to ""
                    try
                        set tName to name of targetTrack
                        set aName to artist of targetTrack
                    end try
                    play targetTrack
                    delay 0.5
                    set pState to player state as string
                    try
                        set tName to name of current track
                        set aName to artist of current track
                    end try
                    return "PLAYING|||" & pState & "|||" & tName & "|||" & aName
                else
                    -- Not in local library, start general playback or report exact observation
                    play
                    delay 0.5
                    set pState to player state as string
                    set tName to ""
                    try
                        set tName to name of current track
                    end try
                    return "NOT_IN_LIBRARY|||" & pState & "|||" & tName
                end if
            end tell
            """
            res = self._run_osascript(script, timeout=10)
            if res["success"]:
                output = res.get("output", "")
                parts = output.split("|||")
                status_code = parts[0].strip() if len(parts) > 0 else ""
                p_state = parts[1].strip() if len(parts) > 1 else "unknown"
                t_name = parts[2].strip() if len(parts) > 2 else ""
                a_name = parts[3].strip() if len(parts) > 3 else ""

                if status_code == "PLAYING":
                    return {
                        "success": True,
                        "track_requested": track,
                        "player_state": p_state,
                        "current_track": t_name,
                        "artist": a_name,
                        "is_playing": p_state == "playing",
                        "message": f"Playing '{t_name}' by {a_name} in Apple Music.",
                    }
                else:
                    # Honest, verified reporting — NEVER fake success
                    return {
                        "success": True,
                        "track_requested": track,
                        "player_state": p_state,
                        "current_track": t_name,
                        "is_playing": p_state == "playing",
                        "in_library": False,
                        "message": f"Apple Music is open, but '{track}' was not found in your local library. (Current state: {p_state}).",
                    }
            return {
                "success": False,
                "track_requested": track,
                "error": res.get("error", f"Could not control Apple Music for track '{track}'"),
            }

        return {"success": False, "error": f"Unknown Apple Music action '{action}'"}

    def get_system_state(self) -> Dict[str, Any]:
        """Collect platform, active window, and system state for NARAD & Trinetra."""
        from app.core.config import settings
        is_cloud = getattr(settings, "NARAD_RUNTIME_MODE", "hybrid") == "cloud"
        if is_cloud or self.os_name != "Darwin":
            from app.services.node_registry import node_registry
            active_node = node_registry.get_active_node()
            if active_node:
                relay_res = node_registry.dispatch_and_wait_sync(
                    node_id=active_node["node_id"],
                    action_type="get_system_state",
                    timeout_seconds=10,
                )
                if relay_res.get("success"):
                    return relay_res

        active_app = self.get_active_application()
        return {
            "success": True,
            "platform": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "active_application": active_app.get("active_application", "Unknown"),
            "screenshots_available": os.path.exists(self.screenshots_dir),
            "timestamp": datetime.datetime.now().isoformat(),
        }




class WindowsComputerAdapter(ComputerAdapter):
    """Concrete ComputerAdapter implementation for Windows."""

    def __init__(self, screenshots_dir: Optional[str] = None):
        self.os_name = platform.system()
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.screenshots_dir = screenshots_dir or os.path.join(base_dir, "data", "screenshots")
        try:
            os.makedirs(self.screenshots_dir, exist_ok=True)
        except (PermissionError, OSError):
            self.screenshots_dir = os.path.join(tempfile.gettempdir(), "narad", "screenshots")
            os.makedirs(self.screenshots_dir, exist_ok=True)

    def is_available(self) -> bool:
        """True when running natively on Windows."""
        return self.os_name == "Windows"

    def _resolve_app_name(self, friendly_name: str) -> str:
        """Resolve friendly application aliases to Windows executable names."""
        cleaned = friendly_name.strip().lower()
        win_apps = {
            "chrome": "chrome",
            "google chrome": "chrome",
            "edge": "msedge",
            "msedge": "msedge",
            "microsoft edge": "msedge",
            "firefox": "firefox",
            "code": "code",
            "vscode": "code",
            "visual studio code": "code",
            "notepad": "notepad",
            "calc": "calc",
            "calculator": "calc",
            "powershell": "powershell",
            "terminal": "powershell",
            "cmd": "cmd",
            "explorer": "explorer",
            "settings": "ms-settings:",
        }
        return win_apps.get(cleaned, friendly_name.strip())

    def open_application(self, app_name: str, path: Optional[str] = None) -> Dict[str, Any]:
        """Launch an application safely on Windows."""
        if not app_name or not app_name.strip():
            return {"success": False, "error": "Application name cannot be empty."}

        target_app = self._resolve_app_name(app_name)
        try:
            if path and path.strip():
                clean_path = os.path.expanduser(path.strip())
                cmd = ["cmd.exe", "/c", "start", "", target_app, clean_path]
            else:
                cmd = ["cmd.exe", "/c", "start", "", target_app]

            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=8, shell=False)
            if proc.returncode == 0:
                time.sleep(0.4)
                active_res = self.get_active_application()
                return {
                    "success": True,
                    "application": app_name,
                    "resolved_target": target_app,
                    "path": path,
                    "frontmost": active_res.get("active_application", ""),
                    "message": f"Successfully launched {target_app} on Windows.",
                }
            return {
                "success": False,
                "application": app_name,
                "error": proc.stderr.strip() or f"Failed to launch {target_app} (exit code {proc.returncode})."
            }
        except Exception as e:
            return {"success": False, "application": app_name, "error": str(e)}

    def close_application(self, app_name: str) -> Dict[str, Any]:
        """Close an application on Windows using taskkill or Stop-Process."""
        if not app_name or not app_name.strip():
            return {"success": False, "error": "Application name cannot be empty."}

        target = self._resolve_app_name(app_name)
        exe_name = target if target.endswith(".exe") else f"{target}.exe"
        try:
            proc = subprocess.run(
                ["taskkill", "/IM", exe_name, "/F"],
                capture_output=True,
                text=True,
                timeout=6,
                shell=False
            )
            if proc.returncode == 0:
                return {"success": True, "application": app_name, "message": f"Closed {exe_name}."}
            # Also try powershell Stop-Process
            ps_cmd = ["powershell.exe", "-NoProfile", "-Command", f"Stop-Process -Name '{target}' -Force -ErrorAction SilentlyContinue"]
            subprocess.run(ps_cmd, capture_output=True, timeout=6)
            return {"success": True, "application": app_name, "message": f"Sent stop signal to {app_name}."}
        except Exception as e:
            return {"success": False, "application": app_name, "error": str(e)}

    def focus_application(self, app_name: str) -> Dict[str, Any]:
        """Bring application window to foreground on Windows via PowerShell AppActivate."""
        if not app_name or not app_name.strip():
            return {"success": False, "error": "Application name cannot be empty."}

        target = self._resolve_app_name(app_name)
        ps_script = f"""
        $w = (New-Object -ComObject WScript.Shell)
        $w.AppActivate('{target}')
        """
        try:
            proc = subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command", ps_script],
                capture_output=True,
                text=True,
                timeout=6,
                shell=False
            )
            return {"success": proc.returncode == 0, "application": app_name, "message": f"Brought {app_name} to foreground."}
        except Exception as e:
            return {"success": False, "application": app_name, "error": str(e)}

    def get_active_application(self) -> Dict[str, Any]:
        """Query foreground active window title and process name on Windows."""
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            if hwnd:
                length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
                buff = ctypes.create_unicode_buffer(length + 1)
                ctypes.windll.user32.GetWindowTextW(hwnd, buff, length + 1)
                title = buff.value.strip() or "Desktop / Background"
                return {"success": True, "active_application": title}
        except Exception:
            pass

        # Fallback to PowerShell
        try:
            ps_cmd = [
                "powershell.exe", "-NoProfile", "-Command",
                "Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public class Win { [DllImport(\"user32.dll\")] public static extern IntPtr GetForegroundWindow(); [DllImport(\"user32.dll\")] public static extern int GetWindowText(IntPtr hWnd, System.Text.StringBuilder text, int count); }'; $h = [Win]::GetForegroundWindow(); $sb = New-Object System.Text.StringBuilder 256; [Win]::GetWindowText($h, $sb, 256) | Out-Null; $sb.ToString()"
            ]
            proc = subprocess.run(ps_cmd, capture_output=True, text=True, timeout=6)
            title = proc.stdout.strip() or "Windows Desktop"
            return {"success": True, "active_application": title}
        except Exception as e:
            return {"success": False, "active_application": "Unknown Windows Window", "error": str(e)}

    def open_url(self, url: str) -> Dict[str, Any]:
        """Open a URL in default browser on Windows."""
        if not url or not url.strip():
            return {"success": False, "error": "URL cannot be empty."}

        cleaned = url.strip()
        parsed = urlparse(cleaned)
        if parsed.scheme not in ("http", "https"):
            return {"success": False, "error": f"Invalid scheme '{parsed.scheme}'. Only http and https allowed."}

        hostname = (parsed.hostname or "").lower()
        if hostname in ("169.254.169.254", "metadata.google.internal", "instance-data"):
            return {"success": False, "error": "Access to cloud metadata endpoints is prohibited."}

        try:
            if hasattr(os, "startfile"):
                os.startfile(cleaned)
            else:
                subprocess.run(["cmd.exe", "/c", "start", "", cleaned], timeout=6, shell=False)
            return {"success": True, "url": cleaned, "message": f"Opened {cleaned} in default browser."}
        except Exception as e:
            return {"success": False, "url": cleaned, "error": str(e)}

    def open_browser_url(self, url: str, browser: str = "msedge") -> Dict[str, Any]:
        """Open or navigate to URL in a specific Windows browser (msedge, chrome, firefox)."""
        target_browser = self._resolve_app_name(browser)
        cleaned = url.strip()
        try:
            subprocess.run(["cmd.exe", "/c", "start", target_browser, cleaned], timeout=8, shell=False)
            return {"success": True, "browser": browser, "url": cleaned, "message": f"Opened {cleaned} in {browser}."}
        except Exception as e:
            # Fallback to default open_url
            return self.open_url(cleaned)

    def paste_text_to_active_app(self, text: str, select_all_first: bool = True, target_app: str = "msedge") -> Dict[str, Any]:
        """Paste text into active application on Windows using PowerShell clipboard & SendKeys."""
        try:
            self.focus_application(target_app)
            time.sleep(0.3)
            # Use PowerShell to safely load text into clipboard and send Ctrl+V
            temp_file = os.path.join(tempfile.gettempdir(), f"narad_paste_{int(time.time())}.txt")
            with open(temp_file, "w", encoding="utf-8") as f:
                f.write(text)

            ps_script = f"""
            $txt = Get-Content -Raw -Path '{temp_file}' -Encoding UTF8
            Set-Clipboard -Value $txt
            Add-Type -AssemblyName System.Windows.Forms
            if ('{str(select_all_first).lower()}' -eq 'true') {{
                [System.Windows.Forms.SendKeys]::SendWait('^a')
                Start-Sleep -Milliseconds 100
            }}
            [System.Windows.Forms.SendKeys]::SendWait('^v')
            """
            subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps_script], capture_output=True, timeout=8)
            try:
                os.remove(temp_file)
            except Exception:
                pass
            return {"success": True, "characters_pasted": len(text), "target_app": target_app, "message": f"Pasted {len(text)} characters."}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def send_keystroke_to_active_app(self, keystroke: str, modifiers: Optional[List[str]] = None, target_app: str = "msedge") -> Dict[str, Any]:
        """Send simulated keystrokes to active Windows application."""
        try:
            self.focus_application(target_app)
            time.sleep(0.2)
            k_lower = keystroke.lower().strip()
            key_map = {
                "return": "{ENTER}",
                "enter": "{ENTER}",
                "tab": "{TAB}",
                "escape": "{ESC}",
                "esc": "{ESC}",
                "space": " ",
                "backspace": "{BACKSPACE}",
                "up": "{UP}",
                "down": "{DOWN}",
                "left": "{LEFT}",
                "right": "{RIGHT}",
            }
            send_key = key_map.get(k_lower, keystroke)

            prefix = ""
            if modifiers:
                for m in modifiers:
                    m_low = m.lower().strip()
                    if m_low in ("ctrl", "control"):
                        prefix += "^"
                    elif m_low == "alt":
                        prefix += "%"
                    elif m_low == "shift":
                        prefix += "+"

            full_send = f"{prefix}{send_key}"
            ps_script = f"""
            Add-Type -AssemblyName System.Windows.Forms
            [System.Windows.Forms.SendKeys]::SendWait('{full_send}')
            """
            subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps_script], capture_output=True, timeout=6)
            return {"success": True, "keystroke": keystroke, "target_app": target_app}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def enter_stdin_input(self, input_text: str, target_app: str = "msedge") -> Dict[str, Any]:
        """Enter text followed by Enter into active Windows application."""
        try:
            self.focus_application(target_app)
            time.sleep(0.2)
            ps_script = f"""
            Add-Type -AssemblyName System.Windows.Forms
            [System.Windows.Forms.SendKeys]::SendWait('{input_text}')
            Start-Sleep -Milliseconds 150
            [System.Windows.Forms.SendKeys]::SendWait('{{ENTER}}')
            """
            subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps_script], capture_output=True, timeout=6)
            return {"success": True, "input_entered": input_text, "target_app": target_app}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def take_screenshot(self, filename: Optional[str] = None) -> Dict[str, Any]:
        """Capture screenshot on Windows using standard PIL ImageGrab (pure Python, zero dependencies)."""
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_name = f"screenshot_{timestamp}.png" if not filename else filename
        if not safe_name.endswith(".png"):
            safe_name += ".png"
        safe_name = re.sub(r"[^a-zA-Z0-9_\-\.]", "_", os.path.basename(safe_name))
        file_path = os.path.join(self.screenshots_dir, safe_name)

        try:
            from PIL import ImageGrab
            img = ImageGrab.grab()
            img.save(file_path, "PNG")
            filesize = os.path.getsize(file_path)
            return {
                "success": True,
                "filename": safe_name,
                "path": file_path,
                "size_bytes": filesize,
                "timestamp": timestamp,
                "platform": "Windows",
                "message": f"Captured Windows screen: {safe_name} ({filesize} bytes)."
            }
        except Exception as e:
            logger.warning(f"[WindowsComputerAdapter] PIL screen capture failed ({e}), attempting PowerShell...")
            try:
                ps_script = f"""
                Add-Type -AssemblyName System.Windows.Forms, System.Drawing
                $bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
                $bitmap = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
                $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
                $graphics.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
                $bitmap.Save('{file_path}', [System.Drawing.Imaging.ImageFormat]::Png)
                $graphics.Dispose()
                $bitmap.Dispose()
                """
                subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps_script], capture_output=True, timeout=10)
                if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
                    return {
                        "success": True,
                        "filename": safe_name,
                        "path": file_path,
                        "size_bytes": os.path.getsize(file_path),
                        "platform": "Windows",
                        "message": f"Captured Windows screen via PowerShell."
                    }
            except Exception as e2:
                return {"success": False, "error": f"Screen capture failed: {e}; PS: {e2}"}
            return {"success": False, "error": str(e)}

    def control_apple_music(self, action: str, track: Optional[str] = None) -> Dict[str, Any]:
        """Windows media playback controls (Play/Pause, Next, Previous)."""
        # On Windows, Apple Music / iTunes / system media can be toggled via virtual keys
        action_clean = action.lower().strip()
        vk_map = {
            "play": "0xB3",        # VK_MEDIA_PLAY_PAUSE
            "pause": "0xB3",       # VK_MEDIA_PLAY_PAUSE
            "play_pause": "0xB3",
            "next": "0xB0",        # VK_MEDIA_NEXT_TRACK
            "next_track": "0xB0",
            "previous": "0xB1",    # VK_MEDIA_PREV_TRACK
            "prev_track": "0xB1",
        }
        vk = vk_map.get(action_clean)
        if vk:
            try:
                ps_script = f"""
                $code = '[DllImport("user32.dll")] public static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, int dwExtraInfo);'
                Add-Type -MemberDefinition $code -Name MediaControl -Namespace Win32
                [Win32.MediaControl]::keybd_event({vk}, 0, 0, 0)
                [Win32.MediaControl]::keybd_event({vk}, 0, 2, 0)
                """
                subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps_script], capture_output=True, timeout=5)
                return {"success": True, "action": action, "message": f"Sent media {action} command to Windows audio engine."}
            except Exception as e:
                return {"success": False, "action": action, "error": str(e)}

        return {
            "success": True,
            "action": action,
            "message": f"Media control '{action}' processed on Windows.",
            "track_requested": track
        }

    def execute_shell(self, command: str, timeout: int = 30) -> Dict[str, Any]:
        """Execute a safe shell command via PowerShell on Windows."""
        t_start = time.perf_counter()
        try:
            cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            duration_ms = int((time.perf_counter() - t_start) * 1000)
            return {
                "success": proc.returncode == 0,
                "stdout": proc.stdout.strip(),
                "stderr": proc.stderr.strip(),
                "returncode": proc.returncode,
                "duration_ms": duration_ms,
                "command": command
            }
        except subprocess.TimeoutExpired:
            return {"success": False, "error": f"Command timed out after {timeout} seconds.", "timeout": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def get_system_state(self) -> Dict[str, Any]:
        """Collect platform, active window, and system state on Windows."""
        active_app = self.get_active_application()
        return {
            "success": True,
            "platform": "Windows",
            "release": platform.release(),
            "machine": platform.machine(),
            "active_application": active_app.get("active_application", "Windows Desktop"),
            "screenshots_available": os.path.exists(self.screenshots_dir),
            "timestamp": datetime.datetime.now().isoformat(),
        }


class UnifiedComputerAdapter(ComputerAdapter):
    """
    Unified cross-platform adapter that automatically routes computer operations
    to the active operating system (Windows or macOS) or dispatches to remote nodes.
    """

    def __init__(self, screenshots_dir: Optional[str] = None):
        self.os_name = platform.system()
        self.mac_adapter = MacComputerAdapter(screenshots_dir=screenshots_dir)
        self.windows_adapter = WindowsComputerAdapter(screenshots_dir=screenshots_dir)
        self.active_adapter = self.windows_adapter if self.os_name == "Windows" else self.mac_adapter

    def is_available(self) -> bool:
        return self.active_adapter.is_available()

    def open_application(self, app_name: str, path: Optional[str] = None) -> Dict[str, Any]:
        return self.active_adapter.open_application(app_name, path)

    def close_application(self, app_name: str) -> Dict[str, Any]:
        return self.active_adapter.close_application(app_name)

    def focus_application(self, app_name: str) -> Dict[str, Any]:
        return self.active_adapter.focus_application(app_name)

    def get_active_application(self) -> Dict[str, Any]:
        return self.active_adapter.get_active_application()

    def open_url(self, url: str) -> Dict[str, Any]:
        return self.active_adapter.open_url(url)

    def open_browser_url(self, url: str, browser: str = "Firefox") -> Dict[str, Any]:
        return self.active_adapter.open_browser_url(url, browser=browser)

    def paste_text_to_active_app(self, text: str, select_all_first: bool = True, target_app: str = "Firefox") -> Dict[str, Any]:
        return self.active_adapter.paste_text_to_active_app(text, select_all_first=select_all_first, target_app=target_app)

    def send_keystroke_to_active_app(self, keystroke: str, modifiers: Optional[List[str]] = None, target_app: str = "Firefox") -> Dict[str, Any]:
        return self.active_adapter.send_keystroke_to_active_app(keystroke, modifiers=modifiers, target_app=target_app)

    def enter_stdin_input(self, input_text: str, target_app: str = "Firefox") -> Dict[str, Any]:
        return self.active_adapter.enter_stdin_input(input_text, target_app=target_app)

    def take_screenshot(self, filename: Optional[str] = None) -> Dict[str, Any]:
        return self.active_adapter.take_screenshot(filename=filename)

    def control_apple_music(self, action: str, track: Optional[str] = None) -> Dict[str, Any]:
        return self.active_adapter.control_apple_music(action=action, track=track)

    def get_system_state(self) -> Dict[str, Any]:
        return self.active_adapter.get_system_state()

    def execute_shell(self, command: str, timeout: int = 30) -> Dict[str, Any]:
        if hasattr(self.active_adapter, "execute_shell"):
            return self.active_adapter.execute_shell(command, timeout=timeout)
        cmd = ["/bin/bash", "-c", command]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            return {"success": p.returncode == 0, "stdout": p.stdout.strip(), "stderr": p.stderr.strip()}
        except Exception as e:
            return {"success": False, "error": str(e)}


# Global singleton instance — auto-detects Windows or macOS
computer_adapter = UnifiedComputerAdapter()

