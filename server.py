from __future__ import annotations

import argparse
import json
import random
import secrets
import socket
import threading
import time
from collections import deque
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
        self.log_history: deque[str] = deque(maxlen=200)
        self.log_lock = threading.Lock()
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

        self._log(f"[SERVER] Started on {self.host} | TCP:{self.tcp_port} | UDP:{self.udp_port}")

    def stop(self) -> None:
        self._log("[SERVER] Stopping...")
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

    def _log(self, text: str) -> None:
        entry = f"[{time.strftime('%H:%M:%S')}] {text}"
        print(entry)
        with self.log_lock:
            self.log_history.append(entry)
        if not self.running:
            return
        data = self._encode_line({"type": "server_log", "entry": entry})
        with self.lock:
            admin_socks = [
                sock
                for sock, info in self.clients.items()
                if info.get("role") == "admin"
            ]
        for sock in admin_socks:
            try:
                sock.sendall(data)
            except OSError:
                pass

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

    def _handle_tcp_client(self, conn: socket.socket, addr: tuple[str, int]) -> None:
        buffer = b""
        try:
            while self.running:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        continue

                    mtype = msg.get("type")

                    if mtype == "register":
                        req_user = str(msg.get("user", "")).strip()
                        ok, text = self.auth.register_user(
                            req_user,
                            str(msg.get("password", "")),
                            role="user",
                        )
                        self._send_tcp(
                            conn,
                            {
                                "type": "register_result",
                                "ok": ok,
                                "message": text,
                                "user": req_user,
                            },
                        )
                        if ok:
                            self._log(f"[REGISTER] Created account '{req_user}' from {addr[0]}")
                            self._push_accounts_to_staff()
                        else:
                            self._log(f"[REGISTER FAILED] '{req_user}' from {addr[0]}: {text}")

                    elif mtype == "login":
                        req_user = str(msg.get("user", "")).strip()
                        ok, text, acct = self.auth.authenticate(
                            req_user,
                            str(msg.get("password", "")),
                        )
                        if not ok or acct is None:
                            self._send_tcp(conn, {"type": "auth_error", "message": text})
                            self._log(f"[AUTH FAILED] '{req_user}' from {addr[0]}: {text}")
                            continue

                        canonical_user = acct["username"]
                        old_sock = self._find_client_sock(canonical_user)
                        if old_sock is not None and old_sock is not conn:
                            self._kick_user_socket(old_sock, "Logged in from another window.")

                        udp_token = secrets.token_hex(16)
                        with self.lock:
                            self.clients[conn] = {
                                "user": canonical_user,
                                "role": acct["role"],
                                "joined_at": time.time(),
                                "tcp_addr": addr,
                                "udp_addr": None,
                                "udp_token": udp_token,
                            }

                        self._send_tcp(
                            conn,
                            {
                                "type": "welcome",
                                "user": canonical_user,
                                "role": acct["role"],
                                "created_at": acct.get("created_at", time.time()),
                                "udp_token": udp_token,
                                "server_time": time.time(),
                                "udp_port": self.udp_port,
                            },
                        )
                        if acct["role"] == "admin":
                            with self.log_lock:
                                history = list(self.log_history)
                            self._send_tcp(conn, {"type": "server_log_history", "entries": history})

                        self._broadcast_tcp(self._presence_payload())
                        self._broadcast_tcp(
                            {
                                "type": "system",
                                "event": "join",
                                "user": canonical_user,
                                "text": f"{canonical_user} [{acct['role'].upper()}] joined the chat",
                                "ts": time.strftime("%H:%M:%S"),
                            }
                        )
                        self._push_accounts_to_staff()
                        self._log(f"[TCP LOGIN] {canonical_user} ({acct['role']}) from {addr}")

                    elif mtype == "chat":
                        with self.lock:
                            cinfo = self.clients.get(conn)
                        if cinfo is None:
                            self._send_tcp(conn, {"type": "auth_error", "message": "Authentication required."})
                            continue

                        sender = cinfo["user"]
                        role = cinfo["role"]
                        is_muted, rem = self.auth.check_muted(sender)
                        if is_muted:
                            self._send_tcp(
                                conn,
                                {
                                    "type": "mod_notice",
                                    "text": f"🔇 You are muted ({format_remaining(rem)} remaining) and cannot send messages.",
                                },
                            )
                            self._log(f"[TCP BLOCKED] Muted user {sender} attempted to send chat")
                            continue

                        self._broadcast_tcp(
                            {
                                "type": "chat",
                                "proto": "TCP",
                                "sender": sender,
                                "role": role,
                                "enc": bool(msg.get("enc")),
                                "body": msg.get("body", ""),
                                "seq": msg.get("seq"),
                                "ts": time.strftime("%H:%M:%S"),
                            }
                        )
                        self._log(f"[TCP CHAT] {sender} seq={msg.get('seq')} enc={bool(msg.get('enc'))}")

                    elif mtype == "list_accounts":
                        with self.lock:
                            cinfo = self.clients.get(conn)
                        if cinfo is None or cinfo.get("role") not in ("admin", "moderator"):
                            self._send_tcp(
                                conn,
                                {"type": "mod_result", "ok": False, "message": "Permission denied."},
                            )
                            continue
                        self._send_tcp(conn, self._accounts_list_payload())

                    elif mtype == "mod_action":
                        with self.lock:
                            cinfo = self.clients.get(conn)
                        if cinfo is None:
                            self._send_tcp(conn, {"type": "mod_result", "ok": False, "message": "Not logged in."})
                            continue

                        actor = cinfo["user"]
                        target = str(msg.get("target", ""))
                        action = str(msg.get("action", ""))
                        duration_sec = float(msg.get("duration", 300.0) or 300.0)
                        new_role = str(msg.get("new_role", "user"))

                        ok, result_msg, updated = self.auth.apply_moderation(
                            actor, target, action, duration_sec, new_role
                        )
                        self._send_tcp(conn, {"type": "mod_result", "ok": ok, "message": result_msg})

                        if ok and updated is not None:
                            self._log(f"[MODERATION] {result_msg}")
                            self._broadcast_tcp(
                                {
                                    "type": "system",
                                    "event": "mod",
                                    "text": f"🛡️ [MODERATION] {result_msg}",
                                    "ts": time.strftime("%H:%M:%S"),
                                }
                            )
                            target_name = updated["username"]
                            target_sock = self._find_client_sock(target_name)

                            if action in ("ban", "suspend") and target_sock is not None:
                                self._kick_user_socket(target_sock, result_msg)
                            elif action in ("mute", "unmute"):
                                if target_sock is not None:
                                    self._send_tcp(conn if target_sock is conn else target_sock, {"type": "mod_notice", "text": f"🛡️ {result_msg}"})
                                self._broadcast_tcp(self._presence_payload())
                            elif action == "set_role":
                                if target_sock is not None:
                                    with self.lock:
                                        if target_sock in self.clients:
                                            self.clients[target_sock]["role"] = updated["role"]
                                    self._send_tcp(
                                        target_sock,
                                        {"type": "role_updated", "role": updated["role"], "message": result_msg},
                                    )
                                self._broadcast_tcp(self._presence_payload())

                            self._push_accounts_to_staff()
                        else:
                            self._log(f"[MOD DENIED] {actor} -> {action} on {target}: {result_msg}")

                    elif mtype == "leave":
                        return
        except OSError:
            pass
        finally:
            self._remove_tcp_client(conn)

    def _remove_tcp_client(self, conn: socket.socket) -> None:
        removed_user: str | None = None
        with self.lock:
            info = self.clients.pop(conn, None)
            if info is not None:
                removed_user = info["user"]
        try:
            conn.close()
        except OSError:
            pass

        if removed_user is not None:
            self._log(f"[TCP LEAVE] {removed_user}")
            if self.running:
                self._broadcast_tcp(self._presence_payload())
                self._broadcast_tcp(
                    {
                        "type": "system",
                        "event": "leave",
                        "user": removed_user,
                        "text": f"{removed_user} went offline",
                        "ts": time.strftime("%H:%M:%S"),
                    }
                )
                self._push_accounts_to_staff()

    def _udp_receive_loop(self) -> None:
        assert self.udp_sock is not None
        while self.running:
            try:
                raw, addr = self.udp_sock.recvfrom(65535)
            except OSError:
                break

            try:
                msg = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue

            mtype = msg.get("type")
            user = msg.get("user")
            token = msg.get("token")
            if not user or not token:
                continue

            if mtype == "udp_hello":
                matched = False
                canonical_user = str(user)
                with self.lock:
                    for info in self.clients.values():
                        if info["user"].lower() == str(user).lower() and info["udp_token"] == token:
                            info["udp_addr"] = addr
                            canonical_user = info["user"]
                            matched = True
                            break
                if matched:
                    self._log(f"[UDP HELLO] Registered UDP endpoint {addr} for {canonical_user}")
                    ack = json.dumps({"type": "udp_ack", "user": canonical_user}, ensure_ascii=False).encode("utf-8")
                    try:
                        self.udp_sock.sendto(ack, addr)
                    except OSError:
                        pass

            elif mtype == "chat":
                sender_name = ""
                sender_role = "user"
                with self.lock:
                    sender_exists = False
                    for info in self.clients.values():
                        if info["user"].lower() == str(user).lower() and info["udp_token"] == token:
                            info["udp_addr"] = addr
                            sender_name = info["user"]
                            sender_role = info["role"]
                            sender_exists = True
                            break
                    udp_targets = [
                        info["udp_addr"]
                        for info in self.clients.values()
                        if info["udp_addr"] is not None
                    ]

                if not sender_exists:
                    continue

                is_muted, rem = self.auth.check_muted(sender_name)
                if is_muted:
                    self._log(f"[UDP BLOCKED] Muted user {sender_name} attempted to send datagram")
                    muted_pkt = json.dumps(
                        {
                            "type": "mod_notice",
                            "text": f"🔇 You are muted ({format_remaining(rem)} remaining) and cannot send messages.",
                        },
                        ensure_ascii=False,
                    ).encode("utf-8")
                    try:
                        self.udp_sock.sendto(muted_pkt, addr)
                    except OSError:
                        pass
                    continue

                try:
                    drop_rate = max(0.0, min(95.0, float(msg.get("drop_rate", 0))))
                except (TypeError, ValueError):
                    drop_rate = 0.0

                if drop_rate > 0 and random.uniform(0, 100) < drop_rate:
                    seq = msg.get("seq")
                    self._log(f"[UDP DROP] Simulated packet drop seq={seq} from {sender_name} ({drop_rate:.0f}%)")
                    notice = json.dumps(
                        {
                            "type": "udp_dropped",
                            "seq": seq,
                            "drop_rate": drop_rate,
                            "ts": time.strftime("%H:%M:%S"),
                        },
                        ensure_ascii=False,
                    ).encode("utf-8")
                    try:
                        self.udp_sock.sendto(notice, addr)
                    except OSError:
                        pass
                    continue

                out_packet = json.dumps(
                    {
                        "type": "chat",
                        "proto": "UDP",
                        "sender": sender_name,
                        "role": sender_role,
                        "enc": bool(msg.get("enc")),
                        "body": msg.get("body", ""),
                        "seq": msg.get("seq"),
                        "ts": time.strftime("%H:%M:%S"),
                    },
                    ensure_ascii=False,
                ).encode("utf-8")
                for target_addr in udp_targets:
                    try:
                        self.udp_sock.sendto(out_packet, target_addr)
                    except OSError:
                        pass
                self._log(f"[UDP CHAT] {sender_name} seq={msg.get('seq')} enc={bool(msg.get('enc'))}")


def main() -> None:
    parser = argparse.ArgumentParser(description="NetChat Suite Dual TCP/UDP Server")
    parser.add_argument("--host", default="0.0.0.0", help="Bind IP address (default: 0.0.0.0)")
    parser.add_argument("--tcp-port", type=int, default=5000, help="TCP port (default: 5000)")
    parser.add_argument("--udp-port", type=int, default=5001, help="UDP port (default: 5001)")
    parser.add_argument("--db", default="", help="Path to user accounts JSON database")
    args = parser.parse_args()

    server = ChatServer(
        host=args.host,
        tcp_port=args.tcp_port,
        udp_port=args.udp_port,
        db_path=args.db or None,
    )
    server.start()
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n[SERVER] Shutting down...")
        server.stop()


if __name__ == "__main__":
    main()
