from __future__ import annotations

import json
import sys
import threading
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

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
    allow_reuse_address = True
    daemon_threads = True


class WebBridge:
    def __init__(self, chat_server: Any, host: str = "0.0.0.0", port: int = 8080) -> None:
        self.chat_server = chat_server
        self.host = host
        self.port = port
        self._httpd: _BridgeHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._httpd is not None:
            return
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def _is_local_host_request(self) -> bool:
                ip = self.client_address[0]
                if ip not in ("127.0.0.1", "::1"):
                    return False
                if self.headers.get("X-Forwarded-For") or self.headers.get("X-Forwarded-Host"):
                    return False
                host_hdr = (self.headers.get("Host") or "").split(":")[0].strip().lower()
                return host_hdr in ("127.0.0.1", "localhost", "::1", "")

            def _get_cookie_sid(self) -> str:
                raw_cookie = self.headers.get("Cookie", "")
                if not raw_cookie:
                    return ""
                cookie = SimpleCookie()
                try:
                    cookie.load(raw_cookie)
                except CookieError:
                    return ""
                morsel = cookie.get("netchat_sid")
                return morsel.value if morsel is not None else ""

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
                parsed = urlparse(self.path)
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

                qs = parse_qs(parsed.query)
                sid = qs.get("sid", [""])[0] or self._get_cookie_sid()

                if parsed.path == "/api/poll":
                    self._send_json(200, bridge.chat_server.handle_web_poll(sid))
                elif parsed.path == "/api/session":
                    code, payload = bridge.chat_server.handle_web_session(sid)
                    hdrs = None
                    if code == 200 and sid:
                        hdrs = {
                            "Set-Cookie": f"netchat_sid={sid}; Path=/; SameSite=Lax; Max-Age=86400"
                        }
                    self._send_json(code, payload, hdrs)
                elif parsed.path == "/api/accounts":
                    self._send_json(200, bridge.chat_server.handle_web_accounts(sid))
                elif parsed.path == "/api/urls":
                    code, payload = bridge.chat_server.handle_web_urls(sid)
                    self._send_json(code, payload)
                elif parsed.path == "/api/public-qr":
                    code, png_bytes, err = bridge.chat_server.handle_web_public_qr(sid)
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
                    code, payload = bridge.chat_server.handle_web_rooms(sid)
                    self._send_json(code, payload)
                elif parsed.path == "/api/room/messages":
                    room_id = qs.get("room", ["lab"])[0]
                    code, payload = bridge.chat_server.handle_web_room_messages(sid, room_id)
                    self._send_json(code, payload)
                else:
                    self._send_json(404, {"ok": False, "message": "Not found."})

            def do_POST(self) -> None:
                parsed = urlparse(self.path)
                data = self._read_json()
                ip = self.client_address[0]
                req_sid = str(data.get("sid", "")) or self._get_cookie_sid()

                if parsed.path == "/api/register":
                    res = bridge.chat_server.handle_web_register(
                        str(data.get("user", "")),
                        str(data.get("password", "")),
                        ip,
                    )
                    self._send_json(200, res)
                elif parsed.path == "/api/login":
                    res = bridge.chat_server.handle_web_login(
                        str(data.get("user", "")),
                        str(data.get("password", "")),
                        ip,
                        self._is_local_host_request(),
                    )
                    hdrs = None
                    if res.get("ok") and res.get("sid"):
                        hdrs = {
                            "Set-Cookie": f"netchat_sid={res['sid']}; Path=/; SameSite=Lax; Max-Age=86400"
                        }
                    self._send_json(200, res, hdrs)
                elif parsed.path == "/api/host-login":
                    code, res = bridge.chat_server.handle_web_host_login(
                        ip,
                        self._is_local_host_request(),
                    )
                    hdrs = None
                    if code == 200 and res.get("ok") and res.get("sid"):
                        hdrs = {
                            "Set-Cookie": f"netchat_sid={res['sid']}; Path=/; SameSite=Lax; Max-Age=86400"
                        }
                    self._send_json(code, res, hdrs)
                elif parsed.path == "/api/logout":
                    res = bridge.chat_server.handle_web_logout(req_sid)
                    self._send_json(
                        200,
                        res,
                        {"Set-Cookie": "netchat_sid=; Path=/; SameSite=Lax; Max-Age=0"},
                    )
                elif parsed.path == "/api/room/read":
                    code, res = bridge.chat_server.handle_web_room_read(
                        req_sid,
                        str(data.get("room", "lab") or "lab"),
                        data.get("last_id"),
                    )
                    self._send_json(code, res)
                elif parsed.path == "/api/chat":
                    code, res = bridge.chat_server.handle_web_chat(
                        req_sid,
                        str(data.get("text", "")),
                        str(data.get("room", "lab") or "lab"),
                    )
                    self._send_json(code, res)
                elif parsed.path == "/api/chat/delete":
                    code, res = bridge.chat_server.handle_web_delete_message(
                        req_sid,
                        str(data.get("room", "lab") or "lab"),
                        data.get("msg_id"),
                    )
                    self._send_json(code, res)
                elif parsed.path == "/api/room/delete":
                    code, res = bridge.chat_server.handle_web_delete_room(
                        req_sid,
                        str(data.get("room", "lab") or "lab"),
                    )
                    self._send_json(code, res)
                elif parsed.path == "/api/groups":
                    raw_members = data.get("members", [])
                    members = [str(m) for m in raw_members] if isinstance(raw_members, list) else []
                    code, res = bridge.chat_server.handle_web_create_group(
                        req_sid,
                        str(data.get("name", "")),
                        members,
                    )
                    self._send_json(code, res)
                elif parsed.path == "/api/groups/add":
                    code, res = bridge.chat_server.handle_web_group_add(
                        req_sid,
                        str(data.get("room", "")),
                        str(data.get("user", "")),
                    )
                    self._send_json(code, res)
                elif parsed.path == "/api/groups/leave":
                    code, res = bridge.chat_server.handle_web_group_leave(
                        req_sid,
                        str(data.get("room", "")),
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
                    )
                    self._send_json(200, res)
                elif parsed.path == "/api/public-url":
                    code, payload = bridge.chat_server.handle_web_public_url(req_sid)
                    self._send_json(code, payload)
                elif parsed.path == "/api/password":
                    code, payload = bridge.chat_server.handle_web_password(
                        req_sid,
                        str(data.get("current_password", "")),
                        str(data.get("new_password", "")),
                    )
                    self._send_json(code, payload)
                elif parsed.path == "/api/burst":
                    code, payload = bridge.chat_server.handle_web_burst(
                        req_sid,
                        str(data.get("mode", "")),
                        data.get("loss", 0),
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
