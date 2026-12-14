from __future__ import annotations

import argparse
import atexit
import ctypes
import signal
import sys
import threading
import time
import traceback
from pathlib import Path

from porttalk_web import open_app_window
from server import ChatServer, _app_dir


def _enable_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def _disable_quick_edit() -> None:
    if sys.platform != "win32":
        return
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-10)
        if not handle or handle == -1:
            return
        mode = ctypes.c_uint32(0)
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return
        new_mode = (mode.value & ~0x0040) | 0x0080
        kernel32.SetConsoleMode(handle, new_mode)
    except OSError:
        pass


def _write_startup_error(msg: str) -> None:
    root = _app_dir()
    targets = [root / "data" / "server.log", root / "server.log"]
    line = f"[{time.strftime('%H:%M:%S')}] [STARTUP ERROR] {msg}\n"
    for path in targets:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8", errors="replace") as fh:
                fh.write(line)
            return
        except OSError:
            continue


def _pause_before_exit() -> None:
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except OSError:
        pass
    if sys.stdin is not None and sys.stdin.isatty():
        try:
            input("Press Enter to close...")
        except EOFError:
            pass


def main() -> None:
    _enable_utf8_stdio()
    _disable_quick_edit()
    parser = argparse.ArgumentParser(description="PortTalk Portable Server")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--tcp-port", type=int, default=5000)
    parser.add_argument("--udp-port", type=int, default=5001)
    parser.add_argument("--http-port", type=int, default=8080)
    parser.add_argument("--admin-port", type=int, default=8081)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    stop_event = threading.Event()
    server: ChatServer | None = None

    try:
        server = ChatServer(
            host=args.host,
            tcp_port=args.tcp_port,
            udp_port=args.udp_port,
            http_port=args.http_port,
            admin_port=args.admin_port,
        )
        server.start()
    except Exception as exc:
        err_text = f"{exc}\n{traceback.format_exc()}"
        _write_startup_error(err_text)
        print(f"\n[ERROR] Could not start PortTalk Server: {exc}")
        print(f"Details saved to: {_app_dir() / 'data' / 'server.log'}")
        _pause_before_exit()
        sys.exit(1)

    def handle_stop(*_args: object) -> None:
        stop_event.set()

    atexit.register(server.stop)
    for sig_name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, handle_stop)
            except OSError:
                pass

    def open_admin_panel() -> None:
        tok = server.issue_host_token()
        url = f"http://127.0.0.1:{server.admin_port}/host-auth?token={tok}"
        open_app_window(url)

    print("==========================================")
    print(" PortTalk Server is running")
    print(f" Admin Panel : http://127.0.0.1:{server.admin_port} (host PC only)")
    print(f" LAN URL     : http://{server.lan_ip}:{server.http_port}")
    print(f" Ports       : TCP {server.tcp_port}, UDP {server.udp_port}, Web {server.http_port}")
    print(f" Data dir    : {server.data_dir}")
    print(" Press O to reopen Admin Panel.")
    print(" Close this window or press Ctrl+C to stop.")
    print("==========================================")
    sys.stdout.flush()

    if not args.no_browser:
        open_admin_panel()

    if sys.platform == "win32" and sys.stdin is not None and sys.stdin.isatty():
        import msvcrt

        def _keyboard_loop() -> None:
            while server.running and not stop_event.is_set():
                try:
                    if msvcrt.kbhit():
                        ch = msvcrt.getwch()
                        if ch in ("o", "O"):
                            open_admin_panel()
                except OSError:
                    break
                time.sleep(0.08)

        threading.Thread(target=_keyboard_loop, daemon=True).start()

    try:
        while server.running and not stop_event.is_set():
            stop_event.wait(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()


if __name__ == "__main__":
    main()
