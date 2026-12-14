from __future__ import annotations

import json
import random
import re
import socket
import struct
import tempfile
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

import qr_utils
from auth_store import AuthStore
from crypto_utils import decrypt_message, encrypt_message
from qr_utils import make_qr_png
from server import ChatServer, _migrate_legacy_data, extract_public_url


class DummyClient:
    def __init__(self, host: str, tcp_port: int, udp_port: int) -> None:
        self.host = host
        self.tcp_port = tcp_port
        self.udp_port = udp_port
        self.tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp.settimeout(3.0)
        self.tcp.connect((host, tcp_port))
        self.tcp_buf = b""

        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind(("127.0.0.1", 0))
        self.udp.settimeout(1.0)
        self.user = ""
        self.role = "user"
        self.udp_token = ""

    def send_tcp(self, obj: dict) -> None:
        self.tcp.sendall((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))

    def send_udp(self, obj: dict) -> None:
        self.udp.sendto(json.dumps(obj, ensure_ascii=False).encode("utf-8"), (self.host, self.udp_port))

    def recv_tcp_until(self, predicate, timeout: float = 3.0) -> list[dict]:
        collected: list[dict] = []
        deadline = time.time() + timeout
        while time.time() < deadline:
            remaining = max(0.05, deadline - time.time())
            self.tcp.settimeout(remaining)
            try:
                chunk = self.tcp.recv(4096)
            except (socket.timeout, ConnectionResetError, OSError):
                break
            if not chunk:
                break
            self.tcp_buf += chunk
            while b"\n" in self.tcp_buf:
                line, self.tcp_buf = self.tcp_buf.split(b"\n", 1)
                line = line.strip()
                if not line:
                    continue
                msg = json.loads(line.decode("utf-8"))
                collected.append(msg)
                if predicate(collected, msg):
                    return collected
        return collected

    def drain_tcp(self, wait_time: float = 0.25) -> list[dict]:
        return self.recv_tcp_until(lambda _a, _m: False, timeout=wait_time)

    def drain_udp(self, wait_time: float = 0.4) -> list[dict]:
        items: list[dict] = []
        deadline = time.time() + wait_time
        while time.time() < deadline:
            self.udp.settimeout(max(0.05, deadline - time.time()))
            try:
                data, _ = self.udp.recvfrom(65535)
                items.append(json.loads(data.decode("utf-8")))
            except socket.timeout:
                break
        return items

    def register(self, username: str, password: str) -> dict:
        self.send_tcp({"type": "register", "user": username, "password": password})
        msgs = self.recv_tcp_until(lambda _a, m: m.get("type") == "register_result")
        return [m for m in msgs if m.get("type") == "register_result"][-1]

    def login(self, username: str, password: str) -> dict:
        self.send_tcp({"type": "login", "user": username, "password": password})
        msgs = self.recv_tcp_until(lambda _a, m: m.get("type") in ("welcome", "auth_error"))
        res = [m for m in msgs if m.get("type") in ("welcome", "auth_error")][-1]
        if res.get("type") == "welcome":
            self.user = res["user"]
            self.role = res["role"]
            self.udp_token = res["udp_token"]
            self.send_udp({"type": "udp_hello", "user": self.user, "token": self.udp_token})
            self.drain_udp(0.25)
        return res

    def close(self) -> None:
        for s in (self.tcp, self.udp):
            try:
                s.close()
            except OSError:
                pass


def test_crypto() -> None:
    secret = "netlab2026"
    sample = "Confidential Network Lab Message! Hello TCP/UDP #123"

    c1 = encrypt_message(sample, secret)
    c2 = encrypt_message(sample, secret)

    assert c1.startswith("ENC$")
    assert sample not in c1 and "Hello" not in c1
    assert c1 != c2

    ok1, dec1 = decrypt_message(c1, secret)
    ok2, dec2 = decrypt_message(c2, secret)
    assert ok1 and dec1 == sample
    assert ok2 and dec2 == sample

    bad_ok, bad_msg = decrypt_message(c1, "wrong_key")
    assert not bad_ok and "Decryption Failed" in bad_msg

    plain_ok, plain_val = decrypt_message("plain hello", secret)
    assert plain_ok and plain_val == "plain hello"
    print("[PASS] 1. crypto_utils: roundtrip, random nonce, and wrong-key HMAC rejection")


