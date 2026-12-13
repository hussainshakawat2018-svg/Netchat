from __future__ import annotations

import socket
import subprocess
import sys
import time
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


def main() -> None:
    py = sys.executable
    server_proc = None
    if not is_tcp_open("127.0.0.1", 5000):
        server_proc = subprocess.Popen([py, str(BASE_DIR / "server.py")], cwd=str(BASE_DIR))
        if not wait_for_tcp("127.0.0.1", 5000, timeout=6.0):
            print("Failed to start server on port 5000!")
            server_proc.terminate()
            sys.exit(1)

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


if __name__ == "__main__":
    main()
