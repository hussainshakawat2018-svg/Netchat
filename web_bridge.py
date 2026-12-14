from __future__ import annotations

import json
import socket
import socketserver
import sys
import threading
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

SERVER_APP_NAME = "PortTalk"
SERVER_VERSION = "2.0-host-admin"
_BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
_WEB_DIR = _BASE_DIR / "web"
_STATIC_ALLOWLIST = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/logo.png": ("logo.png", "image/png"),
}


class _BridgeHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")
    daemon_threads = True

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = int(port)


class WebBridge:
    def __init__(
        self,
        chat_server: Any,
        host: str = "0.0.0.0",
        port: int = 8080,
        is_admin_listener: bool = False,
    ) -> None:
        self.chat_server = chat_server
        self.host = host
        self.port = port
        self.is_admin_listener = is_admin_listener
        self._httpd: _BridgeHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._httpd is not None:
            return
        bridge = self
        cookie_name = "porttalk_admin_sid" if self.is_admin_listener else "netchat_sid"

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def address_string(self) -> str:
                return str(self.client_address[0])

            def _get_cookie_sid(self) -> str:
                raw_cookie = self.headers.get("Cookie", "")
                if not raw_cookie:
                    return ""
                cookie = SimpleCookie()
                try:
                    cookie.load(raw_cookie)
                except CookieError:
                    return ""
                morsel = cookie.get(cookie_name)
                return morsel.value if morsel is not None else ""

            def _check_admin_headers(self, is_post: bool) -> bool:
                if not bridge.is_admin_listener:
                    return True
                if self.client_address[0] not in ("127.0.0.1", "::1"):
                    return False
                for h in ("X-Forwarded-For", "X-Forwarded-Host", "CF-Connecting-IP", "Forwarded"):
                    if self.headers.get(h):
                        return False
                allowed_hosts = {f"127.0.0.1:{bridge.port}", f"localhost:{bridge.port}"}
                host_val = (self.headers.get("Host") or "").strip().lower()
                if host_val not in allowed_hosts:
                    return False
                allowed_origins = {f"http://127.0.0.1:{bridge.port}", f"http://localhost:{bridge.port}"}
                origin = (self.headers.get("Origin") or "").strip().lower()
                if origin:
                    return origin in allowed_origins
                if is_post:
                    referer = (self.headers.get("Referer") or "").strip().lower()
                    if referer and not (
                        referer.startswith(f"http://127.0.0.1:{bridge.port}/")
                        or referer.startswith(f"http://localhost:{bridge.port}/")
                    ):
                        return False
                return True

            def _send_json(
                self,
                code: int,
                payload: dict[str, Any],
                extra_headers: dict[str, str] | None = None,
            ) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.send_header("Cache-Control", "no-store")
                    if extra_headers:
                        for hk, hv in extra_headers.items():
                            self.send_header(hk, hv)
                    self.end_headers()
                    self.wfile.write(raw)
                except OSError:
                    pass

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length <= 0 or length > 65536:
                    return {}
                raw = self.rfile.read(length).decode("utf-8", errors="replace")
                try:
                    data = json.loads(raw)
                    return data if isinstance(data, dict) else {}
                except json.JSONDecodeError:
                    return {}

            def do_GET(self) -> None:
                if not self._check_admin_headers(False):
                    self._send_json(403, {"ok": False, "message": "Forbidden host or origin."})
                    return
                parsed = urlparse(self.path)
                qs = parse_qs(parsed.query)

                if parsed.path == "/host-auth":
                    if not bridge.is_admin_listener:
                        self._send_json(404, {"ok": False, "message": "Not found."})
                        return
                    token = qs.get("token", [""])[0]
                    code, admin_sid, err = bridge.chat_server.exchange_host_token(token)
                    if code != 200 or not admin_sid:
                        self._send_json(403, {"ok": False, "message": err or "Forbidden."})
                        return
                    try:
                        self.send_response(302)
                        self.send_header("Location", "/")
                        self.send_header(
                            "Set-Cookie",
                            f"{cookie_name}={admin_sid}; Path=/; HttpOnly; SameSite=Strict; Max-Age=86400",
                        )
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                    except OSError:
                        pass
                    return

                static_spec = _STATIC_ALLOWLIST.get(parsed.path)
                if static_spec is not None:
                    filename, ctype = static_spec
                    target = _WEB_DIR / filename
                    if not target.is_file():
                        self._send_json(404, {"ok": False, "message": "Static asset missing."})
                        return
                    body = target.read_bytes()
                    try:
                        self.send_response(200)
                        self.send_header("Content-Type", ctype)
                        self.send_header("Content-Length", str(len(body)))
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        self.wfile.write(body)
                    except OSError:
                        pass
                    return

                if parsed.path == "/api/health":
                    self._send_json(
                        200,
                        {"ok": True, "app": SERVER_APP_NAME, "version": SERVER_VERSION},
                    )
                    return

                on_admin = bridge.is_admin_listener
                sid = self._get_cookie_sid() if on_admin else (qs.get("sid", [""])[0] or self._get_cookie_sid())

                if parsed.path == "/api/poll":
                    self._send_json(200, bridge.chat_server.handle_web_poll(sid, on_admin_listener=on_admin))
                elif parsed.path == "/api/session":
                    code, payload = bridge.chat_server.handle_web_session(sid, on_admin_listener=on_admin)
                    hdrs = None
                    if code == 200 and sid and not on_admin:
                        hdrs = {
                            "Set-Cookie": f"{cookie_name}={sid}; Path=/; HttpOnly; SameSite=Lax; Max-Age=86400"
                        }
                    self._send_json(code, payload, hdrs)
                elif parsed.path == "/api/accounts":
                    self._send_json(200, bridge.chat_server.handle_web_accounts(sid, on_admin_listener=on_admin))
                elif parsed.path == "/api/urls":
                    if not on_admin:
                        self._send_json(403, {"ok": False, "message": "Admin functions are only available on the local host admin panel."})
                        return
                    code, payload = bridge.chat_server.handle_web_urls(sid, on_admin_listener=True)
                    self._send_json(code, payload)
                elif parsed.path == "/api/public-qr":
                    code, png_bytes, err = bridge.chat_server.handle_web_public_qr(sid, on_admin_listener=on_admin)
                    if code != 200:
                        self._send_json(code, {"ok": False, "message": err})
                    else:
                        try:
                            self.send_response(200)
                            self.send_header("Content-Type", "image/png")
                            self.send_header("Content-Length", str(len(png_bytes)))
                            self.send_header("Cache-Control", "no-store")
                            self.end_headers()
                            self.wfile.write(png_bytes)
                        except OSError:
                            pass
                elif parsed.path == "/api/rooms":
                    code, payload = bridge.chat_server.handle_web_rooms(sid, on_admin_listener=on_admin)
                    self._send_json(code, payload)
                elif parsed.path == "/api/room/messages":
                    room_id = qs.get("room", ["lab"])[0]
                    code, payload = bridge.chat_server.handle_web_room_messages(sid, room_id, on_admin_listener=on_admin)
                    self._send_json(code, payload)
                else:
                    self._send_json(404, {"ok": False, "message": "Not found."})

            def do_POST(self) -> None:
                if not self._check_admin_headers(True):
                    self._send_json(403, {"ok": False, "message": "Forbidden host or origin."})
                    return
                parsed = urlparse(self.path)
                data = self._read_json()
                ip = self.client_address[0]
                on_admin = bridge.is_admin_listener
                req_sid = self._get_cookie_sid() if on_admin else (str(data.get("sid", "")) or self._get_cookie_sid())

                if parsed.path == "/api/register":
                    if on_admin:
                        self._send_json(403, {"ok": False, "message": "Registration is disabled on admin panel."})
                        return
                    res = bridge.chat_server.handle_web_register(
                        str(data.get("user", "")),
                        str(data.get("password", "")),
                        ip,
                    )
                    self._send_json(200, res)
                elif parsed.path == "/api/login":
                    if on_admin:
                        self._send_json(403, {"ok": False, "message": "Use host token to sign in to admin panel."})
                        return
                    res = bridge.chat_server.handle_web_login(
                        str(data.get("user", "")),
                        str(data.get("password", "")),
                        ip,
                    )
                    hdrs = None
                    if res.get("ok") and res.get("sid"):
                        hdrs = {
                            "Set-Cookie": f"{cookie_name}={res['sid']}; Path=/; HttpOnly; SameSite=Lax; Max-Age=86400"
                        }
                    self._send_json(200, res, hdrs)
                elif parsed.path == "/api/logout":
                    res = bridge.chat_server.handle_web_logout(req_sid, on_admin_listener=on_admin)
                    self._send_json(
                        200,
                        res,
                        {"Set-Cookie": f"{cookie_name}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"},
                    )
                elif parsed.path == "/api/room/read":
                    code, res = bridge.chat_server.handle_web_room_read(
                        req_sid,
                        str(data.get("room", "lab") or "lab"),
                        data.get("last_id"),
                        on_admin_listener=on_admin,
                    )
                    self._send_json(code, res)
                elif parsed.path == "/api/chat":
                    code, res = bridge.chat_server.handle_web_chat(
                        req_sid,
                        str(data.get("text", "")),
                        str(data.get("room", "lab") or "lab"),
                        on_admin_listener=on_admin,
                    )
                    self._send_json(code, res)
                elif parsed.path == "/api/chat/delete":
                    code, res = bridge.chat_server.handle_web_delete_message(
                        req_sid,
                        str(data.get("room", "lab") or "lab"),
                        data.get("msg_id"),
                        on_admin_listener=on_admin,
                    )
                    self._send_json(code, res)
                elif parsed.path == "/api/room/delete":
                    code, res = bridge.chat_server.handle_web_delete_room(
                        req_sid,
                        str(data.get("room", "lab") or "lab"),
                        on_admin_listener=on_admin,
                    )
                    self._send_json(code, res)
                elif parsed.path == "/api/groups":
                    raw_members = data.get("members", [])
                    members = [str(m) for m in raw_members] if isinstance(raw_members, list) else []
                    code, res = bridge.chat_server.handle_web_create_group(
                        req_sid,
                        str(data.get("name", "")),
                        members,
                        on_admin_listener=on_admin,
                    )
                    self._send_json(code, res)
                elif parsed.path == "/api/groups/add":
                    code, res = bridge.chat_server.handle_web_group_add(
                        req_sid,
                        str(data.get("room", "")),
                        str(data.get("user", "")),
                        on_admin_listener=on_admin,
                    )
                    self._send_json(code, res)
                elif parsed.path == "/api/groups/leave":
                    code, res = bridge.chat_server.handle_web_group_leave(
                        req_sid,
                        str(data.get("room", "")),
                        on_admin_listener=on_admin,
                    )
                    self._send_json(code, res)
                elif parsed.path == "/api/mod":
                    try:
                        dur_val = float(data.get("duration", 300.0) or 300.0)
                    except (TypeError, ValueError):
                        dur_val = 300.0
                    res = bridge.chat_server.handle_web_mod(
                        req_sid,
                        str(data.get("action", "")),
                        str(data.get("target", "")),
                        dur_val,
                        str(data.get("new_role", "user")),
                        on_admin_listener=on_admin,
                    )
                    self._send_json(200, res)
                elif parsed.path == "/api/public-url":
                    if not on_admin:
                        self._send_json(403, {"ok": False, "message": "Admin functions are only available on the local host admin panel."})
                        return
                    code, payload = bridge.chat_server.handle_web_public_url(req_sid, on_admin_listener=True)
                    self._send_json(code, payload)
                elif parsed.path == "/api/password":
                    code, payload = bridge.chat_server.handle_web_password(
                        req_sid,
                        str(data.get("current_password", "")),
                        str(data.get("new_password", "")),
                        on_admin_listener=on_admin,
                    )
                    self._send_json(code, payload)
                elif parsed.path == "/api/burst":
                    if not on_admin:
                        self._send_json(403, {"ok": False, "message": "Admin functions are only available on the local host admin panel."})
                        return
                    code, payload = bridge.chat_server.handle_web_burst(
                        req_sid,
                        str(data.get("mode", "")),
                        data.get("loss", 0),
                        on_admin_listener=True,
                    )
                    self._send_json(code, payload)
                else:
                    self._send_json(404, {"ok": False, "message": "Not found."})

        self._httpd = _BridgeHTTPServer((self.host, self.port), Handler)
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except OSError:
                pass
            self._httpd = None