def test_auth_moderation_and_protocols() -> None:
    random.seed(42)
    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = Path(tmpdir) / "users_db.json"
        srv = ChatServer(host="127.0.0.1", tcp_port=0, udp_port=0, http_port=0, db_path=db_file)
        srv.start()

        admin_url = f"http://127.0.0.1:{srv.admin_port}"

        class _NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None

        no_redir_opener = urllib.request.build_opener(_NoRedirect())

        def admin_raw(path: str, payload: dict | None = None, headers: dict[str, str] | None = None, use_cookie: str = "") -> tuple[int, dict[str, str], str]:
            hdrs = {}
            if use_cookie:
                hdrs["Cookie"] = f"porttalk_admin_sid={use_cookie}"
            if headers:
                hdrs.update(headers)
            data_bytes = None
            method = "GET"
            if payload is not None:
                method = "POST"
                hdrs.setdefault("Content-Type", "application/json")
                hdrs.setdefault("Origin", admin_url)
                data_bytes = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(admin_url + path, data=data_bytes, headers=hdrs, method=method)
            try:
                with no_redir_opener.open(req, timeout=3.0) as resp:
                    return resp.status, dict(resp.headers.items()), resp.read().decode("utf-8")
            except urllib.error.HTTPError as err:
                return err.code, dict(err.headers.items()), err.read().decode("utf-8")

        tok1 = srv.issue_host_token()
        auth_code, auth_hdrs, _ = admin_raw(f"/host-auth?token={tok1}")
        assert auth_code == 302 and auth_hdrs.get("Location") == "/"
        set_admin_ck = auth_hdrs.get("Set-Cookie", "")
        assert "HttpOnly" in set_admin_ck and "SameSite=Strict" in set_admin_ck
        m_ck = re.search(r"porttalk_admin_sid=([^;]+)", set_admin_ck)
        assert m_ck is not None
        admin_cookie = m_ck.group(1)

        assert admin_raw(f"/host-auth?token={tok1}")[0] == 403
        assert admin_raw("/host-auth?token=badtoken")[0] == 403
        assert admin_raw("/api/session", headers={"Host": "evil.com"}, use_cookie=admin_cookie)[0] == 403
        assert admin_raw("/api/session", headers={"X-Forwarded-For": "203.0.113.10"}, use_cookie=admin_cookie)[0] == 403
        assert admin_raw("/api/mod", payload={"action": "kick", "target": "charlie"}, headers={"Origin": "https://evil.com"}, use_cookie=admin_cookie)[0] == 403

        def admin_post(path: str, payload: dict) -> tuple[int, dict]:
            st, _h, body = admin_raw(path, payload=payload, use_cookie=admin_cookie)
            return st, json.loads(body)

        def admin_get(path: str) -> tuple[int, dict]:
            st, _h, body = admin_raw(path, use_cookie=admin_cookie)
            return st, json.loads(body)

        c_mod = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
        c_reg = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
        c_charlie = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
        c_dave = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
        try:
            initial_accounts = [a["username"] for a in srv.auth.list_accounts()]
            assert initial_accounts == [], f"Expected no pre-seeded accounts, got {initial_accounts}"

            for reserved in ("admin", "host", "root", "system"):
                assert c_reg.register(reserved, "validpass123")["ok"] is False
            assert c_reg.register("shortpw", "1234567")["ok"] is False

            res_m = c_reg.register("mod", "modpass123")
            assert res_m["ok"] is True
            res_c = c_reg.register("charlie", "charlie123")
            assert res_c["ok"] is True
            res_dup = c_reg.register("Charlie", "charlie123")
            assert res_dup["ok"] is False
            res_d = c_reg.register("dave", "davepass12")
            assert res_d["ok"] is True

            assert c_charlie.login("admin", "admin123")["type"] == "auth_error"
            bad_login = c_charlie.login("charlie", "wrongpass")
            assert bad_login["type"] == "auth_error"

            w_mod = c_mod.login("mod", "modpass123")
            w_charlie = c_charlie.login("charlie", "charlie123")
            w_dave = c_dave.login("dave", "davepass12")
            assert w_mod["role"] == "user"
            assert w_charlie["role"] == "user" and w_charlie["created_at"] > 0
            assert w_dave["role"] == "user"

            a_sess_code, a_sess_body = admin_get("/api/session")
            assert a_sess_code == 200 and a_sess_body["ok"] is True and a_sess_body["role"] == "admin"
            assert a_sess_body["sid"] == "host-cookie" and len(a_sess_body["log_history"]) > 0
            _, admin_poll0 = admin_get("/api/poll")
            assert any(ev.get("type") == "server_log" and "[TCP LOGIN]" in ev.get("entry", "") for ev in admin_poll0["events"])

            mod_msgs = c_mod.drain_tcp(0.2)
            charlie_msgs = c_charlie.drain_tcp(0.2)
            dave_msgs = c_dave.drain_tcp(0.2)
            assert not any(m.get("type") in ("server_log", "server_log_history") for m in mod_msgs + charlie_msgs + dave_msgs)

            _, promote_mod = admin_post("/api/mod", {"action": "set_role", "target": "mod", "new_role": "moderator"})
            assert promote_mod["ok"] is True
            assert any(m.get("role") == "moderator" for m in c_mod.recv_tcp_until(lambda _a, m: m.get("type") == "role_updated"))
            c_charlie.drain_tcp(0.2)
            c_dave.drain_tcp(0.2)

            c_charlie.send_tcp({"type": "mod_action", "action": "suspend", "target": "dave", "duration": 60})
            r_user_mod = c_charlie.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result")[-1]
            assert r_user_mod["ok"] is False

            for forbidden_act, tgt in [("ban", "charlie"), ("mute", "charlie"), ("set_role", "charlie")]:
                c_mod.send_tcp({"type": "mod_action", "action": forbidden_act, "target": tgt, "duration": 60, "new_role": "moderator"})
                res = [m for m in c_mod.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
                assert res["ok"] is False, f"Moderator should not perform {forbidden_act} on {tgt}"

            c_mod.send_tcp({"type": "mod_action", "action": "suspend", "target": "charlie", "duration": 120})
            mod_res = [m for m in c_mod.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert mod_res["ok"] is True
            charlie_kicked = c_charlie.recv_tcp_until(lambda _a, m: m.get("type") == "kicked")
            assert any(m.get("type") == "kicked" for m in charlie_kicked)
            c_charlie.close()

            c_charlie_retry = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
            retry_res = c_charlie_retry.login("charlie", "charlie123")
            assert retry_res["type"] == "auth_error" and "suspended" in retry_res["message"].lower()
            c_charlie_retry.close()

            c_mod.send_tcp({"type": "mod_action", "action": "unsuspend", "target": "charlie"})
            unsusp_res = [m for m in c_mod.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert unsusp_res["ok"] is True

            c_charlie = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
            w_charlie2 = c_charlie.login("charlie", "charlie123")
            assert w_charlie2["type"] == "welcome"
            c_charlie.drain_tcp(0.2)
            c_dave.drain_tcp(0.2)

            _, mute_res = admin_post("/api/mod", {"action": "mute", "target": "charlie", "duration": 120})
            assert mute_res["ok"] is True
            c_charlie.drain_tcp(0.2)
            c_dave.drain_tcp(0.2)

            c_charlie.send_tcp({"type": "chat", "user": "charlie", "enc": False, "body": "blocked tcp", "seq": 1})
            c_charlie_msgs = c_charlie.recv_tcp_until(lambda _a, m: m.get("type") == "mod_notice")
            assert any(m.get("type") == "mod_notice" for m in c_charlie_msgs)
            assert not any(m.get("type") == "chat" for m in c_dave.drain_tcp(0.2))

            c_charlie.send_udp({"type": "chat", "user": "charlie", "token": c_charlie.udp_token, "enc": False, "body": "blocked udp", "seq": 2, "drop_rate": 0})
            c_charlie_udp = c_charlie.drain_udp(0.3)
            assert any(m.get("type") == "mod_notice" for m in c_charlie_udp)
            assert not any(m.get("type") == "chat" for m in c_dave.drain_udp(0.25))

            _, unmute_res = admin_post("/api/mod", {"action": "unmute", "target": "charlie"})
            assert unmute_res["ok"] is True
            c_charlie.drain_tcp(0.2)
            c_dave.drain_tcp(0.2)

            c_dave.send_tcp({"type": "mod_action", "action": "suspend", "target": "charlie", "duration": 60})
            dave_before = [m for m in c_dave.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert dave_before["ok"] is False

            _, role_res = admin_post("/api/mod", {"action": "set_role", "target": "dave", "new_role": "moderator"})
            assert role_res["ok"] is True
            dave_role_msgs = c_dave.recv_tcp_until(lambda _a, m: m.get("type") == "role_updated")
            assert any(m.get("role") == "moderator" for m in dave_role_msgs)

            c_dave.send_tcp({"type": "mod_action", "action": "ban", "target": "charlie"})
            dave_ban = [m for m in c_dave.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert dave_ban["ok"] is False

            c_dave.send_tcp({"type": "mod_action", "action": "suspend", "target": "charlie", "duration": 120})
            dave_susp = [m for m in c_dave.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert dave_susp["ok"] is True
            assert any(m.get("type") == "kicked" for m in c_charlie.recv_tcp_until(lambda _a, m: m.get("type") == "kicked"))
            c_charlie.close()

            c_dave.send_tcp({"type": "mod_action", "action": "unsuspend", "target": "charlie"})
            dave_unsusp = [m for m in c_dave.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert dave_unsusp["ok"] is True

            c_charlie = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
            assert c_charlie.login("charlie", "charlie123")["type"] == "welcome"
            c_charlie.drain_tcp(0.2)

            _, demote_res = admin_post("/api/mod", {"action": "set_role", "target": "dave", "new_role": "user"})
            assert demote_res["ok"] is True
            dave_demote = c_dave.recv_tcp_until(lambda _a, m: m.get("type") == "role_updated")
            assert any(m.get("role") == "user" for m in dave_demote)

            c_dave.send_tcp({"type": "mod_action", "action": "suspend", "target": "charlie", "duration": 60})
            dave_after = [m for m in c_dave.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert dave_after["ok"] is False

            _, ban_res = admin_post("/api/mod", {"action": "ban", "target": "dave"})
            assert ban_res["ok"] is True
            assert any(m.get("type") == "kicked" for m in c_dave.recv_tcp_until(lambda _a, m: m.get("type") == "kicked"))
            c_dave.close()

            c_dave_banned = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
            ban_login = c_dave_banned.login("dave", "davepass12")
            assert ban_login["type"] == "auth_error" and "banned" in ban_login["message"].lower()
            c_dave_banned.close()

            _, unban_res = admin_post("/api/mod", {"action": "unban", "target": "dave"})
            assert unban_res["ok"] is True
            c_dave = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
            assert c_dave.login("dave", "davepass12")["type"] == "welcome"
            c_dave.drain_tcp(0.2)
            c_charlie.drain_tcp(0.2)

            for i in range(1, 16):
                body = encrypt_message(f"TCP msg #{i}", "netlab2026")
                c_dave.send_tcp({"type": "chat", "user": "dave", "enc": True, "body": body, "seq": i})

            c_charlie_tcp = c_charlie.recv_tcp_until(
                lambda all_m, _m: sum(1 for x in all_m if x.get("type") == "chat" and x.get("proto") == "TCP") >= 15,
                timeout=3.0,
            )
            assert not any(m.get("type") in ("server_log", "server_log_history") for m in c_charlie_tcp)
            assert sum(1 for x in c_charlie_tcp if x.get("type") == "chat") == 15

            c_dave.send_udp({"type": "chat", "user": "dave", "token": c_dave.udp_token, "enc": False, "body": "UDP zero loss", "seq": 100, "drop_rate": 0})
            udp_zero = c_charlie.drain_udp(0.4)
            assert any(m.get("type") == "chat" and m.get("proto") == "UDP" and m.get("body") == "UDP zero loss" for m in udp_zero)
            c_dave.drain_udp(0.2)

            total_udp = 40
            for i in range(1, total_udp + 1):
                c_dave.send_udp({"type": "chat", "user": "dave", "token": c_dave.udp_token, "enc": True, "body": encrypt_message(f"U{i}", "netlab2026"), "seq": i, "drop_rate": 50})
                time.sleep(0.005)

            c_charlie_udp_msgs = [m for m in c_charlie.drain_udp(0.8) if m.get("type") == "chat"]
            c_dave_drops = [m for m in c_dave.drain_udp(0.8) if m.get("type") == "udp_dropped"]
            delivered = len(c_charlie_udp_msgs)
            dropped = len(c_dave_drops)
            assert 0 < delivered < total_udp
            assert delivered + dropped == total_udp

            print(
                f"[PASS] 2. Auth (8+ chars, reserved names, host-only admin token), RBAC, "
                f"TCP 15/15 reliable, UDP 50% loss ({delivered} delivered + {dropped} dropped = {total_udp})"
            )

            base_url = f"http://127.0.0.1:{srv.http_port}"

            def http_get_raw(path: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], str]:
                req = urllib.request.Request(base_url + path, headers=headers or {}, method="GET")
                try:
                    with urllib.request.urlopen(req, timeout=3.0) as resp:
                        return resp.status, dict(resp.headers.items()), resp.read().decode("utf-8")
                except urllib.error.HTTPError as err:
                    return err.code, dict(err.headers.items()), err.read().decode("utf-8")

            def http_post_full(path: str, payload: dict, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], dict]:
                req_hdrs = {"Content-Type": "application/json"}
                if headers:
                    req_hdrs.update(headers)
                req = urllib.request.Request(
                    base_url + path,
                    data=json.dumps(payload).encode("utf-8"),
                    headers=req_hdrs,
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req, timeout=3.0) as resp:
                        return resp.status, dict(resp.headers.items()), json.loads(resp.read().decode("utf-8"))
                except urllib.error.HTTPError as err:
                    return err.code, dict(err.headers.items()), json.loads(err.read().decode("utf-8"))

            def http_post_raw(path: str, payload: dict, headers: dict[str, str] | None = None) -> tuple[int, dict]:
                st, _hdrs, body = http_post_full(path, payload, headers=headers)
                return st, body

            def http_get(path: str) -> tuple[int, str]:
                st, _hdrs, body = http_get_raw(path)
                return st, body

            def http_post(path: str, payload: dict) -> dict:
                _st, data = http_post_raw(path, payload)
                return data

            code, hdrs, html = http_get_raw("/")
            assert code == 200 and "PortTalk" in html
            assert hdrs.get("Cache-Control") == "no-store"

            css_code, css_hdrs, css_body = http_get_raw("/app.css")
            assert css_code == 200 and "text/css" in css_hdrs.get("Content-Type", "") and "--bg:#0C111B" in css_body
            js_code, js_hdrs, js_body = http_get_raw("/app.js")
            assert js_code == 200 and "javascript" in js_hdrs.get("Content-Type", "") and "pollOnce" in js_body
            with urllib.request.urlopen(base_url + "/logo.png", timeout=3.0) as logo_resp:
                logo_bytes = logo_resp.read()
                assert logo_resp.status == 200
                assert "image/png" in logo_resp.headers.get("Content-Type", "")
                assert logo_bytes.startswith(b"\x89PNG") and len(logo_bytes) > 100

            trav_code, _th, _tb = http_get_raw("/../server.py")
            assert trav_code == 404
            srv_code, _sh, _sb = http_get_raw("/server.py")
            assert srv_code == 404
            chat_db_code, _ch, _cb = http_get_raw("/chat_db.json")
            assert chat_db_code == 404

            assert http_post("/api/register", {"user": "admin", "password": "validpass123"})["ok"] is False
            assert http_post("/api/register", {"user": "webuser", "password": "short"})["ok"] is False
            wreg = http_post("/api/register", {"user": "webuser", "password": "webpass123"})
            assert wreg["ok"] is True

            for _ in range(5):
                bad_try = http_post("/api/login", {"user": "webuser", "password": "wrongpassword"})
                assert bad_try["ok"] is False
            limited_try = http_post("/api/login", {"user": "webuser", "password": "webpass123"})
            assert limited_try["ok"] is False and "too many" in limited_try["message"].lower()

            wreg_alt = http_post("/api/register", {"user": "webuser", "password": "webpass123"})
            assert wreg_alt["ok"] is False
            assert http_post("/api/register", {"user": "web_ok", "password": "webpass123"})["ok"] is True
            wlogin_ok = http_post("/api/login", {"user": "web_ok", "password": "webpass123"})
            assert wlogin_ok["ok"] is True
            srv.auth._login_failures.clear()

            wlogin = http_post("/api/login", {"user": "webuser", "password": "webpass123"})
            assert wlogin["ok"] is True and wlogin["sid"]
            wsid = wlogin["sid"]

            u_urls_code, _, _ = http_get_raw(f"/api/urls?sid={wsid}")
            assert u_urls_code == 403
            u_pub_code, _ = http_post_raw("/api/public-url", {"sid": wsid})
            assert u_pub_code == 403
            u_burst_code, _ = http_post_raw("/api/burst", {"sid": wsid, "mode": "tcp", "loss": 0})
            assert u_burst_code == 403

            forged_hdrs = {
                "Host": f"127.0.0.1:{srv.admin_port}",
                "Origin": admin_url,
                "Cookie": f"porttalk_admin_sid={admin_cookie}; netchat_sid={admin_cookie}",
            }
            tok2 = srv.issue_host_token()
            assert http_get_raw(f"/host-auth?token={tok2}", headers=forged_hdrs)[0] == 404
            assert http_get_raw(f"/api/urls?sid={admin_cookie}", headers=forged_hdrs)[0] == 403
            assert http_post_raw("/api/public-url", {"sid": admin_cookie}, headers=forged_hdrs)[0] == 403
            assert http_post_raw("/api/burst", {"sid": admin_cookie, "mode": "tcp", "loss": 0}, headers=forged_hdrs)[0] == 403
            assert http_post_raw("/api/mod", {"sid": admin_cookie, "action": "kick", "target": "web_ok"}, headers=forged_hdrs)[1]["ok"] is False
            assert http_get_raw("/api/session", headers={"Cookie": f"porttalk_admin_sid={admin_cookie}"})[0] == 401
            assert http_get_raw("/api/session", headers={"Cookie": f"netchat_sid={admin_cookie}"})[0] == 403

            c_dave.drain_tcp(0.2)
            wchat = http_post("/api/chat", {"sid": wsid, "text": "Hello from browser!"})
            assert wchat["ok"] is True
            dave_got_web = c_dave.recv_tcp_until(
                lambda _a, m: m.get("type") == "chat" and m.get("sender") == "webuser"
            )
            web_chat_pkt = [m for m in dave_got_web if m.get("type") == "chat" and m.get("sender") == "webuser"][-1]
            ok_dec, plain_dec = decrypt_message(web_chat_pkt["body"], "netlab2026")
            assert ok_dec and plain_dec == "Hello from browser!"

            c_dave.send_tcp(
                {"type": "chat", "user": "dave", "enc": True, "body": encrypt_message("Hi webuser!", "netlab2026"), "seq": 500}
            )
            all_poll_events = []
            deadline_poll = time.time() + 1.5
            while time.time() < deadline_poll:
                _, poll_raw = http_get(f"/api/poll?sid={wsid}")
                poll_data = json.loads(poll_raw)
                assert poll_data["ok"] is True
                all_poll_events.extend(poll_data["events"])
                if any(ev.get("type") == "chat" and ev.get("sender") == "dave" and ev.get("body") == "Hi webuser!" for ev in all_poll_events):
                    break
                time.sleep(0.05)
            assert any(
                ev.get("type") == "chat" and ev.get("sender") == "dave" and ev.get("body") == "Hi webuser!"
                for ev in all_poll_events
            )
            assert not any(ev.get("type") == "wire" for ev in all_poll_events)

            bad_pw_code, bad_pw_res = http_post_raw(
                "/api/password", {"sid": wsid, "current_password": "wrong", "new_password": "webpass456"}
            )
            assert bad_pw_code == 400 and bad_pw_res["ok"] is False
            good_pw_code, good_pw_res = http_post_raw(
                "/api/password", {"sid": wsid, "current_password": "webpass123", "new_password": "webpass456"}
            )
            assert good_pw_code == 200 and good_pw_res["ok"] is True
            assert http_post("/api/logout", {"sid": wsid})["ok"] is True
            old_sess_code, _sh, old_sess_raw = http_get_raw(f"/api/session?sid={wsid}")
            assert old_sess_code == 401 and json.loads(old_sess_raw)["ok"] is False
            assert http_post("/api/login", {"user": "webuser", "password": "webpass123"})["ok"] is False
            relogin_code, relogin_hdrs, relogin = http_post_full("/api/login", {"user": "webuser", "password": "webpass456"})
            assert relogin_code == 200 and relogin["ok"] is True
            wsid = relogin["sid"]
            set_cookie_val = relogin_hdrs.get("Set-Cookie", "")
            assert f"netchat_sid={wsid}" in set_cookie_val and "HttpOnly" in set_cookie_val

            cookie_code, _ch, cookie_raw = http_get_raw("/api/session", headers={"Cookie": f"netchat_sid={wsid}"})
            cookie_sess = json.loads(cookie_raw)
            assert cookie_code == 200 and cookie_sess["ok"] is True and cookie_sess["user"] == "webuser"

            cookie_rooms_code, _crh, cookie_rooms_raw = http_get_raw("/api/rooms", headers={"Cookie": f"netchat_sid={wsid}"})
            assert cookie_rooms_code == 200 and json.loads(cookie_rooms_raw)["ok"] is True
            cookie_chat_code, cookie_chat_res = http_post_raw("/api/chat", {"text": "Cookie auth chat", "room": "lab"}, headers={"Cookie": f"netchat_sid={wsid}"})
            assert cookie_chat_code == 200 and cookie_chat_res["ok"] is True
            bad_dur_code, bad_dur_res = http_post_raw("/api/mod", {"sid": wsid, "action": "suspend", "target": "dave", "duration": "not_a_number"})
            assert bad_dur_code == 200 and bad_dur_res["ok"] is False

            wlogin_mobile = http_post("/api/login", {"user": "webuser", "password": "webpass456"})
            assert wlogin_mobile["ok"] is True and wlogin_mobile["sid"] != wsid
            wsid_mobile = wlogin_mobile["sid"]
            assert http_get_raw(f"/api/session?sid={wsid}")[0] == 200
            assert http_get_raw(f"/api/session?sid={wsid_mobile}")[0] == 200

            sess_u_code, _suh, sess_u_raw = http_get_raw(f"/api/session?sid={wsid}")
            sess_u = json.loads(sess_u_raw)
            assert sess_u_code == 200 and sess_u["ok"] is True and sess_u["user"] == "webuser"
            assert sess_u["role"] == "user" and sess_u["log_history"] == []

            sess_missing_code, _smh, sess_missing_raw = http_get_raw("/api/session?sid=nonexistent")
            assert sess_missing_code == 401 and json.loads(sess_missing_raw)["ok"] is False

            urls_code, urls_json = admin_get("/api/urls")
            assert urls_code == 200 and urls_json["ok"] is True and urls_json["tcp_port"] == srv.tcp_port

            assert http_get_raw(f"/api/urls?sid={wsid}")[0] == 403
            assert http_post_raw("/api/public-url", {"sid": wsid})[0] == 403
            assert http_get_raw(f"/api/public-qr?sid={wsid}")[0] == 400
            assert make_qr_png("https://demo123.lhr.life").startswith(b"\x89PNG")
            srv.public_url = "https://demo123.lhr.life"
            try:
                with urllib.request.urlopen(base_url + f"/api/public-qr?sid={wsid}", timeout=3.0) as qr_resp:
                    qr_bytes = qr_resp.read()
                    assert qr_resp.status == 200
                    assert "image/png" in qr_resp.headers.get("Content-Type", "")
                    assert _decode_qr_png(qr_bytes) == "https://demo123.lhr.life"
                q_adm_req = urllib.request.Request(
                    admin_url + "/api/public-qr?sid=host-cookie",
                    headers={"Cookie": f"porttalk_admin_sid={admin_cookie}"},
                    method="GET",
                )
                with urllib.request.urlopen(q_adm_req, timeout=3.0) as qr_adm_resp:
                    qr_adm_bytes = qr_adm_resp.read()
                    assert qr_adm_resp.status == 200
                    assert _decode_qr_png(qr_adm_bytes) == "https://demo123.lhr.life"
            finally:
                srv.public_url = ""

            pub_code, pub_res = admin_post("/api/public-url", {})
            assert pub_code == 200 and pub_res["ok"] is True
            srv.stop_public_tunnel()

            tcp_b_code, tcp_b_res = admin_post("/api/burst", {"mode": "tcp", "loss": 50})
            assert tcp_b_code == 200 and tcp_b_res["results"] == [True, True, True, True, True]
            assert tcp_b_res["delivered"] == 5 and tcp_b_res["lost"] == 0

            udp_b_code, udp_b_res = admin_post("/api/burst", {"mode": "udp", "loss": 80})
            assert udp_b_code == 200 and len(udp_b_res["results"]) == 5 and udp_b_res["simulation"] is True

            http_post("/api/chat", {"sid": wsid, "text": "Wire check msg"})
            _, admin_poll = admin_get("/api/poll")
            assert any(
                ev.get("type") == "wire" and str(ev.get("payload", "")).startswith("ENC$")
                for ev in admin_poll["events"]
            )
            _, user_poll_raw = http_get(f"/api/poll?sid={wsid}")
            assert not any(ev.get("type") == "wire" for ev in json.loads(user_poll_raw)["events"])

            assert http_post("/api/register", {"user": "user2", "password": "u2pass123"})["ok"] is True
            assert http_post("/api/register", {"user": "user3", "password": "u3pass123"})["ok"] is True
            sid2 = http_post("/api/login", {"user": "user2", "password": "u2pass123"})["sid"]
            sid3 = http_post("/api/login", {"user": "user3", "password": "u3pass123"})["sid"]
            http_get(f"/api/poll?sid={wsid}")
            http_get(f"/api/poll?sid={sid2}")
            http_get(f"/api/poll?sid={sid3}")

            dm_id = "dm:user2:webuser"
            dm_send = http_post_raw("/api/chat", {"sid": wsid, "text": "Secret DM text", "room": dm_id})
            assert dm_send[0] == 200 and dm_send[1]["ok"] is True

            p1 = json.loads(http_get(f"/api/poll?sid={wsid}")[1])["events"]
            p2 = json.loads(http_get(f"/api/poll?sid={sid2}")[1])["events"]
            p3 = json.loads(http_get(f"/api/poll?sid={sid3}")[1])["events"]
            assert any(e.get("type") == "chat" and e.get("room") == dm_id and e.get("body") == "Secret DM text" for e in p1)
            assert any(e.get("type") == "chat" and e.get("room") == dm_id and e.get("body") == "Secret DM text" for e in p2)
            assert not any(e.get("body") == "Secret DM text" for e in p3)

            assert http_get_raw(f"/api/room/messages?sid={sid3}&room={dm_id}")[0] == 403
            assert http_post_raw("/api/chat", {"sid": sid3, "text": "Snooping", "room": dm_id})[0] == 403

            assert http_post_raw("/api/room/read", {"sid": sid2, "room": dm_id})[0] == 200
            p1_receipt = json.loads(http_get(f"/api/poll?sid={wsid}")[1])["events"]
            assert any(
                e.get("type") == "read_receipt" and e.get("room") == dm_id and e.get("user") == "user2" and e.get("last_read_id", 0) > 0
                for e in p1_receipt
            )
            dm_hist_chk = json.loads(http_get_raw(f"/api/room/messages?sid={wsid}&room={dm_id}")[2])
            assert dm_hist_chk["read_by"].get("user2", 0) >= dm_hist_chk["messages"][-1]["id"]

            dm_23_id = "dm:user2:user3"
            assert http_post_raw("/api/chat", {"sid": sid2, "text": "Restart DM ok", "room": dm_23_id})[0] == 200

            grp_create = http_post_raw("/api/groups", {"sid": wsid, "name": "Lab Study", "members": ["user2"]})
            assert grp_create[0] == 200 and grp_create[1]["ok"] is True
            gid = grp_create[1]["group"]["id"]

            assert http_get_raw(f"/api/room/messages?sid={sid3}&room={gid}")[0] == 403
            assert http_post_raw("/api/chat", {"sid": sid3, "text": "Intruder", "room": gid})[0] == 403

            assert http_post_raw("/api/chat", {"sid": sid2, "text": "Group hello", "room": gid})[0] == 200
            gp1 = json.loads(http_get(f"/api/poll?sid={wsid}")[1])["events"]
            gp3 = json.loads(http_get(f"/api/poll?sid={sid3}")[1])["events"]
            assert any(e.get("type") == "chat" and e.get("room") == gid and e.get("body") == "Group hello" for e in gp1)
            assert not any(e.get("body") == "Group hello" for e in gp3)

            rooms_u2 = json.loads(http_get(f"/api/rooms?sid={sid2}")[1])["rooms"]
            rooms_wu = json.loads(http_get(f"/api/rooms?sid={wsid}")[1])["rooms"]
            lab_u2 = [r for r in rooms_u2 if r["id"] == "lab"][0]
            assert lab_u2["name"] == "General"
            assert lab_u2["last_message"] is not None
            assert not str(lab_u2["last_message"]["text"]).startswith("ENC$")
            assert lab_u2["last_message"]["at"] > 0
            assert lab_u2["unread"] > 0

            grp_wu = [r for r in rooms_wu if r["id"] == gid][0]
            assert grp_wu["unread"] == 1
            assert grp_wu["last_message"]["sender"] == "user2" and grp_wu["last_message"]["text"] == "Group hello"

            read_wu = http_post_raw("/api/room/read", {"sid": wsid, "room": gid})
            assert read_wu[0] == 200 and read_wu[1]["ok"] is True
            rooms_wu_after = json.loads(http_get(f"/api/rooms?sid={wsid}")[1])["rooms"]
            assert [r for r in rooms_wu_after if r["id"] == gid][0]["unread"] == 0
            assert http_post_raw("/api/room/read", {"sid": sid3, "room": gid})[0] == 403
            assert http_post_raw("/api/room/read", {"sid": sid3, "room": dm_id})[0] == 403

            lab_msgs_data = json.loads(http_get(f"/api/room/messages?sid={wsid}&room=lab")[1])["messages"]
            lab_ids = [int(m["id"]) for m in lab_msgs_data]
            assert len(lab_ids) > 1 and lab_ids == sorted(lab_ids) and len(set(lab_ids)) == len(lab_ids)
            assert all(float(m.get("at", 0)) > 0 for m in lab_msgs_data)

            add_res = http_post_raw("/api/groups/add", {"sid": wsid, "room": gid, "user": "user3"})
            assert add_res[0] == 200 and add_res[1]["ok"] is True
            u3_hist = json.loads(http_get_raw(f"/api/room/messages?sid={sid3}&room={gid}")[2])
            assert any(m.get("body") == "Group hello" for m in u3_hist["messages"])

            leave_res = http_post_raw("/api/groups/leave", {"sid": sid3, "room": gid})
            assert leave_res[0] == 200 and leave_res[1]["ok"] is True
            assert http_get_raw(f"/api/room/messages?sid={sid3}&room={gid}")[0] == 403

            assert http_post_raw("/api/chat", {"sid": wsid, "text": "Temp DM delete me", "room": dm_id})[0] == 200
            dm_msgs_del = json.loads(http_get_raw(f"/api/room/messages?sid={wsid}&room={dm_id}")[2])["messages"]
            temp_dm_mid = [m["id"] for m in dm_msgs_del if m.get("body") == "Temp DM delete me"][-1]
            http_get(f"/api/poll?sid={sid2}")
            assert http_post_raw("/api/chat/delete", {"sid": sid2, "room": dm_id, "msg_id": temp_dm_mid})[0] == 403
            del_dm_msg_res = http_post_raw("/api/chat/delete", {"sid": wsid, "room": dm_id, "msg_id": temp_dm_mid})
            assert del_dm_msg_res[0] == 200 and del_dm_msg_res[1]["ok"] is True
            u2_del_ev = json.loads(http_get(f"/api/poll?sid={sid2}")[1])["events"]
            assert any(ev.get("type") == "chat_deleted" and ev.get("room") == dm_id and ev.get("msg_id") == temp_dm_mid for ev in u2_del_ev)
            dm_msgs_after = json.loads(http_get_raw(f"/api/room/messages?sid={wsid}&room={dm_id}")[2])["messages"]
            assert not any(m.get("id") == temp_dm_mid for m in dm_msgs_after)

            wu_lab_mids = [m["id"] for m in lab_msgs_data if m.get("sender") == "webuser"]
            assert len(wu_lab_mids) > 0
            assert admin_post("/api/chat/delete", {"room": "lab", "msg_id": wu_lab_mids[0]})[0] == 200

            dm_del_room = "dm:user3:webuser"
            assert http_post_raw("/api/chat", {"sid": wsid, "text": "Delete whole DM", "room": dm_del_room})[0] == 200
            http_get(f"/api/poll?sid={wsid}")
            del_room_res = http_post_raw("/api/room/delete", {"sid": sid3, "room": dm_del_room})
            assert del_room_res[0] == 200 and del_room_res[1]["removed"] is True
            assert not any(r["id"] == dm_del_room for r in json.loads(http_get(f"/api/rooms?sid={sid3}")[1])["rooms"])
            wu_clear_ev = json.loads(http_get(f"/api/poll?sid={wsid}")[1])["events"]
            assert any(ev.get("type") == "chat_cleared" and ev.get("room") == dm_del_room and ev.get("removed") is True for ev in wu_clear_ev)

            grp_del_create = http_post_raw("/api/groups", {"sid": wsid, "name": "Temp Delete Group", "members": ["user2"]})
            assert grp_del_create[0] == 200
            gid_del = grp_del_create[1]["group"]["id"]
            assert http_post_raw("/api/room/delete", {"sid": sid2, "room": gid_del})[0] == 403
            grp_del_res = http_post_raw("/api/room/delete", {"sid": wsid, "room": gid_del})
            assert grp_del_res[0] == 200 and grp_del_res[1]["removed"] is True
            assert not any(r["id"] == gid_del for r in json.loads(http_get(f"/api/rooms?sid={sid2}")[1])["rooms"])

            assert http_post_raw("/api/room/delete", {"sid": wsid, "room": "lab"})[0] == 403
            lab_clear_code, lab_clear_res = admin_post("/api/room/delete", {"room": "lab"})
            assert lab_clear_code == 200 and lab_clear_res["removed"] is False
            assert json.loads(http_get_raw(f"/api/room/messages?sid={wsid}&room=lab")[2])["messages"] == []
            assert admin_post("/api/chat", {"text": "Post-clear lab message", "room": "lab"})[0] == 200

            assert admin_post("/api/mod", {"action": "mute", "target": "webuser", "duration": 60})[1]["ok"] is True
            assert http_post_raw("/api/chat", {"sid": wsid, "text": "Muted DM", "room": dm_id})[0] == 403
            assert http_post_raw("/api/chat", {"sid": wsid, "text": "Muted Group", "room": gid})[0] == 403
            assert admin_post("/api/mod", {"action": "unmute", "target": "webuser"})[1]["ok"] is True

            assert http_post("/api/register", {"user": "temp_kick", "password": "tkpass123"})["ok"] is True
            sid_tk = http_post("/api/login", {"user": "temp_kick", "password": "tkpass123"})["sid"]
            assert http_post_raw("/api/chat", {"sid": sid_tk, "text": "Temp hi", "room": "dm:temp_kick:user2"})[0] == 200
            assert admin_post("/api/mod", {"action": "kick", "target": "temp_kick"})[1]["ok"] is True
            kicked_tk_ev = json.loads(http_get(f"/api/poll?sid={sid_tk}")[1])["events"]
            assert any(ev.get("type") == "kicked" for ev in kicked_tk_ev)
            assert http_post("/api/login", {"user": "temp_kick", "password": "tkpass123"})["ok"] is False
            assert not any(a["username"] == "temp_kick" for a in admin_get("/api/accounts")[1]["accounts"])
            assert not any(r["id"] == "dm:temp_kick:user2" for r in json.loads(http_get(f"/api/rooms?sid={sid2}")[1])["rooms"])
            assert http_post("/api/register", {"user": "temp_kick", "password": "tkpass123"})["ok"] is True

            c_mod.send_tcp({"type": "mod_action", "action": "kick", "target": "temp_kick"})
            mod_kick_tk = [m for m in c_mod.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert mod_kick_tk["ok"] is True
            assert http_post("/api/login", {"user": "temp_kick", "password": "tkpass123"})["ok"] is False
            assert not any(a["username"] == "temp_kick" for a in admin_get("/api/accounts")[1]["accounts"])

            _, ban_web_res = admin_post("/api/mod", {"action": "ban", "target": "webuser"})
            assert ban_web_res["ok"] is True

            rooms_u2_after_ban = json.loads(http_get(f"/api/rooms?sid={sid2}")[1])
            assert not any(u["username"] == "webuser" for u in rooms_u2_after_ban["users"])
            assert not any(r["id"] == dm_id for r in rooms_u2_after_ban["rooms"])
            assert http_get_raw(f"/api/room/messages?sid={sid2}&room={dm_id}")[0] == 403
            admin_accts_after_ban = admin_get("/api/accounts")[1]["accounts"]
            assert any(a["username"] == "webuser" and a["banned"] is True for a in admin_accts_after_ban)

            _, poll_after_ban_raw = http_get(f"/api/poll?sid={wsid}")
            poll_after_ban = json.loads(poll_after_ban_raw)
            assert any(ev.get("type") == "kicked" for ev in poll_after_ban["events"])

            _, poll_mobile_ban_raw = http_get(f"/api/poll?sid={wsid_mobile}")
            poll_mobile_ban = json.loads(poll_mobile_ban_raw)
            assert any(ev.get("type") == "kicked" for ev in poll_mobile_ban["events"])

            wlogin_blocked = http_post("/api/login", {"user": "webuser", "password": "webpass456"})
            assert wlogin_blocked["ok"] is False and "banned" in wlogin_blocked["message"].lower()

            print("[PASS] 3. Web UI & Console APIs: static allowlist, 8080/8081 isolation, forged-header blocking, burst sim, and live ban kick")
        finally:
            for cl in (c_mod, c_reg, c_charlie, c_dave):
                cl.close()
            srv.stop()

        srv2 = ChatServer(host="127.0.0.1", tcp_port=0, udp_port=0, http_port=0, db_path=db_file)
        srv2.start()
        try:
            assert (Path(db_file).parent / "server.log").is_file()
            b2 = f"http://127.0.0.1:{srv2.http_port}"
            with urllib.request.urlopen(b2 + f"/api/session?sid={sid2}", timeout=3.0) as resp2:
                r2_data = json.loads(resp2.read().decode("utf-8"))
                assert resp2.status == 200 and r2_data["ok"] is True and r2_data["user"] == "user2"
            try:
                urllib.request.urlopen(b2 + f"/api/session?sid={wsid}", timeout=3.0)
                raise AssertionError("Banned session should not survive restart")
            except urllib.error.HTTPError as err2:
                assert err2.code == 401
            try:
                urllib.request.urlopen(b2 + f"/api/session?sid={admin_cookie}", timeout=3.0)
                raise AssertionError("Admin cookie should not work on public port after restart")
            except urllib.error.HTTPError as err_adm:
                assert err_adm.code == 401

            with urllib.request.urlopen(b2 + f"/api/room/messages?sid={sid2}&room={dm_23_id}", timeout=3.0) as r_dm:
                dm_hist2 = json.loads(r_dm.read().decode("utf-8"))["messages"]
                assert any(m.get("body") == "Restart DM ok" and m.get("id", 0) > 0 and m.get("at", 0) > 0 for m in dm_hist2)

            with urllib.request.urlopen(b2 + f"/api/room/messages?sid={sid2}&room={gid}", timeout=3.0) as r_grp:
                grp_hist2 = json.loads(r_grp.read().decode("utf-8"))["messages"]
                assert any(m.get("body") == "Group hello" for m in grp_hist2)

            with urllib.request.urlopen(b2 + f"/api/rooms?sid={sid2}", timeout=3.0) as r_rooms2:
                rooms2_body = json.loads(r_rooms2.read().decode("utf-8"))
                rooms2 = rooms2_body["rooms"]
                assert not any(u["username"] == "webuser" for u in rooms2_body["users"])
                assert [r for r in rooms2 if r["id"] == "lab"][0]["unread"] > 0
                assert [r for r in rooms2 if r["id"] == dm_23_id][0]["last_message"]["text"] == "Restart DM ok"

            try:
                urllib.request.urlopen(b2 + f"/api/room/messages?sid={sid3}&room={gid}", timeout=3.0)
                raise AssertionError("Removed member should stay refused after restart")
            except urllib.error.HTTPError as err3:
                assert err3.code == 403

            try:
                urllib.request.urlopen(b2 + "/chat_db.json", timeout=3.0)
                raise AssertionError("chat_db.json must not be served over HTTP")
            except urllib.error.HTTPError as err4:
                assert err4.code == 404

            print("[PASS] 4. Session, chat history, DM/group membership, and unread receipts persist across restart")
        finally:
            srv2.stop()


def test_public_url_parser() -> None:
    assert extract_public_url("More details at https://localhost.run/docs/custom-domains") == ""
    assert extract_public_url("Go to https://admin.localhost.run/") == ""
    assert extract_public_url("INF | Your quick Tunnel has been created! https://abc-xyz.trycloudflare.com") == "https://abc-xyz.trycloudflare.com"
    assert (
        extract_public_url('{"type":"run.localhost.tunnel.registered","data":{"address":"2b40a187e75435.app.lhr.life"}}')
        == "https://2b40a187e75435.app.lhr.life"
    )
    assert extract_public_url("tunneled with tls termination, https://abc123.lhr.life") == "https://abc123.lhr.life"
    print("[PASS] 5. Public tunnel URL parser: extracts .trycloudflare.com and .lhr.life")


def test_migration_and_busy_port() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        legacy = tmp / "legacy"
        data = legacy / "data"
        legacy.mkdir()
        data.mkdir()
        (legacy / "users_db.json").write_text('{"old": 1}', encoding="utf-8")
        (legacy / "chat_db.json").write_text('{"chat": 1}', encoding="utf-8")
        (legacy / "sessions_db.json").write_text('{"old_sess": 1}', encoding="utf-8")
        (data / "sessions_db.json").write_text('{"newer_sess": 2}', encoding="utf-8")

        _migrate_legacy_data(legacy, data)
        assert (data / "users_db.json").read_text(encoding="utf-8") == '{"old": 1}'
        assert (data / "chat_db.json").read_text(encoding="utf-8") == '{"chat": 1}'
        assert (data / "sessions_db.json").read_text(encoding="utf-8") == '{"newer_sess": 2}'
        assert (legacy / "users_db.json").exists()

        purge_db = tmp / "purge_users.json"
        purge_db.write_text(
            json.dumps(
                {
                    "admin": {"username": "admin", "salt": "aa" * 16, "password_hash": "bb" * 32, "role": "admin"},
                    "alice": {"username": "alice", "salt": "cc" * 16, "password_hash": "dd" * 32, "role": "user"},
                }
            ),
            encoding="utf-8",
        )
        store = AuthStore(purge_db)
        accts = [a["username"] for a in store.list_accounts()]
        assert accts == ["alice"], f"Default/legacy admin should be stripped, keeping alice: {accts}"

        s1 = ChatServer(host="127.0.0.1", tcp_port=0, udp_port=0, http_port=0, db_path=data / "s1.json")
        s1.start()
        try:
            assert (data / "secret.key").is_file() and len((data / "secret.key").read_text(encoding="utf-8")) == 64
            with urllib.request.urlopen(f"http://127.0.0.1:{s1.http_port}/api/health", timeout=3.0) as hresp:
                hdata = json.loads(hresp.read().decode("utf-8"))
                assert hdata == {"ok": True, "app": "PortTalk", "version": "2.0-host-admin"}, hdata

            import os as _os
            import threading as _threading
            from http.server import BaseHTTPRequestHandler, HTTPServer
            from porttalk_web import check_server_status

            st_ready, own_ready = check_server_status("127.0.0.1", s1.http_port)
            assert st_ready == "ready" and own_ready == ""

            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as free_sock:
                free_sock.bind(("127.0.0.1", 0))
                closed_port = free_sock.getsockname()[1]
            st_down, _ = check_server_status("127.0.0.1", closed_port)
            assert st_down == "down"

            class _DummyHandler(BaseHTTPRequestHandler):
                def log_message(self, format: str, *args: object) -> None:
                    return

                def do_GET(self) -> None:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"other app")

            dummy_httpd = HTTPServer(("127.0.0.1", 0), _DummyHandler)
            dummy_port = dummy_httpd.server_address[1]
            dummy_thread = _threading.Thread(target=dummy_httpd.serve_forever, daemon=True)
            dummy_thread.start()
            try:
                st_other, own_other = check_server_status("127.0.0.1", dummy_port)
                assert st_other == "other" and str(_os.getpid()) in own_other, (st_other, own_other)
            finally:
                dummy_httpd.shutdown()
                dummy_httpd.server_close()

            s2 = ChatServer(
                host="127.0.0.1",
                tcp_port=s1.tcp_port,
                udp_port=s1.udp_port,
                http_port=s1.http_port,
                admin_port=s1.admin_port,
                db_path=data / "s2.json",
            )
            try:
                s2.start()
                raise AssertionError("Second server should fail on busy port")
            except RuntimeError as exc:
                assert str(s1.tcp_port) in str(exc) and "already in use" in str(exc).lower()
        finally:
            s1.stop()
    print("[PASS] 6. Legacy migration, admin removal preserving users, and exclusive port bind checks")


def _parse_png_matrix(png_bytes: bytes, scale: int = 8, border: int = 4) -> list[list[int]]:
    assert png_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    pos = 8
    width = 0
    height = 0
    idat_parts: list[bytes] = []
    saw_iend = False
    while pos < len(png_bytes):
        length = struct.unpack(">I", png_bytes[pos:pos + 4])[0]
        tag = png_bytes[pos + 4:pos + 8]
        chunk_data = png_bytes[pos + 8:pos + 8 + length]
        crc_actual = struct.unpack(">I", png_bytes[pos + 8 + length:pos + 12 + length])[0]
        assert (zlib.crc32(tag + chunk_data) & 0xFFFFFFFF) == crc_actual
        pos += 12 + length
        if tag == b"IHDR":
            width, height, bit_depth, color_type, comp, flt, inter = struct.unpack(">IIBBBBB", chunk_data)
            assert width == height and bit_depth == 8 and color_type == 0
            assert (comp, flt, inter) == (0, 0, 0)
        elif tag == b"IDAT":
            idat_parts.append(chunk_data)
        elif tag == b"IEND":
            saw_iend = True
            break
    assert saw_iend and width > 0
    raw = zlib.decompress(b"".join(idat_parts))
    stride = width + 1
    assert len(raw) == height * stride
    size = width // scale - 2 * border
    assert size in (21, 25, 29, 33, 37, 41)
    for r_px in range(height):
        assert raw[r_px * stride] == 0
    for r_px in range(border * scale):
        assert all(raw[r_px * stride + 1 + c_px] == 0xFF for c_px in range(width))
        assert all(raw[(height - 1 - r_px) * stride + 1 + c_px] == 0xFF for c_px in range(width))
    matrix: list[list[int]] = []
    for r in range(size):
        row: list[int] = []
        r_px = (border + r) * scale + scale // 2
        for c_px in range(border * scale):
            assert raw[r_px * stride + 1 + c_px] == 0xFF
            assert raw[r_px * stride + 1 + (width - 1 - c_px)] == 0xFF
        for c in range(size):
            c_px = (border + c) * scale + scale // 2
            px = raw[r_px * stride + 1 + c_px]
            assert px in (0x00, 0xFF)
            row.append(1 if px == 0x00 else 0)
        matrix.append(row)
    return matrix


def _decode_qr_png(png_bytes: bytes, scale: int = 8, border: int = 4) -> str:
    grid = _parse_png_matrix(png_bytes, scale=scale, border=border)
    size = len(grid)
    ver = (size - 17) // 4
    spec_size, num_blocks, data_per_block, ecc_len, align = qr_utils._VERSIONS[ver]
    assert spec_size == size

    for i in range(8, size - 8):
        expected = 1 if i % 2 == 0 else 0
        assert grid[6][i] == expected and grid[i][6] == expected
    assert grid[4 * ver + 9][8] == 1

    c1 = (
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    )
    fmt1 = 0
    for r, c in c1:
        fmt1 = (fmt1 << 1) | grid[r][c]
    fmt2 = 0
    for i in range(7):
        fmt2 = (fmt2 << 1) | grid[size - 1 - i][8]
    for i in range(7, 15):
        fmt2 = (fmt2 << 1) | grid[8][size - 15 + i]
    assert fmt1 == fmt2, f"Format copies differ: {fmt1:015b} vs {fmt2:015b}"

    unmasked = fmt1 ^ 0x5412
    data5 = unmasked >> 10
    bch = data5 << 10
    for shift in range(4, -1, -1):
        if bch & (1 << (shift + 10)):
            bch ^= 0x537 << shift
    assert ((data5 << 10) | bch) == unmasked, f"Invalid BCH format: {unmasked:015b}"
    ec_bits = (data5 >> 3) & 3
    mask = data5 & 7
    assert ec_bits == 0b01

    reserved = [[False] * size for _ in range(size)]
    for fr0, fc0 in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                rr, cc = fr0 + dr, fc0 + dc
                if 0 <= rr < size and 0 <= cc < size:
                    reserved[rr][cc] = True
    for ar in align:
        for ac in align:
            if not reserved[ar][ac]:
                for dr in range(-2, 3):
                    for dc in range(-2, 3):
                        reserved[ar + dr][ac + dc] = True
    for i in range(8, size - 8):
        reserved[6][i] = True
        reserved[i][6] = True
    reserved[4 * ver + 9][8] = True
    for i in range(9):
        reserved[8][i] = True
        reserved[i][8] = True
    for i in range(size - 8, size):
        reserved[8][i] = True
    for i in range(size - 7, size):
        reserved[i][8] = True

    bits: list[int] = []
    up = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not reserved[r][c]:
                    b = grid[r][c] ^ (1 if qr_utils._mask_match(mask, r, c) else 0)
                    bits.append(b)
        col -= 2
        up = not up

    total_cw = num_blocks * (data_per_block + ecc_len)
    codewords = [sum(bits[i * 8 + j] << (7 - j) for j in range(8)) for i in range(total_cw)]

    data_blocks: list[list[int]] = [[] for _ in range(num_blocks)]
    ecc_blocks: list[list[int]] = [[] for _ in range(num_blocks)]
    idx = 0
    for _ in range(data_per_block):
        for blk in range(num_blocks):
            data_blocks[blk].append(codewords[idx])
            idx += 1
    for _ in range(ecc_len):
        for blk in range(num_blocks):
            ecc_blocks[blk].append(codewords[idx])
            idx += 1

    for blk in range(num_blocks):
        full = data_blocks[blk] + ecc_blocks[blk]
        for root_exp in range(ecc_len):
            x = qr_utils._EXP[root_exp]
            val = 0
            for coef in full:
                val = qr_utils._gf_mul(val, x) ^ coef
            assert val == 0, f"RS syndrome non-zero for v{ver} blk {blk}"

    all_data = [b for blk in data_blocks for b in blk]
    dbits = [(b >> s) & 1 for b in all_data for s in range(7, -1, -1)]
    mode = sum(dbits[j] << (3 - j) for j in range(4))
    assert mode == 4
    n = sum(dbits[4 + j] << (7 - j) for j in range(8))
    out_bytes = bytes(sum(dbits[12 + i * 8 + j] << (7 - j) for j in range(8)) for i in range(n))
    return out_bytes.decode("utf-8")


def test_qr_code_roundtrip() -> None:
    samples = [
        "https://a.co",
        "https://demo-short.lhr.life",
        "https://short-url.trycloudflare.com",
        "https://recommendation-workstation-rice-hoped.trycloudflare.com",
        "https://very-long-subdomain-example-testing-version-five-capacity.trycloudflare.com",
        "https://" + ("a" * 95) + ".trycloudflare.com",
    ]
    for url in samples:
        png = make_qr_png(url)
        decoded = _decode_qr_png(png)
        assert decoded == url, f"Decoded QR mismatch: {decoded!r} != {url!r}"
    try:
        make_qr_png("https://" + ("x" * 140))
        raise AssertionError("Oversized QR URL should fail")
    except ValueError:
        pass
    print("[PASS] 7. QR PNG encoder: ISO/IEC 18004 format bits, RS syndromes, and PNG-to-text roundtrip across V1-V6")


if __name__ == "__main__":
    test_crypto()
    test_auth_moderation_and_protocols()
    test_public_url_parser()
    test_migration_and_busy_port()
    test_qr_code_roundtrip()
    print("ALL TESTS PASSED SUCCESSFULLY.")
