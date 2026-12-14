from __future__ import annotations

import argparse
import ctypes
import json
import random
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from ctypes import wintypes
from pathlib import Path
from typing import Any

from auth_store import AuthStore, format_remaining
from crypto_utils import decrypt_message, encrypt_message
from qr_utils import make_qr_png
from web_bridge import WebBridge

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[mK]")
_CF_URL_RE = re.compile(r"https://[A-Za-z0-9.-]+\.trycloudflare\.com")
_LHR_URL_RE = re.compile(r"https://[A-Za-z0-9.-]+\.lhr\.life")
_SHARED_WEB_KEY = "netlab2026"
_MIGRATE_FILES = ("users_db.json", "sessions_db.json", "chat_db.json")


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _bundle_dir() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def _resolve_cloudflared_path() -> Path | None:
    candidates = [
        _bundle_dir() / "tools" / "cloudflared.exe",
        _app_dir() / "tools" / "cloudflared.exe",
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


def _ensure_writable_dir(path: Path) -> None:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".porttalk_write_{secrets.token_hex(6)}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        raise RuntimeError(f"Data folder is not writable (read-only): {path} ({exc})") from exc


def _migrate_legacy_data(src_dir: Path, data_dir: Path) -> None:
    if src_dir.resolve() == data_dir.resolve():
        return
    for fname in _MIGRATE_FILES:
        src = src_dir / fname
        dst = data_dir / fname
        if src.is_file() and not dst.exists():
            shutil.copy2(src, dst)


def _apply_bind_opts(sock: socket.socket) -> None:
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)


