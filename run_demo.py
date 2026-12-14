from __future__ import annotations

import shutil
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def is_tcp_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.35):
            return True
    except OSError:
        return False


def wait_for_tcp(host: str, port: int, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if is_tcp_open(host, port):
            return True
        time.sleep(0.1)
    return False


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


def main() -> None:
    if getattr(sys, "frozen", False):
        from server import ChatServer

        server = None
        if not is_tcp_open("127.0.0.1", 5000):
            server = ChatServer(host="0.0.0.0", tcp_port=5000, udp_port=5001, http_port=8080)
            server.start()
            if not wait_for_tcp("127.0.0.1", 5000, timeout=6.0) or not wait_for_tcp("127.0.0.1", 8080, timeout=6.0):
                print("Failed to start server on ports 5000 / 8080!")
                server.stop()
                sys.exit(1)
        open_app_window("http://127.0.0.1:8080")
        print("PortTalk is running at http://127.0.0.1:8080")
        print("Close this window or press Ctrl+C to stop the server.")
        if server is not None:
            try:
                while server.running:
                    time.sleep(0.5)
            except KeyboardInterrupt:
                pass
            finally:
                server.stop()
        return

    py = sys.executable
    use_tk = "--tk" in sys.argv[1:]
    server_proc = None
    if not is_tcp_open("127.0.0.1", 5000):
        server_proc = subprocess.Popen([py, str(BASE_DIR / "server.py")], cwd=str(BASE_DIR))
        if not wait_for_tcp("127.0.0.1", 5000, timeout=6.0) or not wait_for_tcp("127.0.0.1", 8080, timeout=6.0):
            print("Failed to start server on ports 5000 / 8080!")
            server_proc.terminate()
            sys.exit(1)

    if use_tk:
        c1 = subprocess.Popen([py, str(BASE_DIR / "client.py")], cwd=str(BASE_DIR))
        try:
            c1.wait()
        except KeyboardInterrupt:
            pass
        finally:
            if c1.poll() is None:
                c1.terminate()
            if server_proc is not None and server_proc.poll() is None:
                server_proc.terminate()
        return

    open_app_window("http://127.0.0.1:8080")
    print("PortTalk Liquid-Glass UI opened at http://127.0.0.1:8080")
    print("Press Ctrl+C to stop the server.")
    if server_proc is not None:
        try:
            server_proc.wait()
        except KeyboardInterrupt:
            pass
        finally:
            if server_proc.poll() is None:
                server_proc.terminate()


if __name__ == "__main__":
    main()
