from __future__ import annotations

import argparse
import json
import random
import re
import secrets
import socket
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

from auth_store import AuthStore, format_remaining
from crypto_utils import decrypt_message, encrypt_message
from web_bridge import WebBridge

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[mK]")
_URL_RE = re.compile(r"https://[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_SHARED_WEB_KEY = "netlab2026"


def get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(0.5)
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


class ChatServer:
    def __init__(
        self,
        host: str = "0.0.0.0",
        tcp_port: int = 5000,
        udp_port: int = 5001,
        http_port: int = 8080,
        db_path: str | Path | None = None,
        enable_public: bool = False,
    ) -> None:
        self.host = host
        self.tcp_port = tcp_port
        self.udp_port = udp_port
        self.http_port = http_port
        self.enable_public = enable_public
        self.lan_ip = get_lan_ip()
        self.public_url = ""

        resolved_db = Path(db_path) if db_path else (Path(__file__).resolve().parent / "users_db.json")
        self.auth = AuthStore(resolved_db)

        self.clients: dict[socket.socket, dict[str, Any]] = {}
        self.lock = threading.Lock()
        self.web_sessions: dict[str, dict[str, Any]] = {}
        self.web_lock = threading.Lock()
        self.log_history: deque[str] = deque(maxlen=200)
        self.log_lock = threading.Lock()
        self.running = False

        self.tcp_sock: socket.socket | None = None
        self.udp_sock: socket.socket | None = None
        self.web_bridge: WebBridge | None = None
        self._tcp_thread: threading.Thread | None = None
        self._udp_thread: threading.Thread | None = None
        self._reaper_thread: threading.Thread | None = None
        self._tunnel_proc: subprocess.Popen | None = None
        self._tunnel_lock = threading.Lock()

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
        self._reaper_thread = threading.Thread(target=self._web_reaper_loop, daemon=True)
        self._tcp_thread.start()
        self._udp_thread.start()
        self._reaper_thread.start()

        self.web_bridge = WebBridge(self, host=self.host, port=self.http_port)
        self.web_bridge.start()
        self.http_port = self.web_bridge.port

        self._log(f"[SERVER] Started on {self.host} | TCP:{self.tcp_port} | UDP:{self.udp_port} | HTTP:{self.http_port}")
        self._log(f"[JOIN URL (LAN)] http://{self.lan_ip}:{self.http_port}")

        if self.enable_public:
            self.start_public_tunnel()

    def stop(self) -> None:
        self._log("[SERVER] Stopping...")
        self.running = False
        self.stop_public_tunnel()
        if self.web_bridge is not None:
            self.web_bridge.stop()
            self.web_bridge = None
        for sock in (self.tcp_sock, self.udp_sock):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        with self.lock:
            client_sockets = list(self.clients.keys())
            self.clients.clear()
        with self.web_lock:
            self.web_sessions.clear()
        for csock in client_sockets:
            try:
                csock.close()
            except OSError:
                pass
        print("[SERVER] Stopped.")

    def _urls_payload(self) -> dict[str, Any]:
        return {
            "type": "server_urls",
            "local_url": f"http://127.0.0.1:{self.http_port}",
            "lan_url": f"http://{self.lan_ip}:{self.http_port}",
            "public_url": self.public_url,
        }

    def _push_urls_to_admins(self) -> None:
        payload = self._urls_payload()
        data = self._encode_line(payload)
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
        with self.web_lock:
            for sess in self.web_sessions.values():
                if not sess.get("kicked") and sess.get("role") == "admin":
                    sess["events"].append(dict(payload))

    def start_public_tunnel(self) -> None:
        with self._tunnel_lock:
            if self._tunnel_proc is not None and self._tunnel_proc.poll() is None:
                return
            self._log("[PUBLIC URL] Starting public internet tunnel...")
            try:
                proc = subprocess.Popen(
                    [
                        "ssh",
                        "-o",
                        "StrictHostKeyChecking=no",
                        "-o",
                        "ConnectTimeout=10",
                        "-o",
                        "ServerAliveInterval=30",
                        "-R",
                        f"80:127.0.0.1:{self.http_port}",
                        "nokey@localhost.run",
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            except OSError as exc:
                self._log(f"[PUBLIC URL FAILED] Could not launch SSH tunnel: {exc}")
                return
            self._tunnel_proc = proc

        threading.Thread(target=self._read_tunnel_output, args=(proc,), daemon=True).start()

    def _read_tunnel_output(self, proc: subprocess.Popen) -> None:
        if proc.stdout is None:
            return
        try:
            for raw_line in proc.stdout:
                if not self.running:
                    break
                line = _ANSI_RE.sub("", raw_line).strip()
                if not line:
                    continue
                for match in _URL_RE.findall(line):
                    lower = match.lower()
                    if "localhost.run" in lower and ("admin" in lower or "docs" in lower or "twitter" in lower):
                        continue
                    if "lhr.life" in lower or "localhost.run" in lower:
                        if self.public_url != match:
                            self.public_url = match
                            self._log(f"[PUBLIC URL] Share this link with anyone: {match}")
                            self._push_urls_to_admins()
        except OSError:
            pass

    def stop_public_tunnel(self) -> None:
        with self._tunnel_lock:
            if self._tunnel_proc is not None and self._tunnel_proc.poll() is None:
                try:
                    self._tunnel_proc.terminate()
                except OSError:
                    pass
            self._tunnel_proc = None
            self.public_url = ""

    def _log(self, text: str) -> None:
        entry = f"[{time.strftime('%H:%M:%S')}] {text}"
        print(entry)
        with self.log_lock:
            self.log_history.append(entry)
        if not self.running:
            return
        event = {"type": "server_log", "entry": entry}
        data = self._encode_line(event)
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
        with self.web_lock:
            for sess in self.web_sessions.values():
                if not sess.get("kicked") and sess.get("role") == "admin":
                    sess["events"].append(dict(event))

    def _encode_line(self, payload: dict[str, Any]) -> bytes:
        return (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")

    def _send_tcp(self, sock: socket.socket, payload: dict[str, Any]) -> bool:
        try:
            sock.sendall(self._encode_line(payload))
            return True
        except OSError:
            return False

    def _to_web_event(self, payload: dict[str, Any]) -> dict[str, Any]:
        if payload.get("type") == "chat" and payload.get("enc"):
            ok, plain = decrypt_message(str(payload.get("body", "")), _SHARED_WEB_KEY)
            copy = dict(payload)
            copy["enc"] = False
            copy["body"] = plain if ok else str(payload.get("body", ""))
            return copy
        return dict(payload)

    def _queue_web_broadcast(self, payload: dict[str, Any]) -> None:
        web_ev = self._to_web_event(payload)
        wire_ev: dict[str, Any] | None = None
        if payload.get("type") == "chat" and str(payload.get("body", "")).startswith("ENC$"):
            wire_ev = {
                "type": "wire",
                "proto": payload.get("proto", "TCP"),
                "sender": payload.get("sender", ""),
                "payload": str(payload.get("body", "")),
                "ts": payload.get("ts", ""),
            }
        with self.web_lock:
            for sess in self.web_sessions.values():
                if not sess.get("kicked"):
                    sess["events"].append(dict(web_ev))
                    if wire_ev is not None and sess.get("role") == "admin":
                        sess["events"].append(dict(wire_ev))

    def _broadcast_all(self, payload: dict[str, Any]) -> None:
        data = self._encode_line(payload)
        with self.lock:
            targets = list(self.clients.keys())
        for sock in targets:
            try:
                sock.sendall(data)
            except OSError:
                pass
        self._queue_web_broadcast(payload)

    def _find_client_sock(self, username: str) -> socket.socket | None:
        key = username.strip().lower()
        with self.lock:
            for sock, info in self.clients.items():
                if info["user"].lower() == key:
                    return sock
        return None

    def _find_web_sid(self, username: str) -> str | None:
        key = username.strip().lower()
        with self.web_lock:
            for sid, sess in self.web_sessions.items():
                if not sess.get("kicked") and sess["user"].lower() == key:
                    return sid
        return None

    def _presence_payload(self) -> dict[str, Any]:
        combined: dict[str, dict[str, Any]] = {}
        with self.lock:
            for info in self.clients.values():
                combined[info["user"].lower()] = {
                    "user": info["user"],
                    "role": info["role"],
                    "joined_at": info["joined_at"],
                }
        with self.web_lock:
            for sess in self.web_sessions.values():
                if sess.get("kicked"):
                    continue
                k = sess["user"].lower()
                if k not in combined:
                    combined[k] = {
                        "user": sess["user"],
                        "role": sess["role"],
                        "joined_at": sess["joined_at"],
                    }

        users: list[dict[str, Any]] = []
        for entry in combined.values():
            muted, _ = self.auth.check_muted(entry["user"])
            users.append(
                {
                    "user": entry["user"],
                    "role": entry["role"],
                    "joined_at": entry["joined_at"],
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
        with self.web_lock:
            for sess in self.web_sessions.values():
                if not sess.get("kicked"):
                    online_names.add(sess["user"].lower())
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
        with self.web_lock:
            for sess in self.web_sessions.values():
                if not sess.get("kicked") and sess.get("role") in ("admin", "moderator"):
                    sess["events"].append({"type": "accounts_list"})

    def _kick_user_socket(self, target_sock: socket.socket, reason: str) -> None:
        self._send_tcp(target_sock, {"type": "kicked", "reason": reason})
        try:
            target_sock.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        time.sleep(0.02)
        self._remove_tcp_client(target_sock)

    def _kick_web_session(self, sid: str, reason: str) -> None:
        removed_user = ""
        with self.web_lock:
            sess = self.web_sessions.get(sid)
            if sess is not None and not sess.get("kicked"):
                sess["kicked"] = reason
                sess["events"].append({"type": "kicked", "reason": reason})
                removed_user = sess["user"]
        if removed_user:
            self._log(f"[WEB LEAVE] {removed_user} ({reason})")
            if self.running:
                self._broadcast_all(self._presence_payload())
                self._broadcast_all(
                    {
                        "type": "system",
                        "event": "leave",
                        "user": removed_user,
                        "text": f"{removed_user} went offline",
                        "ts": time.strftime("%H:%M:%S"),
                    }
                )
                self._push_accounts_to_staff()

    def _apply_moderation_and_notify(
        self,
        actor: str,
        target: str,
        action: str,
        duration_sec: float,
        new_role: str,
    ) -> tuple[bool, str]:
        ok, result_msg, updated = self.auth.apply_moderation(
            actor, target, action, duration_sec, new_role
        )
        if not ok or updated is None:
            self._log(f"[MOD DENIED] {actor} -> {action} on {target}: {result_msg}")
            return False, result_msg

        self._log(f"[MODERATION] {result_msg}")
        self._broadcast_all(
            {
                "type": "system",
                "event": "mod",
                "text": f"🛡️ [MODERATION] {result_msg}",
                "ts": time.strftime("%H:%M:%S"),
            }
        )
        target_name = updated["username"]
        target_sock = self._find_client_sock(target_name)
        target_sid = self._find_web_sid(target_name)

        if action in ("ban", "suspend"):
            if target_sock is not None:
                self._kick_user_socket(target_sock, result_msg)
            if target_sid is not None:
                self._kick_web_session(target_sid, result_msg)
        elif action in ("mute", "unmute"):
            if target_sock is not None:
                self._send_tcp(target_sock, {"type": "mod_notice", "text": f"🛡️ {result_msg}"})
            if target_sid is not None:
                with self.web_lock:
                    sess = self.web_sessions.get(target_sid)
                    if sess is not None and not sess.get("kicked"):
                        sess["events"].append({"type": "mod_notice", "text": f"🛡️ {result_msg}"})
            self._broadcast_all(self._presence_payload())
        elif action == "set_role":
            if target_sock is not None:
                with self.lock:
                    if target_sock in self.clients:
                        self.clients[target_sock]["role"] = updated["role"]
                self._send_tcp(
                    target_sock,
                    {"type": "role_updated", "role": updated["role"], "message": result_msg},
                )
            if target_sid is not None:
                with self.web_lock:
                    sess = self.web_sessions.get(target_sid)
                    if sess is not None and not sess.get("kicked"):
                        sess["role"] = updated["role"]
                        sess["events"].append(
                            {"type": "role_updated", "role": updated["role"], "message": result_msg}
                        )
            self._broadcast_all(self._presence_payload())

        self._push_accounts_to_staff()
        return True, result_msg

    def handle_web_register(self, username: str, password: str, ip: str) -> dict[str, Any]:
        req_user = (username or "").strip()
        ok, text = self.auth.register_user(req_user, password, role="user")
        if ok:
            self._log(f"[REGISTER] Created account '{req_user}' from {ip} (Web)")
            self._push_accounts_to_staff()
        else:
            self._log(f"[REGISTER FAILED] '{req_user}' from {ip} (Web): {text}")
        return {"ok": ok, "message": text, "user": req_user}

    def handle_web_login(self, username: str, password: str, ip: str) -> dict[str, Any]:
        req_user = (username or "").strip()
        ok, text, acct = self.auth.authenticate(req_user, password)
        if not ok or acct is None:
            self._log(f"[AUTH FAILED] '{req_user}' from {ip} (Web): {text}")
            return {"ok": False, "message": text}

        canonical_user = acct["username"]
        old_sock = self._find_client_sock(canonical_user)
        if old_sock is not None:
            self._kick_user_socket(old_sock, "Logged in from web browser.")
        old_sid = self._find_web_sid(canonical_user)
        if old_sid is not None:
            self._kick_web_session(old_sid, "Logged in from another browser tab.")

        sid = secrets.token_hex(16)
        now = time.time()
        initial_events: deque[dict[str, Any]] = deque(maxlen=200)
        initial_events.append(self._presence_payload())
        if acct["role"] == "admin":
            with self.log_lock:
                initial_events.append({"type": "server_log_history", "entries": list(self.log_history)})

        with self.web_lock:
            self.web_sessions[sid] = {
                "user": canonical_user,
                "role": acct["role"],
                "joined_at": now,
                "created_at": acct.get("created_at", now),
                "last_seen": now,
                "events": initial_events,
                "kicked": "",
            }

        self._broadcast_all(self._presence_payload())
        self._broadcast_all(
            {
                "type": "system",
                "event": "join",
                "user": canonical_user,
                "text": f"{canonical_user} [{acct['role'].upper()}] joined via Web",
                "ts": time.strftime("%H:%M:%S"),
            }
        )
        self._push_accounts_to_staff()
        self._log(f"[WEB LOGIN] {canonical_user} ({acct['role']}) from {ip}")
        return {
            "ok": True,
            "sid": sid,
            "user": canonical_user,
            "role": acct["role"],
            "created_at": acct.get("created_at", now),
        }

    def handle_web_logout(self, sid: str) -> dict[str, Any]:
        removed_user = ""
        with self.web_lock:
            sess = self.web_sessions.pop(sid, None)
            if sess is not None and not sess.get("kicked"):
                removed_user = sess["user"]
        if removed_user:
            self._log(f"[WEB LEAVE] {removed_user}")
            if self.running:
                self._broadcast_all(self._presence_payload())
                self._broadcast_all(
                    {
                        "type": "system",
                        "event": "leave",
                        "user": removed_user,
                        "text": f"{removed_user} went offline",
                        "ts": time.strftime("%H:%M:%S"),
                    }
                )
                self._push_accounts_to_staff()
        return {"ok": True}

    def handle_web_poll(self, sid: str) -> dict[str, Any]:
        with self.web_lock:
            sess = self.web_sessions.get(sid)
            if sess is None:
                return {"ok": False, "message": "Session expired or invalid."}
            sess["last_seen"] = time.time()
            events = list(sess["events"])
            sess["events"].clear()
            if sess.get("kicked"):
                self.web_sessions.pop(sid, None)
        return {"ok": True, "events": events}

    def handle_web_chat(self, sid: str, text: str) -> dict[str, Any]:
        msg_text = (text or "").strip()
        if not msg_text:
            return {"ok": False, "message": "Empty message."}
        with self.web_lock:
            sess = self.web_sessions.get(sid)
            if sess is None or sess.get("kicked"):
                return {"ok": False, "message": "Session expired."}
            sess["last_seen"] = time.time()
            sender = sess["user"]
            role = sess["role"]

        is_muted, rem = self.auth.check_muted(sender)
        if is_muted:
            self._log(f"[WEB BLOCKED] Muted user {sender} attempted to send chat")
            return {
                "ok": False,
                "message": f"You are muted ({format_remaining(rem)} remaining) and cannot send messages.",
            }

        enc_body = encrypt_message(msg_text, _SHARED_WEB_KEY)
        payload = {
            "type": "chat",
            "proto": "TCP",
            "sender": sender,
            "role": role,
            "enc": True,
            "body": enc_body,
            "seq": 0,
            "ts": time.strftime("%H:%M:%S"),
        }
        self._broadcast_all(payload)
        self._log(f"[WEB CHAT] {sender} len={len(msg_text)}")
        return {"ok": True}

    def handle_web_accounts(self, sid: str) -> dict[str, Any]:
        with self.web_lock:
            sess = self.web_sessions.get(sid)
            if sess is None or sess.get("kicked"):
                return {"ok": False, "message": "Session expired."}
            if sess.get("role") not in ("admin", "moderator"):
                return {"ok": False, "message": "Permission denied."}
            sess["last_seen"] = time.time()
        payload = self._accounts_list_payload()
        return {"ok": True, "accounts": payload["accounts"]}

    def handle_web_mod(
        self,
        sid: str,
        action: str,
        target: str,
        duration_sec: float,
        new_role: str,
    ) -> dict[str, Any]:
        with self.web_lock:
            sess = self.web_sessions.get(sid)
            if sess is None or sess.get("kicked"):
                return {"ok": False, "message": "Session expired."}
            sess["last_seen"] = time.time()
            actor = sess["user"]
        ok, msg = self._apply_moderation_and_notify(actor, target, action, duration_sec, new_role)
        return {"ok": ok, "message": msg}

    def _require_web_session(self, sid: str, admin_only: bool = False) -> tuple[int, dict[str, Any] | None, str]:
        with self.web_lock:
            sess = self.web_sessions.get(sid)
            if sess is None or sess.get("kicked"):
                return 401, None, "Authentication required."
            sess["last_seen"] = time.time()
            snap = {"user": sess["user"], "role": sess["role"]}
        if admin_only and snap["role"] != "admin":
            return 403, None, "Admin permission required."
        return 200, snap, ""

    def handle_web_urls(self, sid: str) -> tuple[int, dict[str, Any]]:
        code, _snap, err = self._require_web_session(sid, admin_only=True)
        if code != 200:
            return code, {"ok": False, "message": err}
        urls = self._urls_payload()
        return 200, {
            "ok": True,
            "local_url": urls["local_url"],
            "lan_url": urls["lan_url"],
            "public_url": urls["public_url"],
            "tcp_port": self.tcp_port,
            "udp_port": self.udp_port,
            "http_port": self.http_port,
        }

    def handle_web_public_url(self, sid: str) -> tuple[int, dict[str, Any]]:
        code, _snap, err = self._require_web_session(sid, admin_only=True)
        if code != 200:
            return code, {"ok": False, "message": err}
        if self.auth.uses_default_admin_password():
            return 400, {
                "ok": False,
                "message": "Change the default admin password before creating a public link.",
            }
        if self.public_url:
            return 200, {"ok": True, "public_url": self.public_url, "message": "Public link is active."}
        self.start_public_tunnel()
        return 200, {"ok": True, "public_url": self.public_url, "message": "Creating public link..."}

    def handle_web_password(self, sid: str, current_password: str, new_password: str) -> tuple[int, dict[str, Any]]:
        code, snap, err = self._require_web_session(sid, admin_only=False)
        if code != 200 or snap is None:
            return code, {"ok": False, "message": err}
        ok, msg = self.auth.change_password(snap["user"], current_password, new_password)
        if ok:
            self._log(f"[PASSWORD] {snap['user']} updated account password")
            return 200, {"ok": True, "message": msg}
        return 400, {"ok": False, "message": msg}

    def handle_web_burst(self, sid: str, mode: str, loss: Any) -> tuple[int, dict[str, Any]]:
        code, _snap, err = self._require_web_session(sid, admin_only=True)
        if code != 200:
            return code, {"ok": False, "message": err}
        proto = str(mode or "").lower()
        if proto not in ("tcp", "udp"):
            return 400, {"ok": False, "message": "Mode must be 'tcp' or 'udp'."}
        try:
            loss_val = max(0.0, min(80.0, float(loss if loss is not None else 0.0)))
        except (TypeError, ValueError):
            return 400, {"ok": False, "message": "Loss must be a number between 0 and 80."}

        if proto == "tcp":
            results = [True, True, True, True, True]
            effective_loss = 0.0
        else:
            results = [random.uniform(0.0, 100.0) >= loss_val for _ in range(5)]
            effective_loss = loss_val

        delivered = sum(1 for r in results if r)
        lost = 5 - delivered
        self._log(f"[BURST SIM] mode={proto.upper()} loss={effective_loss:.0f}% delivered={delivered}/5")
        return 200, {
            "ok": True,
            "simulation": True,
            "mode": proto,
            "loss": effective_loss,
            "results": results,
            "delivered": delivered,
            "lost": lost,
        }

    def _web_reaper_loop(self) -> None:
        while self.running:
            time.sleep(5.0)
            now = time.time()
            expired_users: list[str] = []
            with self.web_lock:
                for sid in list(self.web_sessions.keys()):
                    sess = self.web_sessions[sid]
                    if now - float(sess["last_seen"]) > 25.0:
                        self.web_sessions.pop(sid, None)
                        if not sess.get("kicked"):
                            expired_users.append(sess["user"])
            for uname in expired_users:
                self._log(f"[WEB TIMEOUT] {uname}")
                if self.running:
                    self._broadcast_all(self._presence_payload())
                    self._broadcast_all(
                        {
                            "type": "system",
                            "event": "leave",
                            "user": uname,
                            "text": f"{uname} went offline",
                            "ts": time.strftime("%H:%M:%S"),
                        }
                    )
                    self._push_accounts_to_staff()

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
                        old_sid = self._find_web_sid(canonical_user)
                        if old_sid is not None:
                            self._kick_web_session(old_sid, "Logged in from desktop app.")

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
                            self._send_tcp(conn, self._urls_payload())

                        self._broadcast_all(self._presence_payload())
                        self._broadcast_all(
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

                        self._broadcast_all(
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

                    elif mtype == "start_public_url":
                        with self.lock:
                            cinfo = self.clients.get(conn)
                        if cinfo is None or cinfo.get("role") != "admin":
                            self._send_tcp(conn, {"type": "mod_result", "ok": False, "message": "Permission denied."})
                            continue
                        if self.public_url:
                            self._send_tcp(conn, self._urls_payload())
                        else:
                            self.start_public_tunnel()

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

                        ok, result_msg = self._apply_moderation_and_notify(
                            actor, target, action, duration_sec, new_role
                        )
                        self._send_tcp(conn, {"type": "mod_result", "ok": ok, "message": result_msg})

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
                self._broadcast_all(self._presence_payload())
                self._broadcast_all(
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

                out_obj = {
                    "type": "chat",
                    "proto": "UDP",
                    "sender": sender_name,
                    "role": sender_role,
                    "enc": bool(msg.get("enc")),
                    "body": msg.get("body", ""),
                    "seq": msg.get("seq"),
                    "ts": time.strftime("%H:%M:%S"),
                }
                out_packet = json.dumps(out_obj, ensure_ascii=False).encode("utf-8")
                for target_addr in udp_targets:
                    try:
                        self.udp_sock.sendto(out_packet, target_addr)
                    except OSError:
                        pass
                self._queue_web_broadcast(out_obj)
                self._log(f"[UDP CHAT] {sender_name} seq={msg.get('seq')} enc={bool(msg.get('enc'))}")


def main() -> None:
    parser = argparse.ArgumentParser(description="NetChat Suite Dual TCP/UDP + Web Server")
    parser.add_argument("--host", default="0.0.0.0", help="Bind IP address (default: 0.0.0.0)")
    parser.add_argument("--tcp-port", type=int, default=5000, help="TCP port (default: 5000)")
    parser.add_argument("--udp-port", type=int, default=5001, help="UDP port (default: 5001)")
    parser.add_argument("--http-port", type=int, default=8080, help="Web Join URL HTTP port (default: 8080)")
    parser.add_argument("--public", action="store_true", help="Automatically create a public internet tunnel URL")
    parser.add_argument("--db", default="", help="Path to user accounts JSON database")
    args = parser.parse_args()

    server = ChatServer(
        host=args.host,
        tcp_port=args.tcp_port,
        udp_port=args.udp_port,
        http_port=args.http_port,
        db_path=args.db or None,
        enable_public=args.public,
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