class _IoCounters(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class _JobBasicLimit(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _JobExtendedLimit(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _JobBasicLimit),
        ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def _create_kill_job() -> Any:
    if sys.platform != "win32":
        return None
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return None
    info = _JobExtendedLimit()
    info.BasicLimitInformation.LimitFlags = 0x2000
    ok = kernel32.SetInformationJobObject(
        job,
        9,
        ctypes.byref(info),
        ctypes.sizeof(info),
    )
    if not ok:
        kernel32.CloseHandle(job)
        return None
    return job


def _assign_proc_to_job(job: Any, proc: subprocess.Popen[Any]) -> None:
    if sys.platform != "win32" or not job:
        return
    handle = getattr(proc, "_handle", None)
    if handle is None:
        return
    kernel32 = ctypes.windll.kernel32
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel32.AssignProcessToJobObject(job, wintypes.HANDLE(int(handle)))


def extract_public_url(line: str) -> str:
    clean = _ANSI_RE.sub("", line or "").strip()
    if not clean:
        return ""
    cf_matches = _CF_URL_RE.findall(clean)
    if cf_matches:
        return cf_matches[0]
    if clean.startswith("{"):
        try:
            obj = json.loads(clean)
            if isinstance(obj, dict) and isinstance(obj.get("data"), dict):
                addr = str(obj["data"].get("address", "")).strip()
                lower_addr = addr.lower()
                if addr and "." in addr and lower_addr not in ("localhost.run", "admin.localhost.run"):
                    return addr if lower_addr.startswith("https://") else f"https://{addr}"
        except json.JSONDecodeError:
            pass
    matches = _LHR_URL_RE.findall(clean)
    return matches[0] if matches else ""


def dm_room_id(u1: str, u2: str) -> str:
    a, b = sorted([u1.strip().lower(), u2.strip().lower()])
    return f"dm:{a}:{b}"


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
        admin_port: int | None = None,
    ) -> None:
        self.host = host
        self.tcp_port = tcp_port
        self.udp_port = udp_port
        self.http_port = http_port
        self.admin_port = (0 if http_port == 0 else 8081) if admin_port is None else admin_port
        self.enable_public = enable_public
        self.lan_ip = get_lan_ip()
        self.public_url = ""

        if db_path:
            resolved_db = Path(db_path)
            _ensure_writable_dir(resolved_db.parent)
        else:
            app_root = _app_dir()
            data_dir = app_root / "data"
            _ensure_writable_dir(data_dir)
            _migrate_legacy_data(app_root, data_dir)
            resolved_db = data_dir / "users_db.json"

        self.data_dir = resolved_db.parent
        secret_file = self.data_dir / "secret.key"
        if not secret_file.exists():
            secret_file.write_text(secrets.token_hex(32), encoding="utf-8")

        self.sessions_path = self.data_dir / "sessions_db.json"
        self.chat_db_path = self.data_dir / "chat_db.json"
        self.log_file_path = self.data_dir / "server.log"
        self.auth = AuthStore(resolved_db)

        self.clients: dict[socket.socket, dict[str, Any]] = {}
        self.lock = threading.Lock()
        self.web_sessions: dict[str, dict[str, Any]] = {}
        self.web_lock = threading.Lock()
        self._host_tokens: dict[str, float] = {}
        self._token_lock = threading.Lock()
        self.sessions_io_lock = threading.Lock()
        self.chat_io_lock = threading.Lock()
        self.rooms_lock = threading.Lock()
        self.groups: dict[str, dict[str, Any]] = {}
        self.dm_pairs: dict[str, tuple[str, str]] = {}
        self.room_history: dict[str, deque[dict[str, Any]]] = {"lab": deque(maxlen=120)}
        self.read_receipts: dict[str, dict[str, int]] = {}
        self.next_msg_id: int = 1
        self.log_history: deque[str] = deque(maxlen=200)
        self.log_lock = threading.Lock()
        self.running = False

        self.tcp_sock: socket.socket | None = None
        self.udp_sock: socket.socket | None = None
        self.web_bridge: WebBridge | None = None
        self.admin_bridge: WebBridge | None = None
        self._tcp_thread: threading.Thread | None = None
        self._udp_thread: threading.Thread | None = None
        self._reaper_thread: threading.Thread | None = None
        self._tunnel_proc: subprocess.Popen | None = None
        self._tunnel_lock = threading.Lock()
        self._tunnel_job = _create_kill_job()
        self._load_chat_db()
        self._load_web_sessions()

    def start(self) -> None:
        if self.running:
            return

        tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        _apply_bind_opts(tcp_sock)
        try:
            tcp_sock.bind((self.host, self.tcp_port))
            tcp_sock.listen(32)
        except OSError as exc:
            tcp_sock.close()
            raise RuntimeError(f"TCP port {self.tcp_port} is already in use ({exc}).") from exc
        self.tcp_sock = tcp_sock
        self.tcp_port = self.tcp_sock.getsockname()[1]

        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        _apply_bind_opts(udp_sock)
        try:
            udp_sock.bind((self.host, self.udp_port))
        except OSError as exc:
            udp_sock.close()
            self.tcp_sock.close()
            self.tcp_sock = None
            raise RuntimeError(f"UDP port {self.udp_port} is already in use ({exc}).") from exc
        self.udp_sock = udp_sock
        self.udp_port = self.udp_sock.getsockname()[1]

        self.web_bridge = WebBridge(self, host=self.host, port=self.http_port, is_admin_listener=False)
        try:
            self.web_bridge.start()
        except OSError as exc:
            self.web_bridge = None
            self.udp_sock.close()
            self.tcp_sock.close()
            self.udp_sock = None
            self.tcp_sock = None
            raise RuntimeError(f"Web HTTP port {self.http_port} is already in use ({exc}).") from exc
        self.http_port = self.web_bridge.port

        self.admin_bridge = WebBridge(self, host="127.0.0.1", port=self.admin_port, is_admin_listener=True)
        try:
            self.admin_bridge.start()
        except OSError as exc:
            self.admin_bridge = None
            self.web_bridge.stop()
            self.web_bridge = None
            self.udp_sock.close()
            self.tcp_sock.close()
            self.udp_sock = None
            self.tcp_sock = None
            raise RuntimeError(f"Admin HTTP port {self.admin_port} is already in use ({exc}).") from exc
        self.admin_port = self.admin_bridge.port

        self.running = True
        self._tcp_thread = threading.Thread(target=self._tcp_accept_loop, daemon=True)
        self._udp_thread = threading.Thread(target=self._udp_receive_loop, daemon=True)
        self._reaper_thread = threading.Thread(target=self._web_reaper_loop, daemon=True)
        self._tcp_thread.start()
        self._udp_thread.start()
        self._reaper_thread.start()

        self._log(
            f"[SERVER] Started on {self.host} | TCP:{self.tcp_port} | UDP:{self.udp_port} | Web:{self.http_port} | Admin:127.0.0.1:{self.admin_port}"
        )
        self._log(f"[JOIN URL (LAN)] http://{self.lan_ip}:{self.http_port}")

        if self.enable_public:
            self.start_public_tunnel()

    def issue_host_token(self) -> str:
        now = time.time()
        tok = secrets.token_urlsafe(32)
        with self._token_lock:
            expired = [k for k, exp in self._host_tokens.items() if exp <= now]
            for k in expired:
                self._host_tokens.pop(k, None)
            self._host_tokens[tok] = now + 120.0
        return tok

    def exchange_host_token(self, token: str) -> tuple[int, str, str]:
        clean = (token or "").strip()
        if not clean:
            return 403, "", "Invalid or expired host token."
        now = time.time()
        with self._token_lock:
            exp = self._host_tokens.pop(clean, 0.0)
        if exp <= now:
            return 403, "", "Invalid or expired host token."
        now = time.time()
        admin_acct = {
            "username": "Host Admin",
            "role": "admin",
            "created_at": now,
        }
        res = self._create_web_session(
            admin_acct,
            "127.0.0.1",
            log_tag="HOST ADMIN",
            admin_only_listener=True,
        )
        return 200, str(res["sid"]), ""

    def stop(self) -> None:
        self._log("[SERVER] Stopping...")
        self.running = False
        self.stop_public_tunnel()
        if self.admin_bridge is not None:
            self.admin_bridge.stop()
            self.admin_bridge = None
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
        self._save_chat_db()
        self._save_web_sessions()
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

    def start_public_tunnel(self) -> tuple[bool, str]:
        cf_path = _resolve_cloudflared_path()
        if cf_path is None:
            msg = "Bundled cloudflared.exe not found."
            self._log(f"[PUBLIC URL FAILED] {msg}")
            return False, msg

        with self._tunnel_lock:
            if self._tunnel_proc is not None and self._tunnel_proc.poll() is None:
                return True, "Public link is active." if self.public_url else "Creating public link..."
            self._log("[PUBLIC URL] Starting Cloudflare public tunnel...")
            try:
                proc = subprocess.Popen(
                    [
                        str(cf_path),
                        "tunnel",
                        "--no-autoupdate",
                        "--url",
                        f"http://127.0.0.1:{self.http_port}",
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            except OSError as exc:
                msg = f"Could not launch cloudflared.exe: {exc}"
                self._log(f"[PUBLIC URL FAILED] {msg}")
                return False, msg
            _assign_proc_to_job(self._tunnel_job, proc)
            self._tunnel_proc = proc

        threading.Thread(target=self._read_tunnel_output, args=(proc,), daemon=True).start()
        return True, "Creating public link..."

    def _read_tunnel_output(self, proc: subprocess.Popen) -> None:
        if proc.stdout is None:
            return
        try:
            for raw_line in proc.stdout:
                if not self.running:
                    break
                match = extract_public_url(raw_line)
                if match and self.public_url != match:
                    self.public_url = match
                    self._log(f"[PUBLIC URL] Share this link with anyone: {match}")
                    self._push_urls_to_admins()
        except OSError:
            pass
        finally:
            if self.running:
                should_notify = False
                with self._tunnel_lock:
                    if self._tunnel_proc is proc:
                        self._tunnel_proc = None
                        self.public_url = ""
                        should_notify = True
                if should_notify:
                    self._log("[PUBLIC URL] Tunnel closed.")
                    self._push_urls_to_admins()

    def stop_public_tunnel(self) -> None:
        with self._tunnel_lock:
            proc = self._tunnel_proc
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=2.0)
                except (OSError, subprocess.TimeoutExpired):
                    try:
                        proc.kill()
                    except OSError:
                        pass
            self._tunnel_proc = None
            self.public_url = ""

    def _log(self, text: str) -> None:
        entry = f"[{time.strftime('%H:%M:%S')}] {text}"
        try:
            print(entry)
        except UnicodeEncodeError:
            print(entry.encode("ascii", "replace").decode("ascii"))
        with self.log_lock:
            self.log_history.append(entry)
            try:
                self.log_file_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_file_path.open("a", encoding="utf-8", errors="replace") as lf:
                    lf.write(entry + "\n")
            except OSError:
                pass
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
        copy = dict(payload)
        if copy.get("type") == "chat":
            copy.setdefault("room", "lab")
            if copy.get("enc"):
                ok, plain = decrypt_message(str(copy.get("body", "")), _SHARED_WEB_KEY)
                copy["enc"] = False
                copy["body"] = plain if ok else str(copy.get("body", ""))
        elif copy.get("type") == "system":
            copy.setdefault("room", "lab")
        return copy

    def _next_msg_id_locked(self) -> int:
        mid = self.next_msg_id
        self.next_msg_id += 1
        return mid

    def _save_chat_db(self) -> None:
        with self.rooms_lock:
            snapshot = {
                "next_msg_id": self.next_msg_id,
                "groups": {
                    gid: {
                        "id": grp["id"],
                        "name": grp["name"],
                        "creator": grp["creator"],
                        "members": sorted(grp["members"]),
                        "created_at": float(grp.get("created_at", time.time())),
                    }
                    for gid, grp in self.groups.items()
                },
                "dm_pairs": {rid: [pair[0], pair[1]] for rid, pair in self.dm_pairs.items()},
                "room_history": {
                    rid: list(hist)[-120:]
                    for rid, hist in self.room_history.items()
                },
                "read_receipts": {
                    ukey: dict(rmap)
                    for ukey, rmap in self.read_receipts.items()
                },
            }
        with self.chat_io_lock:
            try:
                self.chat_db_path.parent.mkdir(parents=True, exist_ok=True)
                tmp_path = self.chat_db_path.with_suffix(".tmp")
                tmp_path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
                tmp_path.replace(self.chat_db_path)
            except OSError:
                pass

    def _load_chat_db(self) -> None:
        if not self.chat_db_path.exists():
            return
        try:
            raw = json.loads(self.chat_db_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(raw, dict):
            return
        max_id = 0
        groups_loaded: dict[str, dict[str, Any]] = {}
        raw_groups = raw.get("groups", {})
        if isinstance(raw_groups, dict):
            for gid, grp in raw_groups.items():
                if not isinstance(gid, str) or not isinstance(grp, dict):
                    continue
                members_raw = grp.get("members", [])
                if not isinstance(members_raw, list):
                    continue
                members_set = {str(m).strip().lower() for m in members_raw if str(m).strip()}
                if not members_set:
                    continue
                groups_loaded[gid] = {
                    "id": gid,
                    "name": str(grp.get("name", "Group")),
                    "creator": str(grp.get("creator", "")),
                    "members": members_set,
                    "created_at": float(grp.get("created_at", time.time()) or time.time()),
                }

        dms_loaded: dict[str, tuple[str, str]] = {}
        raw_dms = raw.get("dm_pairs", {})
        if isinstance(raw_dms, dict):
            for rid, pair in raw_dms.items():
                if isinstance(rid, str) and isinstance(pair, list) and len(pair) == 2:
                    dms_loaded[rid] = (str(pair[0]).lower(), str(pair[1]).lower())

        hist_loaded: dict[str, deque[dict[str, Any]]] = {"lab": deque(maxlen=120)}
        raw_hist = raw.get("room_history", {})
        if isinstance(raw_hist, dict):
            for rid, msgs in raw_hist.items():
                if not isinstance(rid, str) or not isinstance(msgs, list):
                    continue
                dq: deque[dict[str, Any]] = deque(maxlen=120)
                for m in msgs[-120:]:
                    if isinstance(m, dict):
                        item = dict(m)
                        mid = int(item.get("id", 0) or 0)
                        if mid > max_id:
                            max_id = mid
                        dq.append(item)
                hist_loaded[rid] = dq

        reads_loaded: dict[str, dict[str, int]] = {}
        raw_reads = raw.get("read_receipts", {})
        if isinstance(raw_reads, dict):
            for ukey, rmap in raw_reads.items():
                if isinstance(ukey, str) and isinstance(rmap, dict):
                    reads_loaded[ukey.lower()] = {
                        str(r): int(v or 0)
                        for r, v in rmap.items()
                        if isinstance(r, str)
                    }

        with self.rooms_lock:
            self.groups = groups_loaded
            self.dm_pairs = dms_loaded
            self.room_history = hist_loaded
            self.read_receipts = reads_loaded
            stored_next = int(raw.get("next_msg_id", 1) or 1)
            self.next_msg_id = max(stored_next, max_id + 1, 1)

    def _queue_web_broadcast(self, payload: dict[str, Any]) -> None:
        web_ev = self._to_web_event(payload)
        saved_room = False
        if web_ev.get("type") in ("chat", "system"):
            with self.rooms_lock:
                web_ev["id"] = self._next_msg_id_locked()
                web_ev["at"] = float(web_ev.get("at") or time.time())
                hist = self.room_history.setdefault("lab", deque(maxlen=120))
                hist.append(dict(web_ev))
                if web_ev.get("type") == "chat" and web_ev.get("sender"):
                    skey = str(web_ev["sender"]).lower()
                    ureads = self.read_receipts.setdefault(skey, {})
                    ureads["lab"] = max(int(ureads.get("lab", 0)), int(web_ev["id"]))
            saved_room = True
        if saved_room:
            self._save_chat_db()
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

    def _save_web_sessions(self) -> None:
        with self.web_lock:
            snapshot = {
                sid: {
                    "user": sess["user"],
                    "role": sess["role"],
                    "created_at": float(sess.get("created_at", time.time())),
                    "joined_at": float(sess.get("joined_at", time.time())),
                    "last_seen": float(sess.get("last_seen", time.time())),
                }
                for sid, sess in self.web_sessions.items()
                if not sess.get("kicked") and not sess.get("admin_only_listener")
            }
        with self.sessions_io_lock:
            try:
                self.sessions_path.parent.mkdir(parents=True, exist_ok=True)
                tmp_path = self.sessions_path.with_suffix(".tmp")
                tmp_path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
                tmp_path.replace(self.sessions_path)
            except OSError:
                pass

    def _load_web_sessions(self) -> None:
        if not self.sessions_path.exists():
            return
        try:
            raw = json.loads(self.sessions_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(raw, dict):
            return
        now = time.time()
        acct_map = {a["username"].lower(): a for a in self.auth.list_accounts()}
        loaded: dict[str, dict[str, Any]] = {}
        for sid, entry in raw.items():
            if not isinstance(sid, str) or not sid or not isinstance(entry, dict):
                continue
            last_seen = float(entry.get("last_seen", 0.0) or 0.0)
            if now - last_seen > 86400.0:
                continue
            uname = str(entry.get("user", "")).strip()
            acct = acct_map.get(uname.lower())
            if acct is None or acct.get("banned") or float(acct.get("suspended_until", 0.0)) > now:
                continue
            loaded[sid] = {
                "user": acct["username"],
                "role": acct["role"],
                "joined_at": float(entry.get("joined_at", now) or now),
                "created_at": float(acct.get("created_at", now) or now),
                "last_seen": last_seen,
                "events": deque(maxlen=200),
                "kicked": "",
            }
        if loaded:
            with self.web_lock:
                self.web_sessions.update(loaded)

    def _find_web_sids(self, username: str) -> list[str]:
        key = username.strip().lower()
        with self.web_lock:
            return [
                sid
                for sid, sess in self.web_sessions.items()
                if not sess.get("kicked") and not sess.get("admin_only_listener") and sess["user"].lower() == key
            ]

    def _find_web_sid(self, username: str) -> str | None:
        sids = self._find_web_sids(username)
        return sids[0] if sids else None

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
            self._save_web_sessions()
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

    def _purge_user_from_rooms(self, username: str) -> None:
        ukey = (username or "").strip().lower()
        if not ukey:
            return
        with self.rooms_lock:
            for gid in list(self.groups.keys()):
                grp = self.groups[gid]
                grp["members"].discard(ukey)
                if not grp["members"]:
                    self.groups.pop(gid, None)
                    self.room_history.pop(gid, None)
            for rid in list(self.dm_pairs.keys()):
                if ukey in self.dm_pairs[rid]:
                    self.dm_pairs.pop(rid, None)
                    self.room_history.pop(rid, None)
            self.read_receipts.pop(ukey, None)
        self._save_chat_db()

    def _apply_moderation_and_notify(
        self,
        actor: str,
        target: str,
        action: str,
        duration_sec: float,
        new_role: str,
        actor_role_override: str = "",
    ) -> tuple[bool, str]:
        ok, result_msg, updated = self.auth.apply_moderation(
            actor, target, action, duration_sec, new_role, actor_role_override=actor_role_override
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
        target_sids = self._find_web_sids(target_name)

        if action in ("ban", "suspend", "kick"):
            if target_sock is not None:
                self._kick_user_socket(target_sock, result_msg)
            for target_sid in target_sids:
                self._kick_web_session(target_sid, result_msg)
            if action == "kick":
                self._purge_user_from_rooms(target_name)
                self._push_rooms_to_users()
            elif action == "ban":
                self._push_rooms_to_users()
        elif action == "unban":
            self._push_rooms_to_users()
        elif action in ("mute", "unmute"):
            if target_sock is not None:
                self._send_tcp(target_sock, {"type": "mod_notice", "text": f"🛡️ {result_msg}"})
            if target_sids:
                with self.web_lock:
                    for target_sid in target_sids:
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
            if target_sids:
                with self.web_lock:
                    for target_sid in target_sids:
                        sess = self.web_sessions.get(target_sid)
                        if sess is not None and not sess.get("kicked"):
                            sess["role"] = updated["role"]
                            sess["events"].append(
                                {"type": "role_updated", "role": updated["role"], "message": result_msg}
                            )
                self._save_web_sessions()
            self._broadcast_all(self._presence_payload())

        self._push_accounts_to_staff()
        return True, result_msg

    def handle_web_register(self, username: str, password: str, ip: str) -> dict[str, Any]:
        req_user = (username or "").strip()
        ok, text = self.auth.register_user(req_user, password, role="user")
        if ok:
            self._log(f"[REGISTER] Created account '{req_user}' from {ip} (Web)")
            self._push_accounts_to_staff()
            self._push_rooms_to_users()
        else:
            self._log(f"[REGISTER FAILED] '{req_user}' from {ip} (Web): {text}")
        return {"ok": ok, "message": text, "user": req_user}

    def _create_web_session(
        self,
        acct: dict[str, Any],
        ip: str,
        log_tag: str = "WEB LOGIN",
        admin_only_listener: bool = False,
    ) -> dict[str, Any]:
        canonical_user = acct["username"]
        old_sock = self._find_client_sock(canonical_user)
        if old_sock is not None:
            self._kick_user_socket(old_sock, "Logged in from web browser.")

        sid = secrets.token_hex(16)
        now = time.time()
        log_entries: list[str] = []
        initial_events: deque[dict[str, Any]] = deque(maxlen=200)
        initial_events.append(self._presence_payload())
        if acct["role"] == "admin":
            with self.log_lock:
                log_entries = list(self.log_history)
            initial_events.append({"type": "server_log_history", "entries": list(log_entries)})

        with self.web_lock:
            self.web_sessions[sid] = {
                "user": canonical_user,
                "role": acct["role"],
                "admin_only_listener": admin_only_listener,
                "joined_at": now,
                "created_at": acct.get("created_at", now),
                "last_seen": now,
                "events": initial_events,
                "kicked": "",
            }
        if not admin_only_listener:
            self._save_web_sessions()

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
        self._log(f"[{log_tag}] {canonical_user} ({acct['role']}) from {ip}")
        return {
            "ok": True,
            "sid": sid,
            "user": canonical_user,
            "role": acct["role"],
            "created_at": acct.get("created_at", now),
            "joined_at": now,
            "log_history": log_entries,
        }

    def handle_web_login(
        self,
        username: str,
        password: str,
        ip: str,
    ) -> dict[str, Any]:
        req_user = (username or "").strip()
        ok, text, acct = self.auth.authenticate_with_limit(req_user, password, ip)
        if not ok or acct is None:
            self._log(f"[AUTH FAILED] '{req_user}' from {ip} (Web): {text}")
            return {"ok": False, "message": text}
        if acct["role"] == "admin":
            msg = "Admin login is not allowed on the public listener."
            self._log(f"[AUTH FAILED] '{req_user}' from {ip} (Web): {msg}")
            return {"ok": False, "message": msg}
        return self._create_web_session(acct, ip)

    def handle_web_logout(self, sid: str, on_admin_listener: bool = False) -> dict[str, Any]:
        removed_user = ""
        sess = None
        with self.web_lock:
            cand = self.web_sessions.get(sid)
            if cand is not None and bool(cand.get("admin_only_listener")) == on_admin_listener:
                sess = self.web_sessions.pop(sid, None)
                if sess is not None and not sess.get("kicked"):
                    removed_user = sess["user"]
        if sess is not None and not on_admin_listener:
            self._save_web_sessions()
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

    def handle_web_poll(self, sid: str, on_admin_listener: bool = False) -> dict[str, Any]:
        with self.web_lock:
            sess = self.web_sessions.get(sid)
            if sess is None:
                return {"ok": False, "message": "Session expired or invalid."}
            is_host_admin = bool(sess.get("admin_only_listener")) or sess.get("role") == "admin"
            if on_admin_listener != is_host_admin:
                return {"ok": False, "message": "Session not valid for this listener."}
            sess["last_seen"] = time.time()
            events = list(sess["events"])
            sess["events"].clear()
            if sess.get("kicked"):
                self.web_sessions.pop(sid, None)
        return {"ok": True, "events": events}

    def handle_web_session(self, sid: str, on_admin_listener: bool = False) -> tuple[int, dict[str, Any]]:
        if not sid:
            return 401, {"ok": False, "message": "Session expired or invalid."}
        with self.web_lock:
            sess = self.web_sessions.get(sid)
            if sess is None or sess.get("kicked"):
                return 401, {"ok": False, "message": "Session expired or invalid."}
            is_host_admin = bool(sess.get("admin_only_listener")) or sess.get("role") == "admin"
            if on_admin_listener != is_host_admin:
                return 403, {"ok": False, "message": "Session not valid for this listener."}
            now = time.time()
            sess["last_seen"] = now
            user = sess["user"]
            role = sess["role"]
            created_at = sess.get("created_at", now)
            joined_at = sess.get("joined_at", now)
        presence_payload = self._presence_payload()
        with self.web_lock:
            sess = self.web_sessions.get(sid)
            if sess is not None and not sess.get("kicked"):
                sess["events"].append(presence_payload)
        log_hist: list[str] = []
        if role == "admin" and on_admin_listener:
            with self.log_lock:
                log_hist = list(self.log_history)
        return 200, {
            "ok": True,
            "sid": "host-cookie" if on_admin_listener else sid,
            "user": user,
            "role": role,
            "created_at": created_at,
            "joined_at": joined_at,
            "log_history": log_hist,
        }

    def _push_rooms_to_users(self, target_keys: set[str] | None = None) -> None:
        with self.web_lock:
            for sess in self.web_sessions.values():
                if sess.get("kicked"):
                    continue
                if target_keys is None or sess["user"].lower() in target_keys:
                    sess["events"].append({"type": "rooms_updated"})

    def _send_room_event(self, room_id: str, event: dict[str, Any], target_keys: set[str]) -> None:
        with self.rooms_lock:
            event["id"] = self._next_msg_id_locked()
            event["at"] = float(event.get("at") or time.time())
            hist = self.room_history.setdefault(room_id, deque(maxlen=120))
            hist.append(dict(event))
            if event.get("type") == "chat" and event.get("sender"):
                skey = str(event["sender"]).lower()
                ureads = self.read_receipts.setdefault(skey, {})
                ureads[room_id] = max(int(ureads.get(room_id, 0)), int(event["id"]))
        self._save_chat_db()
        with self.web_lock:
            for sess in self.web_sessions.values():
                if not sess.get("kicked") and sess["user"].lower() in target_keys:
                    sess["events"].append(dict(event))

    def _readable_preview_text(self, ev: dict[str, Any]) -> str:
        raw = str(ev.get("body", "") if ev.get("type") == "chat" else ev.get("text", ""))
        if raw.startswith("ENC$"):
            ok, plain = decrypt_message(raw, _SHARED_WEB_KEY)
            return plain if ok else "[Encrypted message]"
        return raw

    def _room_summary_locked(self, rid: str, self_key: str) -> tuple[dict[str, Any] | None, int]:
        hist = self.room_history.get(rid)
        if not hist:
            return None, 0
        last_read = int(self.read_receipts.get(self_key, {}).get(rid, 0))
        unread = 0
        for m in hist:
            if m.get("type") == "chat":
                mid = int(m.get("id", 0) or 0)
                sender = str(m.get("sender", "")).lower()
                if mid > last_read and sender != self_key:
                    unread += 1
        last_ev = hist[-1]
        is_chat = last_ev.get("type") == "chat"
        last_msg = {
            "id": int(last_ev.get("id", 0) or 0),
            "sender": str(last_ev.get("sender", "")) if is_chat else "",
            "text": self._readable_preview_text(last_ev),
            "at": float(last_ev.get("at", 0.0) or 0.0),
            "is_system": not is_chat,
        }
        return last_msg, unread

    def _room_read_map_locked(
        self,
        rid: str,
        display_map: dict[str, str],
        acct_map: dict[str, dict[str, Any]],
    ) -> dict[str, int]:
        out: dict[str, int] = {}
        for ukey, rmap in self.read_receipts.items():
            acct = acct_map.get(ukey)
            if acct is not None and acct.get("banned"):
                continue
            val = int(rmap.get(rid, 0) or 0)
            if val > 0:
                out[display_map.get(ukey, ukey)] = val
        return out

    def _account_display_map(self) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
        accounts = self.auth.list_accounts()
        with self.lock:
            online_names = {info["user"].lower() for info in self.clients.values()}
        with self.web_lock:
            for sess in self.web_sessions.values():
                if not sess.get("kicked"):
                    online_names.add(sess["user"].lower())
        display_map: dict[str, str] = {}
        acct_map: dict[str, dict[str, Any]] = {}
        for a in accounts:
            k = a["username"].lower()
            a["online"] = k in online_names
            display_map[k] = a["username"]
            acct_map[k] = a
        return display_map, acct_map

    def handle_web_rooms(self, sid: str, on_admin_listener: bool = False) -> tuple[int, dict[str, Any]]:
        code, snap, err = self._require_web_session(sid, admin_only=False, on_admin_listener=on_admin_listener)
        if code != 200 or snap is None:
            return code, {"ok": False, "message": err}
        self_key = snap["user"].lower()
        display_map, acct_map = self._account_display_map()

        users = [
            {"username": a["username"], "role": a["role"], "online": a["online"]}
            for k, a in acct_map.items()
            if k != self_key and not a.get("banned")
        ]
        users.sort(key=lambda u: (not u["online"], u["username"].lower()))

        dms: list[dict[str, Any]] = []
        groups: list[dict[str, Any]] = []
        rooms: list[dict[str, Any]] = []
        with self.rooms_lock:
            lab_last, lab_unread = self._room_summary_locked("lab", self_key)
            rooms.append(
                {
                    "id": "lab",
                    "kind": "lab",
                    "name": "General",
                    "online": True,
                    "last_message": lab_last,
                    "unread": lab_unread,
                    "sort_at": float(lab_last["at"]) if lab_last else 0.0,
                }
            )
            for rid, (ka, kb) in self.dm_pairs.items():
                if self_key in (ka, kb):
                    peer_key = kb if self_key == ka else ka
                    peer_acct = acct_map.get(peer_key, {})
                    if peer_acct.get("banned"):
                        continue
                    peer_name = display_map.get(peer_key, peer_key)
                    peer_online = bool(peer_acct.get("online", False))
                    last_msg, unread = self._room_summary_locked(rid, self_key)
                    dm_obj = {
                        "id": rid,
                        "peer": peer_name,
                        "online": peer_online,
                        "last_message": last_msg,
                        "unread": unread,
                    }
                    dms.append(dm_obj)
                    rooms.append(
                        {
                            "id": rid,
                            "kind": "dm",
                            "name": peer_name,
                            "peer": peer_name,
                            "online": peer_online,
                            "last_message": last_msg,
                            "unread": unread,
                            "sort_at": float(last_msg["at"]) if last_msg else 0.0,
                        }
                    )
            for grp in self.groups.values():
                if self_key in grp["members"]:
                    active_members = [
                        m for m in grp["members"]
                        if not acct_map.get(m, {}).get("banned")
                    ]
                    member_names = sorted(
                        [display_map.get(m, m) for m in active_members],
                        key=str.lower,
                    )
                    last_msg, unread = self._room_summary_locked(grp["id"], self_key)
                    sort_at = float(last_msg["at"]) if last_msg else float(grp.get("created_at", 0.0))
                    grp_obj = {
                        "id": grp["id"],
                        "name": grp["name"],
                        "creator": grp["creator"],
                        "members": member_names,
                        "member_count": len(member_names),
                        "last_message": last_msg,
                        "unread": unread,
                    }
                    groups.append(grp_obj)
                    rooms.append(
                        {
                            "id": grp["id"],
                            "kind": "group",
                            "name": grp["name"],
                            "creator": grp["creator"],
                            "members": member_names,
                            "member_count": len(member_names),
                            "last_message": last_msg,
                            "unread": unread,
                            "sort_at": sort_at,
                        }
                    )

        dms.sort(key=lambda d: d["peer"].lower())
        groups.sort(key=lambda g: g["name"].lower())
        rooms.sort(key=lambda r: (-(r["sort_at"]), 0 if r["id"] == "lab" else 1, r["name"].lower()))
        return 200, {"ok": True, "users": users, "dms": dms, "groups": groups, "rooms": rooms}

    def handle_web_create_group(self, sid: str, name: str, members: list[str], on_admin_listener: bool = False) -> tuple[int, dict[str, Any]]:
        code, snap, err = self._require_web_session(sid, admin_only=False, on_admin_listener=on_admin_listener)
        if code != 200 or snap is None:
            return code, {"ok": False, "message": err}
        gname = (name or "").strip()
        if len(gname) < 2 or len(gname) > 32:
            return 400, {"ok": False, "message": "Group name must be 2-32 characters."}

        display_map, acct_map = self._account_display_map()
        member_keys: set[str] = {snap["user"].lower()}
        for m in members or []:
            mk = str(m).strip().lower()
            if mk and mk in display_map and not acct_map.get(mk, {}).get("banned"):
                member_keys.add(mk)

        gid = f"grp:{secrets.token_hex(4)}"
        now = time.time()
        with self.rooms_lock:
            self.groups[gid] = {
                "id": gid,
                "name": gname,
                "creator": snap["user"],
                "members": member_keys,
                "created_at": now,
            }
            self.room_history[gid] = deque(maxlen=120)

        sys_ev = {
            "type": "system",
            "room": gid,
            "event": "group",
            "text": f"{snap['user']} created group '{gname}'",
            "ts": time.strftime("%H:%M:%S"),
        }
        self._send_room_event(gid, sys_ev, member_keys)
        self._push_rooms_to_users(member_keys)
        self._log(f"[GROUP] {snap['user']} created '{gname}' ({gid}) with {len(member_keys)} member(s)")
        return 200, {
            "ok": True,
            "message": f"Group '{gname}' created.",
            "group": {
                "id": gid,
                "name": gname,
                "creator": snap["user"],
                "members": sorted([display_map.get(m, m) for m in member_keys], key=str.lower),
                "member_count": len(member_keys),
            },
        }

    def handle_web_group_add(self, sid: str, room_id: str, target_user: str, on_admin_listener: bool = False) -> tuple[int, dict[str, Any]]:
        code, snap, err = self._require_web_session(sid, admin_only=False, on_admin_listener=on_admin_listener)
        if code != 200 or snap is None:
            return code, {"ok": False, "message": err}
        rid = (room_id or "").strip()
        target_key = (target_user or "").strip().lower()
        display_map, acct_map = self._account_display_map()
        if target_key not in display_map:
            return 404, {"ok": False, "message": "User not found."}
        if acct_map.get(target_key, {}).get("banned"):
            return 400, {"ok": False, "message": "Cannot add a banned user."}

        caller_key = snap["user"].lower()
        with self.rooms_lock:
            grp = self.groups.get(rid)
            if grp is None:
                return 404, {"ok": False, "message": "Group not found."}
            if caller_key not in grp["members"]:
                return 403, {"ok": False, "message": "You are not a member of this group."}
            if target_key in grp["members"]:
                return 400, {"ok": False, "message": f"{display_map[target_key]} is already in this group."}
            grp["members"].add(target_key)
            notify_keys = set(grp["members"])
            gname = grp["name"]

        target_display = display_map[target_key]
        sys_ev = {
            "type": "system",
            "room": rid,
            "event": "group",
            "text": f"{snap['user']} added {target_display} to the group",
            "ts": time.strftime("%H:%M:%S"),
        }
        self._send_room_event(rid, sys_ev, notify_keys)
        self._push_rooms_to_users(notify_keys)
        self._log(f"[GROUP] {snap['user']} added {target_display} to '{gname}'")
        return 200, {"ok": True, "message": f"Added {target_display} to {gname}."}

    def handle_web_group_leave(self, sid: str, room_id: str, on_admin_listener: bool = False) -> tuple[int, dict[str, Any]]:
        code, snap, err = self._require_web_session(sid, admin_only=False, on_admin_listener=on_admin_listener)
        if code != 200 or snap is None:
            return code, {"ok": False, "message": err}
        rid = (room_id or "").strip()
        caller_key = snap["user"].lower()
        remaining_keys: set[str] = set()
        gname = ""
        with self.rooms_lock:
            grp = self.groups.get(rid)
            if grp is None:
                return 404, {"ok": False, "message": "Group not found."}
            if caller_key not in grp["members"]:
                return 403, {"ok": False, "message": "You are not a member of this group."}
            gname = grp["name"]
            grp["members"].discard(caller_key)
            remaining_keys = set(grp["members"])
            if not remaining_keys:
                self.groups.pop(rid, None)
                self.room_history.pop(rid, None)

        if remaining_keys:
            sys_ev = {
                "type": "system",
                "room": rid,
                "event": "group",
                "text": f"{snap['user']} left the group",
                "ts": time.strftime("%H:%M:%S"),
            }
            self._send_room_event(rid, sys_ev, remaining_keys)
        else:
            self._save_chat_db()
        self._push_rooms_to_users(remaining_keys | {caller_key})
        self._log(f"[GROUP] {snap['user']} left '{gname}'")
        return 200, {"ok": True, "message": f"Left {gname}."}

    def handle_web_room_read(
        self,
        sid: str,
        room_id: str,
        last_id: Any = None,
        on_admin_listener: bool = False,
    ) -> tuple[int, dict[str, Any]]:
        code, snap, err = self._require_web_session(sid, admin_only=False, on_admin_listener=on_admin_listener)
        if code != 200 or snap is None:
            return code, {"ok": False, "message": err}
        rid = (room_id or "lab").strip()
        caller_key = snap["user"].lower()
        canon_rid = rid

        target_keys: set[str] | None = None
        if rid == "lab":
            canon_rid = "lab"
        elif rid.startswith("dm:"):
            parts = rid.split(":")
            if len(parts) != 3 or not parts[1] or not parts[2] or parts[1] == parts[2]:
                return 400, {"ok": False, "message": "Invalid DM room."}
            if caller_key not in (parts[1], parts[2]):
                return 403, {"ok": False, "message": "Access denied to private messages."}
            display_map, _ = self._account_display_map()
            if parts[1] not in display_map or parts[2] not in display_map:
                return 404, {"ok": False, "message": "DM recipient not found."}
            canon_rid = dm_room_id(parts[1], parts[2])
            target_keys = {parts[1], parts[2]}
        elif rid.startswith("grp:"):
            with self.rooms_lock:
                grp = self.groups.get(rid)
                if grp is None:
                    return 404, {"ok": False, "message": "Group not found."}
                if caller_key not in grp["members"]:
                    return 403, {"ok": False, "message": "You are not a member of this group."}
                target_keys = set(grp["members"])
        else:
            return 400, {"ok": False, "message": "Unknown room."}

        with self.rooms_lock:
            hist = self.room_history.get(canon_rid)
            latest_id = int(hist[-1].get("id", 0) or 0) if hist else 0
            target_id = latest_id
            if last_id is not None:
                try:
                    req_id = int(last_id)
                    if 0 <= req_id < latest_id:
                        target_id = req_id
                except (TypeError, ValueError):
                    pass
            ureads = self.read_receipts.setdefault(caller_key, {})
            prev_val = int(ureads.get(canon_rid, 0))
            new_val = max(prev_val, target_id)
            ureads[canon_rid] = new_val
        if new_val > prev_val:
            self._save_chat_db()
            receipt_ev = {
                "type": "read_receipt",
                "room": canon_rid,
                "user": snap["user"],
                "last_read_id": new_val,
            }
            with self.web_lock:
                for sess in self.web_sessions.values():
                    if not sess.get("kicked"):
                        if target_keys is None or sess["user"].lower() in target_keys:
                            sess["events"].append(dict(receipt_ev))
        return 200, {"ok": True, "room": canon_rid, "last_read_id": new_val}

    def handle_web_room_messages(self, sid: str, room_id: str, on_admin_listener: bool = False) -> tuple[int, dict[str, Any]]:
        code, snap, err = self._require_web_session(sid, admin_only=False, on_admin_listener=on_admin_listener)
        if code != 200 or snap is None:
            return code, {"ok": False, "message": err}
        rid = (room_id or "lab").strip()
        caller_key = snap["user"].lower()
        display_map, acct_map = self._account_display_map()

        if rid == "lab":
            with self.rooms_lock:
                msgs = list(self.room_history.get("lab", []))
                read_by = self._room_read_map_locked("lab", display_map, acct_map)
            return 200, {"ok": True, "room": "lab", "messages": msgs, "read_by": read_by}

        if rid.startswith("dm:"):
            parts = rid.split(":")
            if len(parts) != 3 or not parts[1] or not parts[2] or parts[1] == parts[2]:
                return 400, {"ok": False, "message": "Invalid DM room."}
            if caller_key not in (parts[1], parts[2]):
                return 403, {"ok": False, "message": "Access denied to private messages."}
            if parts[1] not in display_map or parts[2] not in display_map:
                return 404, {"ok": False, "message": "DM recipient not found."}
            peer_key = parts[2] if caller_key == parts[1] else parts[1]
            if acct_map.get(peer_key, {}).get("banned"):
                return 403, {"ok": False, "message": "This user is unavailable."}
            canon_rid = dm_room_id(parts[1], parts[2])
            a_key, b_key = sorted([parts[1], parts[2]])
            with self.rooms_lock:
                is_new_dm = canon_rid not in self.dm_pairs
                if is_new_dm:
                    self.dm_pairs[canon_rid] = (a_key, b_key)
                msgs = list(self.room_history.get(canon_rid, []))
                read_by = self._room_read_map_locked(canon_rid, display_map, acct_map)
            if is_new_dm:
                self._save_chat_db()
                self._push_rooms_to_users({a_key, b_key})
            return 200, {"ok": True, "room": canon_rid, "messages": msgs, "read_by": read_by}

        if rid.startswith("grp:"):
            with self.rooms_lock:
                grp = self.groups.get(rid)
                if grp is None:
                    return 404, {"ok": False, "message": "Group not found."}
                if caller_key not in grp["members"]:
                    return 403, {"ok": False, "message": "You are not a member of this group."}
                msgs = list(self.room_history.get(rid, []))
                read_by = self._room_read_map_locked(rid, display_map, acct_map)
            return 200, {"ok": True, "room": rid, "messages": msgs, "read_by": read_by}

        return 400, {"ok": False, "message": "Unknown room."}

    def handle_web_chat(
        self,
        sid: str,
        text: str,
        room: str = "lab",
        on_admin_listener: bool = False,
    ) -> tuple[int, dict[str, Any]]:
        msg_text = (text or "").strip()
        if not msg_text:
            return 400, {"ok": False, "message": "Empty message."}
        code, snap, err = self._require_web_session(sid, admin_only=False, on_admin_listener=on_admin_listener)
        if code != 200 or snap is None:
            return code, {"ok": False, "message": err}
        sender = snap["user"]
        role = snap["role"]

        is_muted, rem = self.auth.check_muted(sender)
        if is_muted:
            self._log(f"[WEB BLOCKED] Muted user {sender} attempted to send chat")
            return 403, {
                "ok": False,
                "message": f"You are muted ({format_remaining(rem)} remaining) and cannot send messages.",
            }

        rid = (room or "lab").strip()
        caller_key = sender.lower()
        ts = time.strftime("%H:%M:%S")

        if rid == "lab":
            enc_body = encrypt_message(msg_text, _SHARED_WEB_KEY)
            payload = {
                "type": "chat",
                "room": "lab",
                "proto": "TCP",
                "sender": sender,
                "role": role,
                "enc": True,
                "body": enc_body,
                "seq": 0,
                "ts": ts,
            }
            self._broadcast_all(payload)
            self._log(f"[WEB CHAT] {sender} len={len(msg_text)}")
            return 200, {"ok": True}

        if rid.startswith("dm:"):
            parts = rid.split(":")
            if len(parts) != 3 or not parts[1] or not parts[2] or parts[1] == parts[2]:
                return 400, {"ok": False, "message": "Invalid DM room."}
            if caller_key not in (parts[1], parts[2]):
                return 403, {"ok": False, "message": "Access denied to private DM."}
            display_map, acct_map = self._account_display_map()
            if parts[1] not in display_map or parts[2] not in display_map:
                return 404, {"ok": False, "message": "Recipient account not found."}
            peer_key_chk = parts[2] if caller_key == parts[1] else parts[1]
            if acct_map.get(peer_key_chk, {}).get("banned"):
                return 403, {"ok": False, "message": "This user is unavailable."}
            canon_rid = dm_room_id(parts[1], parts[2])
            a_key, b_key = sorted([parts[1], parts[2]])
            with self.rooms_lock:
                is_new_dm = canon_rid not in self.dm_pairs
                self.dm_pairs[canon_rid] = (a_key, b_key)
            ev = {
                "type": "chat",
                "room": canon_rid,
                "proto": "DM",
                "sender": sender,
                "role": role,
                "enc": False,
                "body": msg_text,
                "ts": ts,
            }
            self._send_room_event(canon_rid, ev, {a_key, b_key})
            if is_new_dm:
                self._push_rooms_to_users({a_key, b_key})
            peer_key = b_key if caller_key == a_key else a_key
            self._log(f"[WEB DM] {sender} -> {display_map[peer_key]} len={len(msg_text)}")
            return 200, {"ok": True, "room": canon_rid}

        if rid.startswith("grp:"):
            with self.rooms_lock:
                grp = self.groups.get(rid)
                if grp is None:
                    return 404, {"ok": False, "message": "Group not found."}
                if caller_key not in grp["members"]:
                    return 403, {"ok": False, "message": "You are not a member of this group."}
                target_keys = set(grp["members"])
                gname = grp["name"]
            ev = {
                "type": "chat",
                "room": rid,
                "proto": "GROUP",
                "sender": sender,
                "role": role,
                "enc": False,
                "body": msg_text,
                "ts": ts,
            }
            self._send_room_event(rid, ev, target_keys)
            self._log(f"[WEB GROUP] {sender} -> '{gname}' len={len(msg_text)}")
            return 200, {"ok": True, "room": rid}

        return 400, {"ok": False, "message": "Unknown room."}

    def _push_web_room_notice(self, event: dict[str, Any], target_keys: set[str] | None) -> None:
        with self.web_lock:
            for sess in self.web_sessions.values():
                if not sess.get("kicked"):
                    if target_keys is None or sess["user"].lower() in target_keys:
                        sess["events"].append(dict(event))

    def handle_web_delete_message(self, sid: str, room_id: str, msg_id: Any, on_admin_listener: bool = False) -> tuple[int, dict[str, Any]]:
        code, snap, err = self._require_web_session(sid, admin_only=False, on_admin_listener=on_admin_listener)
        if code != 200 or snap is None:
            return code, {"ok": False, "message": err}
        try:
            mid = int(msg_id)
        except (TypeError, ValueError):
            mid = 0
        if mid <= 0:
            return 400, {"ok": False, "message": "Invalid message ID."}

        rid = (room_id or "lab").strip()
        caller_key = snap["user"].lower()
        caller_role = str(snap.get("role", "user")).lower()
        canon_rid = rid
        target_keys: set[str] | None = None

        if rid == "lab":
            canon_rid = "lab"
        elif rid.startswith("dm:"):
            parts = rid.split(":")
            if len(parts) != 3 or not parts[1] or not parts[2] or parts[1] == parts[2]:
                return 400, {"ok": False, "message": "Invalid DM room."}
            if caller_key not in (parts[1], parts[2]):
                return 403, {"ok": False, "message": "Access denied to private messages."}
            canon_rid = dm_room_id(parts[1], parts[2])
            target_keys = {parts[1], parts[2]}
        elif rid.startswith("grp:"):
            with self.rooms_lock:
                grp = self.groups.get(rid)
                if grp is None:
                    return 404, {"ok": False, "message": "Group not found."}
                if caller_key not in grp["members"]:
                    return 403, {"ok": False, "message": "You are not a member of this group."}
                target_keys = set(grp["members"])
        else:
            return 400, {"ok": False, "message": "Unknown room."}

        with self.rooms_lock:
            hist = self.room_history.get(canon_rid)
            if not hist:
                return 404, {"ok": False, "message": "Message not found."}
            target_item: dict[str, Any] | None = None
            for m in hist:
                if int(m.get("id", 0) or 0) == mid and m.get("type") == "chat":
                    target_item = m
                    break
            if target_item is None:
                return 404, {"ok": False, "message": "Message not found."}
            is_owner = str(target_item.get("sender", "")).lower() == caller_key
            sender_role = str(target_item.get("role", "user")).lower()
            allowed = is_owner or caller_role == "admin" or (
                caller_role == "moderator" and sender_role != "admin"
            )
            if not allowed:
                return 403, {"ok": False, "message": "You can only delete your own messages."}
            self.room_history[canon_rid] = deque(
                [m for m in hist if int(m.get("id", 0) or 0) != mid],
                maxlen=120,
            )

        self._save_chat_db()
        self._push_web_room_notice(
            {"type": "chat_deleted", "room": canon_rid, "msg_id": mid, "by": snap["user"]},
            target_keys,
        )
        self._push_rooms_to_users(target_keys)
        self._log(f"[CHAT DELETE] {snap['user']} deleted msg#{mid} in {canon_rid}")
        return 200, {"ok": True, "room": canon_rid, "msg_id": mid}

    def handle_web_delete_room(self, sid: str, room_id: str, on_admin_listener: bool = False) -> tuple[int, dict[str, Any]]:
        code, snap, err = self._require_web_session(sid, admin_only=False, on_admin_listener=on_admin_listener)
        if code != 200 or snap is None:
            return code, {"ok": False, "message": err}

        rid = (room_id or "lab").strip()
        caller_key = snap["user"].lower()
        caller_role = str(snap.get("role", "user")).lower()
        canon_rid = rid
        target_keys: set[str] | None = None
        removed = False

        if rid == "lab":
            if caller_role != "admin":
                return 403, {"ok": False, "message": "Only admins can clear General."}
            with self.rooms_lock:
                self.room_history["lab"] = deque(maxlen=120)
                for rmap in self.read_receipts.values():
                    rmap.pop("lab", None)
            canon_rid = "lab"
            self._log(f"[CHAT CLEAR] {snap['user']} cleared General")
        elif rid.startswith("dm:"):
            parts = rid.split(":")
            if len(parts) != 3 or not parts[1] or not parts[2] or parts[1] == parts[2]:
                return 400, {"ok": False, "message": "Invalid DM room."}
            if caller_key not in (parts[1], parts[2]):
                return 403, {"ok": False, "message": "Access denied to private messages."}
            canon_rid = dm_room_id(parts[1], parts[2])
            target_keys = {parts[1], parts[2]}
            with self.rooms_lock:
                self.dm_pairs.pop(canon_rid, None)
                self.room_history.pop(canon_rid, None)
                for rmap in self.read_receipts.values():
                    rmap.pop(canon_rid, None)
            removed = True
            self._log(f"[CHAT DELETE] {snap['user']} deleted DM {canon_rid}")
        elif rid.startswith("grp:"):
            gname = ""
            with self.rooms_lock:
                grp = self.groups.get(rid)
                if grp is None:
                    return 404, {"ok": False, "message": "Group not found."}
                if caller_key not in grp["members"]:
                    return 403, {"ok": False, "message": "You are not a member of this group."}
                if caller_role != "admin" and str(grp.get("creator", "")).lower() != caller_key:
                    return 403, {
                        "ok": False,
                        "message": "Only the group creator or an admin can delete this group.",
                    }
                target_keys = set(grp["members"])
                gname = grp["name"]
                self.groups.pop(rid, None)
                self.room_history.pop(rid, None)
                for rmap in self.read_receipts.values():
                    rmap.pop(rid, None)
            removed = True
            self._log(f"[GROUP DELETE] {snap['user']} deleted group '{gname}' ({rid})")
        else:
            return 400, {"ok": False, "message": "Unknown room."}

        self._save_chat_db()
        self._push_web_room_notice(
            {"type": "chat_cleared", "room": canon_rid, "removed": removed, "by": snap["user"]},
            target_keys,
        )
        self._push_rooms_to_users(target_keys)
        return 200, {
            "ok": True,
            "room": canon_rid,
            "removed": removed,
            "message": "Chat deleted." if removed else "Chat history cleared.",
        }

    def handle_web_accounts(self, sid: str, on_admin_listener: bool = False) -> dict[str, Any]:
        code, snap, err = self._require_web_session(sid, admin_only=False, on_admin_listener=on_admin_listener)
        if code != 200 or snap is None:
            return {"ok": False, "message": err}
        if snap["role"] not in ("admin", "moderator"):
            return {"ok": False, "message": "Permission denied."}
        payload = self._accounts_list_payload()
        return {"ok": True, "accounts": payload["accounts"]}

    def handle_web_mod(
        self,
        sid: str,
        action: str,
        target: str,
        duration_sec: float,
        new_role: str,
        on_admin_listener: bool = False,
    ) -> dict[str, Any]:
        code, snap, err = self._require_web_session(sid, admin_only=False, on_admin_listener=on_admin_listener)
        if code != 200 or snap is None:
            return {"ok": False, "message": err}
        actor = snap["user"]
        actor_override = "admin" if on_admin_listener and snap["role"] == "admin" else ""
        ok, msg = self._apply_moderation_and_notify(
            actor,
            target,
            action,
            duration_sec,
            new_role,
            actor_role_override=actor_override,
        )
        return {"ok": ok, "message": msg}

    def _require_web_session(
        self,
        sid: str,
        admin_only: bool = False,
        on_admin_listener: bool = False,
    ) -> tuple[int, dict[str, Any] | None, str]:
        if not on_admin_listener and admin_only:
            return 403, None, "Admin functions are only available on the local host admin panel."
        if not sid:
            return 401, None, "Authentication required."
        with self.web_lock:
            sess = self.web_sessions.get(sid)
            if sess is None or sess.get("kicked"):
                return 401, None, "Authentication required."
            is_host_admin = bool(sess.get("admin_only_listener")) or sess.get("role") == "admin"
            if on_admin_listener and not is_host_admin:
                return 403, None, "Host admin session required."
            if not on_admin_listener and is_host_admin:
                return 403, None, "Admin sessions cannot be used on the public listener."
            sess["last_seen"] = time.time()
            snap = {"user": sess["user"], "role": sess["role"]}
        if admin_only and snap["role"] != "admin":
            return 403, None, "Admin permission required."
        return 200, snap, ""

    def handle_web_urls(self, sid: str, on_admin_listener: bool = False) -> tuple[int, dict[str, Any]]:
        code, _snap, err = self._require_web_session(sid, admin_only=True, on_admin_listener=on_admin_listener)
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

    def handle_web_public_url(self, sid: str, on_admin_listener: bool = False) -> tuple[int, dict[str, Any]]:
        code, _snap, err = self._require_web_session(sid, admin_only=True, on_admin_listener=on_admin_listener)
        if code != 200:
            return code, {"ok": False, "message": err}
        if self.public_url:
            return 200, {"ok": True, "public_url": self.public_url, "message": "Public link is active."}
        ok, msg = self.start_public_tunnel()
        if not ok:
            return 400, {"ok": False, "message": msg}
        return 200, {"ok": True, "public_url": self.public_url, "message": msg}

    def handle_web_public_qr(self, sid: str, on_admin_listener: bool = False) -> tuple[int, bytes, str]:
        code, _snap, err = self._require_web_session(sid, admin_only=False, on_admin_listener=on_admin_listener)
        if code != 200:
            return code, b"", err
        pub = self.public_url
        if not pub:
            return 400, b"", "No active public link yet. Ask the admin to create a public link."
        try:
            png_bytes = make_qr_png(pub)
        except ValueError as exc:
            return 400, b"", str(exc)
        return 200, png_bytes, ""

    def handle_web_password(
        self,
        sid: str,
        current_password: str,
        new_password: str,
        on_admin_listener: bool = False,
    ) -> tuple[int, dict[str, Any]]:
        code, snap, err = self._require_web_session(sid, admin_only=False, on_admin_listener=on_admin_listener)
        if code != 200 or snap is None:
            return code, {"ok": False, "message": err}
        if snap["user"] == "Host Admin" or on_admin_listener:
            return 400, {"ok": False, "message": "Host admin has no password."}
        ok, msg = self.auth.change_password(snap["user"], current_password, new_password)
        if ok:
            self._log(f"[PASSWORD] {snap['user']} updated account password")
            return 200, {"ok": True, "message": msg}
        return 400, {"ok": False, "message": msg}

    def handle_web_burst(self, sid: str, mode: str, loss: Any, on_admin_listener: bool = False) -> tuple[int, dict[str, Any]]:
        code, _snap, err = self._require_web_session(sid, admin_only=True, on_admin_listener=on_admin_listener)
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
            removed_any = False
            with self.web_lock:
                for sid in list(self.web_sessions.keys()):
                    sess = self.web_sessions[sid]
                    if now - float(sess["last_seen"]) > 86400.0:
                        self.web_sessions.pop(sid, None)
                        removed_any = True
                        if not sess.get("kicked"):
                            expired_users.append(sess["user"])
            if removed_any:
                self._save_web_sessions()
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
                            self._push_rooms_to_users()
                        else:
                            self._log(f"[REGISTER FAILED] '{req_user}' from {addr[0]}: {text}")

                    elif mtype == "login":
                        req_user = str(msg.get("user", "")).strip()
                        ok, text, acct = self.auth.authenticate_with_limit(
                            req_user,
                            str(msg.get("password", "")),
                            addr[0],
                        )
                        if not ok or acct is None:
                            self._send_tcp(conn, {"type": "auth_error", "message": text})
                            self._log(f"[AUTH FAILED] '{req_user}' from {addr[0]}: {text}")
                            continue
                        if acct["role"] == "admin":
                            deny_msg = "Admin functions are only available on the local host admin panel."
                            self._send_tcp(conn, {"type": "auth_error", "message": deny_msg})
                            self._log(f"[AUTH FAILED] '{req_user}' from {addr[0]}: {deny_msg}")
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
                        self._send_tcp(
                            conn,
                            {"type": "mod_result", "ok": False, "message": "Admin functions are only available on the local host admin panel."},
                        )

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
    parser = argparse.ArgumentParser(description="PortTalk Dual TCP/UDP + Web Server")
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
