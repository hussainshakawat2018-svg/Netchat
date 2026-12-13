from __future__ import annotations

import socket
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def wait_for_tcp(host: str, port: int, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.4):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def main() -> None:
    py = sys.executable
    server_proc = subprocess.Popen([py, str(BASE_DIR / "server.py")], cwd=str(BASE_DIR))

    if not wait_for_tcp("127.0.0.1", 5000, timeout=6.0):
        print("Failed to start server on port 5000!")
        server_proc.terminate()
        sys.exit(1)

    c_admin = subprocess.Popen(
        [py, str(BASE_DIR / "client.py"), "--user", "admin", "--password", "admin123", "--autoconnect"],
        cwd=str(BASE_DIR),
    )
    time.sleep(0.3)
    c_alice = subprocess.Popen(
        [py, str(BASE_DIR / "client.py"), "--user", "alice", "--password", "alice123", "--autoconnect"],
        cwd=str(BASE_DIR),
    )
    time.sleep(0.3)
    c_bob = subprocess.Popen(
        [py, str(BASE_DIR / "client.py"), "--user", "bob", "--password", "bob123", "--autoconnect"],
        cwd=str(BASE_DIR),
    )

    try:
        for proc in (c_admin, c_alice, c_bob):
            proc.wait()
    except KeyboardInterrupt:
        pass
    finally:
        for p in (c_admin, c_alice, c_bob, server_proc):
            if p.poll() is None:
                p.terminate()


if __name__ == "__main__":
    main()
