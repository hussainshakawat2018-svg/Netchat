from __future__ import annotations

import csv
import ctypes
import io
import json
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

EXPECTED_APP = "PortTalk"
EXPECTED_VERSION = "2.0-host-admin"


def describe_port_owner(port: int) -> str:
    if sys.platform == "win32":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        try:
            out = subprocess.check_output(
                ["netstat", "-ano", "-p", "tcp"],
                text=True,
                errors="replace",
                timeout=3.0,
                creationflags=flags,
            )
            pid = ""
            suffix = f":{port}"
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 5 and parts[0].upper() == "TCP" and parts[3].upper() == "LISTENING" and parts[1].endswith(suffix):
                    pid = parts[4].strip()
                    break
            if pid.isdigit() and int(pid) > 0:
                try:
                    t_out = subprocess.check_output(
                        ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                        text=True,
                        errors="replace",
                        timeout=3.0,
                        creationflags=flags,
                    )
                    for row in csv.reader(io.StringIO(t_out.strip())):
                        if row and row[0].strip() and not row[0].strip().upper().startswith("INFO:"):
                            return f"{row[0].strip()} (PID {pid})"
                except (OSError, subprocess.SubprocessError):
                    pass
                return f"PID {pid}"
        except (OSError, subprocess.SubprocessError):
            pass
    return "unknown process"


def check_server_status(host: str = "127.0.0.1", port: int = 8080) -> tuple[str, str]:
    health_url = f"http://{host}:{port}/api/health"
    try:
        with urllib.request.urlopen(health_url, timeout=1.5) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                if (
                    isinstance(data, dict)
                    and data.get("ok") is True
                    and data.get("app") == EXPECTED_APP
                    and data.get("version") == EXPECTED_VERSION
                ):
                    return "ready", ""
            return "other", describe_port_owner(port)
    except urllib.error.HTTPError:
        return "other", describe_port_owner(port)
    except (urllib.error.URLError, OSError, ValueError, json.JSONDecodeError):
        try:
            with socket.create_connection((host, port), timeout=0.6):
                return "other", describe_port_owner(port)
        except OSError:
            return "down", ""


def is_server_ready(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=1.5) as resp:
            return resp.status == 200
    except (OSError, urllib.error.URLError, ValueError):
        return False


def show_error_dialog(message: str) -> None:
    print(f"[ERROR] {message}")
    if sys.platform == "win32" and "--no-prompt" not in sys.argv[1:]:
        try:
            ctypes.windll.user32.MessageBoxW(None, message, "PortTalk Web", 0x10)
        except OSError:
            pass


def open_app_window(url: str) -> None:
    candidates = [
        shutil.which("msedge"),
        shutil.which("chrome"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            try:
                subprocess.Popen([str(candidate), f"--app={url}", "--window-size=1180,780"])
                return
            except OSError:
                pass
    webbrowser.open(url)


def _enable_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def main() -> None:
    _enable_utf8_stdio()
    url = "http://127.0.0.1:8080"
    status, owner = check_server_status("127.0.0.1", 8080)
    if status == "other":
        show_error_dialog(
            f"Port 8080 is in use by another program: {owner}.\n"
            "Close that program (including any older PortTalk.exe) and start PortTalk-Server.exe again."
        )
        sys.exit(1)
    if status != "ready":
        show_error_dialog(
            "PortTalk Server is not running on port 8080.\n"
            "Start PortTalk-Server.exe or Start-PortTalk.bat first."
        )
        sys.exit(1)
    open_app_window(url)


if __name__ == "__main__":
    main()
