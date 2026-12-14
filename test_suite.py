from __future__ import annotations

import json
import random
import socket
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from crypto_utils import decrypt_message, encrypt_message
from qr_utils import make_qr_png
from server import ChatServer, extract_public_url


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

        c_admin = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
        c_mod = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
        c_reg = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
        c_charlie = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
        c_dave = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
        try:
            initial_accounts = [a["username"] for a in srv.auth.list_accounts()]
            assert initial_accounts == ["admin"], f"Expected only ['admin'], got {initial_accounts}"

            res_m = c_reg.register("mod", "mod123")
            assert res_m["ok"] is True
            res_c = c_reg.register("charlie", "pass123")
            assert res_c["ok"] is True
            res_dup = c_reg.register("Charlie", "pass123")
            assert res_dup["ok"] is False
            res_d = c_reg.register("dave", "dave123")
            assert res_d["ok"] is True

            bad_login = c_charlie.login("charlie", "wrongpass")
            assert bad_login["type"] == "auth_error"

            w_admin = c_admin.login("admin", "admin123")
            admin_hist = c_admin.recv_tcp_until(lambda _a, m: m.get("type") == "server_log_history")
            assert any(m.get("type") == "server_log_history" and len(m.get("entries", [])) > 0 for m in admin_hist)

            w_mod = c_mod.login("mod", "mod123")
            w_charlie = c_charlie.login("charlie", "pass123")
            w_dave = c_dave.login("dave", "dave123")
            assert w_admin["role"] == "admin" and w_admin["created_at"] > 0
            assert w_mod["role"] == "user"
            assert w_charlie["role"] == "user" and w_charlie["created_at"] > 0
            assert w_dave["role"] == "user"

            admin_after_logins = c_admin.drain_tcp(0.25)
            assert any(m.get("type") == "server_log" and "[TCP LOGIN]" in m.get("entry", "") for m in admin_after_logins)
            mod_msgs = c_mod.drain_tcp(0.2)
            charlie_msgs = c_charlie.drain_tcp(0.2)
            dave_msgs = c_dave.drain_tcp(0.2)
            assert not any(m.get("type") in ("server_log", "server_log_history") for m in mod_msgs + charlie_msgs + dave_msgs)

            c_admin.send_tcp({"type": "mod_action", "action": "set_role", "target": "mod", "new_role": "moderator"})
            promote_mod = [m for m in c_admin.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert promote_mod["ok"] is True
            assert any(m.get("role") == "moderator" for m in c_mod.recv_tcp_until(lambda _a, m: m.get("type") == "role_updated"))
            c_charlie.drain_tcp(0.2)
            c_dave.drain_tcp(0.2)

            c_charlie.send_tcp({"type": "mod_action", "action": "suspend", "target": "dave", "duration": 60})
            r_user_mod = c_charlie.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result")[-1]
            assert r_user_mod["ok"] is False

            for forbidden_act, tgt in [("ban", "charlie"), ("mute", "charlie"), ("set_role", "charlie"), ("suspend", "admin")]:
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
            retry_res = c_charlie_retry.login("charlie", "pass123")
            assert retry_res["type"] == "auth_error" and "suspended" in retry_res["message"].lower()
            c_charlie_retry.close()

            c_mod.send_tcp({"type": "mod_action", "action": "unsuspend", "target": "charlie"})
            unsusp_res = [m for m in c_mod.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert unsusp_res["ok"] is True

            c_charlie = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
            w_charlie2 = c_charlie.login("charlie", "pass123")
            assert w_charlie2["type"] == "welcome"
            c_admin.drain_tcp(0.2)
            c_charlie.drain_tcp(0.2)
            c_dave.drain_tcp(0.2)

            c_admin.send_tcp({"type": "mod_action", "action": "mute", "target": "charlie", "duration": 120})
            mute_res = [m for m in c_admin.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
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

            c_admin.send_tcp({"type": "mod_action", "action": "unmute", "target": "charlie"})
            unmute_res = [m for m in c_admin.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert unmute_res["ok"] is True
            c_charlie.drain_tcp(0.2)
            c_dave.drain_tcp(0.2)

            c_dave.send_tcp({"type": "mod_action", "action": "suspend", "target": "charlie", "duration": 60})
            dave_before = [m for m in c_dave.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert dave_before["ok"] is False

            c_admin.send_tcp({"type": "mod_action", "action": "set_role", "target": "dave", "new_role": "moderator"})
            role_res = [m for m in c_admin.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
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
            assert c_charlie.login("charlie", "pass123")["type"] == "welcome"
            c_charlie.drain_tcp(0.2)

            c_admin.send_tcp({"type": "mod_action", "action": "set_role", "target": "dave", "new_role": "user"})
            demote_res = [m for m in c_admin.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert demote_res["ok"] is True
            dave_demote = c_dave.recv_tcp_until(lambda _a, m: m.get("type") == "role_updated")
            assert any(m.get("role") == "user" for m in dave_demote)

            c_dave.send_tcp({"type": "mod_action", "action": "suspend", "target": "charlie", "duration": 60})
            dave_after = [m for m in c_dave.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert dave_after["ok"] is False

            c_admin.send_tcp({"type": "mod_action", "action": "ban", "target": "dave"})
            ban_res = [m for m in c_admin.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert ban_res["ok"] is True
            assert any(m.get("type") == "kicked" for m in c_dave.recv_tcp_until(lambda _a, m: m.get("type") == "kicked"))
            c_dave.close()

            c_dave_banned = DummyClient("127.0.0.1", srv.tcp_port, srv.udp_port)
            ban_login = c_dave_banned.login("dave", "dave123")
            assert ban_login["type"] == "auth_error" and "banned" in ban_login["message"].lower()
            c_dave_banned.close()

            c_admin.send_tcp({"type": "mod_action", "action": "unban", "target": "dave"})
            unban_res = [m for m in c_admin.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert unban_res["ok"] is True
            c_admin.drain_tcp(0.2)
            c_charlie.drain_tcp(0.2)

            for i in range(1, 16):
                body = encrypt_message(f"TCP msg #{i}", "netlab2026")
                c_admin.send_tcp({"type": "chat", "user": "admin", "enc": True, "body": body, "seq": i})

            c_charlie_tcp = c_charlie.recv_tcp_until(
                lambda all_m, _m: sum(1 for x in all_m if x.get("type") == "chat" and x.get("proto") == "TCP") >= 15,
                timeout=3.0,
            )
            assert not any(m.get("type") in ("server_log", "server_log_history") for m in c_charlie_tcp)
            assert sum(1 for x in c_charlie_tcp if x.get("type") == "chat") == 15

            c_admin.send_udp({"type": "chat", "user": "admin", "token": c_admin.udp_token, "enc": False, "body": "UDP zero loss", "seq": 100, "drop_rate": 0})
            udp_zero = c_charlie.drain_udp(0.4)
            assert any(m.get("type") == "chat" and m.get("proto") == "UDP" and m.get("body") == "UDP zero loss" for m in udp_zero)
            c_admin.drain_udp(0.2)

            total_udp = 40
            for i in range(1, total_udp + 1):
                c_admin.send_udp({"type": "chat", "user": "admin", "token": c_admin.udp_token, "enc": True, "body": encrypt_message(f"U{i}", "netlab2026"), "seq": i, "drop_rate": 50})
                time.sleep(0.005)

            c_charlie_udp_msgs = [m for m in c_charlie.drain_udp(0.8) if m.get("type") == "chat"]
            c_admin_drops = [m for m in c_admin.drain_udp(0.8) if m.get("type") == "udp_dropped"]
            delivered = len(c_charlie_udp_msgs)
            dropped = len(c_admin_drops)
            assert 0 < delivered < total_udp
            assert delivered + dropped == total_udp

            print(
                f"[PASS] 2. Auth, RBAC (Admin ban/mute/suspend/role + Moderator suspend-only), "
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

            wreg = http_post("/api/register", {"user": "webuser", "password": "web123"})
            assert wreg["ok"] is True

            wlogin = http_post("/api/login", {"user": "webuser", "password": "web123"})
            assert wlogin["ok"] is True and wlogin["sid"]
            wsid = wlogin["sid"]
            c_admin.drain_tcp(0.2)

            u_urls_code, _, _ = http_get_raw(f"/api/urls?sid={wsid}")
            assert u_urls_code == 403
            u_pub_code, _ = http_post_raw("/api/public-url", {"sid": wsid})
            assert u_pub_code == 403
            u_burst_code, _ = http_post_raw("/api/burst", {"sid": wsid, "mode": "tcp", "loss": 0})
            assert u_burst_code == 403

            wchat = http_post("/api/chat", {"sid": wsid, "text": "Hello from browser!"})
            assert wchat["ok"] is True
            admin_got_web = c_admin.recv_tcp_until(
                lambda _a, m: m.get("type") == "chat" and m.get("sender") == "webuser"
            )
            web_chat_pkt = [m for m in admin_got_web if m.get("type") == "chat" and m.get("sender") == "webuser"][-1]
            ok_dec, plain_dec = decrypt_message(web_chat_pkt["body"], "netlab2026")
            assert ok_dec and plain_dec == "Hello from browser!"

            c_admin.send_tcp(
                {"type": "chat", "user": "admin", "enc": True, "body": encrypt_message("Hi webuser!", "netlab2026"), "seq": 500}
            )
            all_poll_events = []
            deadline_poll = time.time() + 1.5
            while time.time() < deadline_poll:
                _, poll_raw = http_get(f"/api/poll?sid={wsid}")
                poll_data = json.loads(poll_raw)
                assert poll_data["ok"] is True
                all_poll_events.extend(poll_data["events"])
                if any(ev.get("type") == "chat" and ev.get("sender") == "admin" and ev.get("body") == "Hi webuser!" for ev in all_poll_events):
                    break
                time.sleep(0.05)
            assert any(
                ev.get("type") == "chat" and ev.get("sender") == "admin" and ev.get("body") == "Hi webuser!"
                for ev in all_poll_events
            )
            assert not any(ev.get("type") == "wire" for ev in all_poll_events)

            bad_pw_code, bad_pw_res = http_post_raw(
                "/api/password", {"sid": wsid, "current_password": "wrong", "new_password": "web456"}
            )
            assert bad_pw_code == 400 and bad_pw_res["ok"] is False
            good_pw_code, good_pw_res = http_post_raw(
                "/api/password", {"sid": wsid, "current_password": "web123", "new_password": "web456"}
            )
            assert good_pw_code == 200 and good_pw_res["ok"] is True
            assert http_post("/api/logout", {"sid": wsid})["ok"] is True
            old_sess_code, _sh, old_sess_raw = http_get_raw(f"/api/session?sid={wsid}")
            assert old_sess_code == 401 and json.loads(old_sess_raw)["ok"] is False
            assert http_post("/api/login", {"user": "webuser", "password": "web123"})["ok"] is False
            relogin_code, relogin_hdrs, relogin = http_post_full("/api/login", {"user": "webuser", "password": "web456"})
            assert relogin_code == 200 and relogin["ok"] is True
            wsid = relogin["sid"]
            set_cookie_val = relogin_hdrs.get("Set-Cookie", "")
            assert f"netchat_sid={wsid}" in set_cookie_val

            cookie_code, _ch, cookie_raw = http_get_raw("/api/session", headers={"Cookie": f"netchat_sid={wsid}"})
            cookie_sess = json.loads(cookie_raw)
            assert cookie_code == 200 and cookie_sess["ok"] is True and cookie_sess["user"] == "webuser"

            cookie_rooms_code, _crh, cookie_rooms_raw = http_get_raw("/api/rooms", headers={"Cookie": f"netchat_sid={wsid}"})
            assert cookie_rooms_code == 200 and json.loads(cookie_rooms_raw)["ok"] is True
            cookie_chat_code, cookie_chat_res = http_post_raw("/api/chat", {"text": "Cookie auth chat", "room": "lab"}, headers={"Cookie": f"netchat_sid={wsid}"})
            assert cookie_chat_code == 200 and cookie_chat_res["ok"] is True
            bad_dur_code, bad_dur_res = http_post_raw("/api/mod", {"sid": wsid, "action": "suspend", "target": "admin", "duration": "not_a_number"})
            assert bad_dur_code == 200 and bad_dur_res["ok"] is False

            wlogin_mobile = http_post("/api/login", {"user": "webuser", "password": "web456"})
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

            c_admin.close()
            w_admin_web = http_post("/api/login", {"user": "admin", "password": "admin123"})
            assert w_admin_web["ok"] is True and w_admin_web["role"] == "admin"
            asid = w_admin_web["sid"]

            sess_a_code, _sah, sess_a_raw = http_get_raw(f"/api/session?sid={asid}")
            sess_a = json.loads(sess_a_raw)
            assert sess_a_code == 200 and sess_a["ok"] is True and sess_a["user"] == "admin"
            assert sess_a["role"] == "admin" and len(sess_a["log_history"]) > 0

            urls_code, _, urls_raw = http_get_raw(f"/api/urls?sid={asid}")
            urls_json = json.loads(urls_raw)
            assert urls_code == 200 and urls_json["ok"] is True and urls_json["tcp_port"] == srv.tcp_port

            assert http_get_raw(f"/api/urls?sid={wsid}")[0] == 403
            assert http_post_raw("/api/public-url", {"sid": wsid})[0] == 403
            assert http_get_raw(f"/api/public-qr?sid={wsid}")[0] == 400
            assert make_qr_png("https://demo123.lhr.life").startswith(b"\x89PNG")
            srv.public_url = "https://demo123.lhr.life"
            try:
                for qsid in (wsid, asid):
                    with urllib.request.urlopen(base_url + f"/api/public-qr?sid={qsid}", timeout=3.0) as qr_resp:
                        qr_bytes = qr_resp.read()
                        assert qr_resp.status == 200
                        assert "image/png" in qr_resp.headers.get("Content-Type", "")
                        assert qr_bytes.startswith(b"\x89PNG") and len(qr_bytes) > 100
            finally:
                srv.public_url = ""

            remote_host_code, remote_host_res = http_post_raw(
                "/api/host-login", {}, headers={"X-Forwarded-For": "203.0.113.10"}
            )
            assert remote_host_code == 403 and remote_host_res["ok"] is False
            remote_admin_res = http_post_full(
                "/api/login",
                {"user": "admin", "password": "admin123"},
                headers={"X-Forwarded-For": "203.0.113.10"},
            )[2]
            assert remote_admin_res["ok"] is False and "host pc" in remote_admin_res["message"].lower()
            remote_user_res = http_post_full(
                "/api/login",
                {"user": "webuser", "password": "web456"},
                headers={"X-Forwarded-For": "203.0.113.10"},
            )[2]
            assert remote_user_res["ok"] is True

            host_code, host_hdrs, host_res = http_post_full("/api/host-login", {})
            assert host_code == 200 and host_res["ok"] is True and host_res["role"] == "admin"
            assert f"netchat_sid={host_res['sid']}" in host_hdrs.get("Set-Cookie", "")

            admin_pw_code, admin_pw_res = http_post_raw(
                "/api/password", {"sid": asid, "current_password": "admin123", "new_password": "newadmin99"}
            )
            assert admin_pw_code == 200 and admin_pw_res["ok"] is True
            assert srv.auth.uses_default_admin_password() is False

            tcp_b_code, tcp_b_res = http_post_raw("/api/burst", {"sid": asid, "mode": "tcp", "loss": 50})
            assert tcp_b_code == 200 and tcp_b_res["results"] == [True, True, True, True, True]
            assert tcp_b_res["delivered"] == 5 and tcp_b_res["lost"] == 0

            udp_b_code, udp_b_res = http_post_raw("/api/burst", {"sid": asid, "mode": "udp", "loss": 80})
            assert udp_b_code == 200 and len(udp_b_res["results"]) == 5 and udp_b_res["simulation"] is True

            http_post("/api/chat", {"sid": wsid, "text": "Wire check msg"})
            _, admin_poll_raw = http_get(f"/api/poll?sid={asid}")
            admin_poll = json.loads(admin_poll_raw)
            assert any(
                ev.get("type") == "wire" and str(ev.get("payload", "")).startswith("ENC$")
                for ev in admin_poll["events"]
            )
            _, user_poll_raw = http_get(f"/api/poll?sid={wsid}")
            assert not any(ev.get("type") == "wire" for ev in json.loads(user_poll_raw)["events"])

            assert http_post("/api/register", {"user": "user2", "password": "u2pass"})["ok"] is True
            assert http_post("/api/register", {"user": "user3", "password": "u3pass"})["ok"] is True
            sid2 = http_post("/api/login", {"user": "user2", "password": "u2pass"})["sid"]
            sid3 = http_post("/api/login", {"user": "user3", "password": "u3pass"})["sid"]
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
            assert http_post_raw("/api/chat/delete", {"sid": asid, "room": "lab", "msg_id": wu_lab_mids[0]})[0] == 200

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
            lab_clear_res = http_post_raw("/api/room/delete", {"sid": asid, "room": "lab"})
            assert lab_clear_res[0] == 200 and lab_clear_res[1]["removed"] is False
            assert json.loads(http_get_raw(f"/api/room/messages?sid={wsid}&room=lab")[2])["messages"] == []
            assert http_post_raw("/api/chat", {"sid": asid, "text": "Post-clear lab message", "room": "lab"})[0] == 200

            assert http_post("/api/mod", {"sid": asid, "action": "mute", "target": "webuser", "duration": 60})["ok"] is True
            assert http_post_raw("/api/chat", {"sid": wsid, "text": "Muted DM", "room": dm_id})[0] == 403
            assert http_post_raw("/api/chat", {"sid": wsid, "text": "Muted Group", "room": gid})[0] == 403
            assert http_post("/api/mod", {"sid": asid, "action": "unmute", "target": "webuser"})["ok"] is True

            assert http_post("/api/register", {"user": "temp_kick", "password": "tkpass"})["ok"] is True
            sid_tk = http_post("/api/login", {"user": "temp_kick", "password": "tkpass"})["sid"]
            assert http_post_raw("/api/chat", {"sid": sid_tk, "text": "Temp hi", "room": "dm:temp_kick:user2"})[0] == 200
            assert http_post("/api/mod", {"sid": asid, "action": "kick", "target": "temp_kick"})["ok"] is True
            kicked_tk_ev = json.loads(http_get(f"/api/poll?sid={sid_tk}")[1])["events"]
            assert any(ev.get("type") == "kicked" for ev in kicked_tk_ev)
            assert http_post("/api/login", {"user": "temp_kick", "password": "tkpass"})["ok"] is False
            assert not any(a["username"] == "temp_kick" for a in json.loads(http_get(f"/api/accounts?sid={asid}")[1])["accounts"])
            assert not any(r["id"] == "dm:temp_kick:user2" for r in json.loads(http_get(f"/api/rooms?sid={sid2}")[1])["rooms"])
            assert http_post("/api/register", {"user": "temp_kick", "password": "tkpass"})["ok"] is True

            c_mod.send_tcp({"type": "mod_action", "action": "kick", "target": "admin"})
            mod_kick_admin = [m for m in c_mod.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert mod_kick_admin["ok"] is False

            c_mod.send_tcp({"type": "mod_action", "action": "kick", "target": "temp_kick"})
            mod_kick_tk = [m for m in c_mod.recv_tcp_until(lambda _a, m: m.get("type") == "mod_result") if m.get("type") == "mod_result"][-1]
            assert mod_kick_tk["ok"] is True
            assert http_post("/api/login", {"user": "temp_kick", "password": "tkpass"})["ok"] is False
            assert not any(a["username"] == "temp_kick" for a in json.loads(http_get(f"/api/accounts?sid={asid}")[1])["accounts"])

            ban_web_res = http_post("/api/mod", {"sid": asid, "action": "ban", "target": "webuser"})
            assert ban_web_res["ok"] is True

            rooms_u2_after_ban = json.loads(http_get(f"/api/rooms?sid={sid2}")[1])
            assert not any(u["username"] == "webuser" for u in rooms_u2_after_ban["users"])
            assert not any(r["id"] == dm_id for r in rooms_u2_after_ban["rooms"])
            assert http_get_raw(f"/api/room/messages?sid={sid2}&room={dm_id}")[0] == 403
            admin_accts_after_ban = json.loads(http_get(f"/api/accounts?sid={asid}")[1])["accounts"]
            assert any(a["username"] == "webuser" and a["banned"] is True for a in admin_accts_after_ban)

            _, poll_after_ban_raw = http_get(f"/api/poll?sid={wsid}")
            poll_after_ban = json.loads(poll_after_ban_raw)
            assert any(ev.get("type") == "kicked" for ev in poll_after_ban["events"])

            _, poll_mobile_ban_raw = http_get(f"/api/poll?sid={wsid_mobile}")
            poll_mobile_ban = json.loads(poll_mobile_ban_raw)
            assert any(ev.get("type") == "kicked" for ev in poll_mobile_ban["events"])

            wlogin_blocked = http_post("/api/login", {"user": "webuser", "password": "web456"})
            assert wlogin_blocked["ok"] is False and "banned" in wlogin_blocked["message"].lower()

            print("[PASS] 3. Web UI & Console APIs: static allowlist, URLs/RBAC, password change, burst sim, admin wire events, and live ban kick")
        finally:
            for cl in (c_admin, c_mod, c_reg, c_charlie, c_dave):
                cl.close()
            srv.stop()

        srv2 = ChatServer(host="127.0.0.1", tcp_port=0, udp_port=0, http_port=0, db_path=db_file)
        srv2.start()
        try:
            b2 = f"http://127.0.0.1:{srv2.http_port}"
            with urllib.request.urlopen(b2 + f"/api/session?sid={asid}", timeout=3.0) as resp2:
                r2_data = json.loads(resp2.read().decode("utf-8"))
                assert resp2.status == 200 and r2_data["ok"] is True and r2_data["user"] == "admin"
            try:
                urllib.request.urlopen(b2 + f"/api/session?sid={wsid}", timeout=3.0)
                raise AssertionError("Banned session should not survive restart")
            except urllib.error.HTTPError as err2:
                assert err2.code == 401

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
    assert (
        extract_public_url('{"type":"run.localhost.tunnel.registered","data":{"address":"2b40a187e75435.app.lhr.life"}}')
        == "https://2b40a187e75435.app.lhr.life"
    )
    assert extract_public_url("tunneled with tls termination, https://abc123.lhr.life") == "https://abc123.lhr.life"
    print("[PASS] 5. Public tunnel URL parser: ignores localhost.run banner and extracts .lhr.life")


if __name__ == "__main__":
    test_crypto()
    test_auth_moderation_and_protocols()
    test_public_url_parser()
    print("ALL TESTS PASSED SUCCESSFULLY.")
