from __future__ import annotations

import argparse
import json
import random
import secrets
import socket
import threading
import time
from pathlib import Path
from typing import Any

from auth_store import AuthStore, format_remaining


class ChatServer:
    def __init__(
        self,
        host: str = "0.0.0.0",
        tcp_port: int = 5000,
        udp_port: int = 5001,
        db_path: str | Path | None = None,
    ) -> None:
        self.host = host
        self.tcp_port = tcp_port
        self.udp_port = udp_port

        resolved_db = Path(db_path) if db_path else (Path(__file__).resolve().parent / "users_db.json")
        self.auth = AuthStore(resolved_db)

        self.clients: dict[socket.socket, dict[str, Any]] = {}
        self.lock = threading.Lock()
        self.running = False

        self.tcp_sock: socket.socket | None = None
        self.udp_sock: socket.socket | None = None
        self._tcp_thread: threading.Thread | None = None
        self._udp_thread: threading.Thread | None = None

    def start(self) -> None:
        if self.running:
            return

        self.tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.tcp_sock.bind((self.host, self.tcp_port))
        self.tcp_sock.listen(32)
        self.tcp_port = self.tcp_sock.getsockname()[1]

        self.udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.udp_sock.bind((self.host, self.udp_port))
        self.udp_port = self.udp_sock.getsockname()[1]

        self.running = True
        self._tcp_thread = threading.Thread(target=self._tcp_accept_loop, daemon=True)
        self._udp_thread = threading.Thread(target=self._udp_receive_loop, daemon=True)
        self._tcp_thread.start()
        self._udp_thread.start()

        print(f"[SERVER] Started on {self.host} | TCP:{self.tcp_port} | UDP:{self.udp_port}")

    def stop(self) -> None:
        self.running = False
        for sock in (self.tcp_sock, self.udp_sock):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        with self.lock:
            client_sockets = list(self.clients.keys())
            self.clients.clear()
        for csock in client_sockets:
            try:
                csock.close()
            except OSError:
                pass
        print("[SERVER] Stopped.")

    def _encode_line(self, payload: dict[str, Any]) -> bytes:
        return (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")

    def _send_tcp(self, sock: socket.socket, payload: dict[str, Any]) -> bool:
        try:
            sock.sendall(self._encode_line(payload))
            return True
        except OSError:
            return False

    def _broadcast_tcp(self, payload: dict[str, Any]) -> None:
        data = self._encode_line(payload)
        with self.lock:
            targets = list(self.clients.keys())
        for sock in targets:
            try:
                sock.sendall(data)
            except OSError:
                pass

    def _find_client_sock(self, username: str) -> socket.socket | None:
        key = username.strip().lower()
        with self.lock:
            for sock, info in self.clients.items():
                if info["user"].lower() == key:
                    return sock
        return None

    def _presence_payload(self) -> dict[str, Any]:
        with self.lock:
            snapshot = list(self.clients.values())
        users: list[dict[str, Any]] = []
        for info in snapshot:
            muted, _ = self.auth.check_muted(info["user"])
            users.append(
                {
                    "user": info["user"],
                    "role": info["role"],
                    "joined_at": info["joined_at"],
                    "muted": muted,
                }
            )
        users.sort(key=lambda u: u["joined_at"])
        return {
            "type": "presence",
            "users": users,
            "server_time": time.time(),
        }

    def _accounts_list_payload(self) -> dict[str, Any]:
        with self.lock:
            online_names = {info["user"].lower() for info in self.clients.values()}
        accounts = self.auth.list_accounts()
        for acct in accounts:
            acct["online"] = acct["username"].lower() in online_names
        return {
            "type": "accounts_list",
            "accounts": accounts,
            "server_time": time.time(),
        }

    def _push_accounts_to_staff(self) -> None:
        payload = self._accounts_list_payload()
        data = self._encode_line(payload)
        with self.lock:
            staff_socks = [
                sock
                for sock, info in self.clients.items()
                if info.get("role") in ("admin", "moderator")
            ]
        for sock in staff_socks:
            try:
                sock.sendall(data)
            except OSError:
                pass

    def _kick_user_socket(self, target_sock: socket.socket, reason: str) -> None:
        self._send_tcp(target_sock, {"type": "kicked", "reason": reason})
        self._remove_tcp_client(target_sock)

    def _tcp_accept_loop(self) -> None:
        assert self.tcp_sock is not None
        while self.running:
            try:
                conn, addr = self.tcp_sock.accept()
            except OSError:
                break
            t = threading.Thread(target=self._handle_tcp_client, args=(conn, addr), daemon=True)
            t.start()
