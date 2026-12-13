from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

_INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NetChat Suite — Web Client</title>
<style>
*{box-sizing:border-box;font-family:"Segoe UI",system-ui,-apple-system,sans-serif}
body{margin:0;background:#f1f5f9;color:#0f172a;min-height:100vh}
.hidden{display:none!important}
.center-wrap{display:flex;align-items:center;justify-content:center;min-height:100vh;padding:16px}
.card{background:#fff;border-radius:10px;box-shadow:0 10px 25px rgba(15,23,42,.1);width:100%;max-width:420px;overflow:hidden}
.card-hdr{background:#1e293b;color:#fff;padding:16px 20px}
.card-hdr h2{margin:0 0 4px;font-size:20px}
.card-hdr p{margin:0;color:#94a3b8;font-size:13px}
.card-body{padding:20px}
label{display:block;font-weight:600;font-size:13px;margin:10px 0 4px}
input,select{width:100%;padding:9px 10px;border:1px solid #cbd5e1;border-radius:6px;font-size:14px}
.btn{border:0;border-radius:6px;padding:9px 14px;font-weight:600;cursor:pointer;font-size:14px}
.btn-primary{background:#2563eb;color:#fff;width:100%;margin-top:14px}
.btn-sky{background:#0ea5e9;color:#fff}
.btn-danger{background:#dc2626;color:#fff}
.btn-amber{background:#f59e0b;color:#0f172a}
.btn-indigo{background:#4f46e5;color:#fff}
.btn-slate{background:#475569;color:#fff}
.btn-teal{background:#0f766e;color:#fff}
.btn-sm{padding:6px 10px;font-size:12px}
.status-msg{min-height:18px;font-size:13px;margin-top:10px;color:#475569}
.err{color:#dc2626}
.ok{color:#15803d}
.sep{height:1px;background:#e2e8f0;margin:16px 0}
.row-between{display:flex;align-items:center;justify-content:space-between;gap:10px}
.topbar{background:#1e293b;color:#fff;padding:10px 16px;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px}
.topbar .brand{font-weight:700;color:#38bdf8;font-size:16px}
.badge{display:inline-block;padding:2px 8px;border-radius:12px;font-size:12px;font-weight:700}
.badge-admin{background:#dc2626;color:#fff}
.badge-mod{background:#7c3aed;color:#fff}
.badge-user{background:#0284c7;color:#fff}
.layout{display:grid;grid-template-columns:1fr 300px;gap:12px;padding:12px;max-width:1280px;margin:0 auto}
@media(max-width:840px){.layout{grid-template-columns:1fr}}
.panel{background:#fff;border:1px solid #cbd5e1;border-radius:8px;overflow:hidden;display:flex;flex-direction:column}
.panel-hdr{background:#0f172a;color:#fff;padding:8px 12px;font-weight:700;font-size:13px}
.chat-log{height:430px;overflow-y:auto;padding:12px;font-size:14px;line-height:1.5}
.chat-form{display:flex;gap:8px;padding:10px;border-top:1px solid #e2e8f0;background:#f8fafc}
.chat-form input{flex:1}
.profile-box{background:#eff6ff;padding:12px;border-bottom:1px solid #bfdbfe;font-size:13px;line-height:1.6}
.users-list{list-style:none;margin:0;padding:8px;max-height:320px;overflow-y:auto;font-size:13px}
.users-list li{padding:5px 6px;border-bottom:1px solid #f1f5f9}
.admin-grid{max-width:1280px;margin:0 auto 14px;padding:0 12px;display:grid;grid-template-columns:1fr 1fr;gap:12px}
@media(max-width:900px){.admin-grid{grid-template-columns:1fr}}
.srv-log{background:#090d16;color:#fde047;font-family:Consolas,monospace;font-size:12px;height:210px;overflow-y:auto;padding:10px;white-space:pre-wrap}
.mod-box{padding:10px;font-size:13px}
.mod-controls{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.modal-bg{position:fixed;inset:0;background:rgba(15,23,42,.55);display:flex;align-items:center;justify-content:center;padding:16px;z-index:50}
.msg-sys{color:#475569;font-weight:600}
.msg-join{color:#15803d;font-weight:600}
.msg-leave{color:#dc2626;font-weight:600}
.msg-mod{color:#b45309;font-weight:600}
</style>
</head>
<body>

<div id="loginView" class="center-wrap">
  <div class="card">
    <div class="card-hdr">
      <h2>NetChat Suite Login</h2>
      <p>Sign in as User or Admin from any browser</p>
    </div>
    <div class="card-body">
      <label>Username</label>
      <input id="loginUser" placeholder="Enter username" autocomplete="username">
      <label>Password</label>
      <input id="loginPass" type="password" placeholder="Enter password" autocomplete="current-password">
      <div id="loginStatus" class="status-msg">Enter your credentials and click Login.</div>
      <button class="btn btn-primary" onclick="doLogin()">Login</button>
      <div class="sep"></div>
      <div class="row-between">
        <span style="font-size:13px;color:#334155">Don't have an account?</span>
        <button class="btn btn-sky btn-sm" onclick="openRegModal()">Create New Account</button>
      </div>
    </div>
  </div>
</div>

<div id="regModal" class="modal-bg hidden">
  <div class="card">
    <div class="card-hdr" style="background:#0f172a">
      <h2>Create User Account</h2>
      <p>Register a new account to join the chat</p>
    </div>
    <div class="card-body">
      <label>Username (3-24 chars)</label>
      <input id="regUser" placeholder="letters, numbers, _, ., -">
      <label>Password (min 4 chars)</label>
      <input id="regPass1" type="password">
      <label>Confirm Password</label>
      <input id="regPass2" type="password">
      <div id="regStatus" class="status-msg"></div>
      <div class="row-between" style="margin-top:12px">
        <button class="btn btn-sky" style="flex:1" onclick="doRegister()">Create Account</button>
        <button class="btn btn-slate" onclick="closeRegModal()">Back to Login</button>
      </div>
    </div>
  </div>
</div>

<div id="appView" class="hidden">
  <div class="topbar">
    <div style="display:flex;align-items:center;gap:12px">
      <span class="brand">NetChat Suite Web</span>
      <span id="topIdentity"></span>
    </div>
    <button class="btn btn-danger btn-sm" onclick="doLogout()">Logout</button>
  </div>

  <div class="layout">
    <div class="panel">
      <div class="panel-hdr">💬 Chat Room</div>
      <div id="chatLog" class="chat-log"></div>
      <form class="chat-form" onsubmit="sendChat(event)">
        <input id="chatInput" placeholder="Type a message..." autocomplete="off">
        <button class="btn btn-teal" type="submit">Send</button>
      </form>
    </div>

    <div class="panel">
      <div id="profilePanel" class="hidden">
        <div class="panel-hdr" style="background:#1d4ed8">👤 My Profile</div>
        <div class="profile-box">
          <div><b>Username:</b> <span id="profUser"></span></div>
          <div><b>Role:</b> <span id="profRole"></span></div>
          <div><b>Status:</b> <span id="profStatus">🟢 Active</span></div>
          <div><b>Member Since:</b> <span id="profSince"></span></div>
          <div><b>Session Online:</b> <span id="profUptime">00m 00s</span></div>
        </div>
      </div>
      <div class="panel-hdr" id="onlineHdr">👥 Online Users (0)</div>
      <ul id="usersList" class="users-list"></ul>
    </div>
  </div>

  <div id="staffSection" class="admin-grid hidden">
    <div id="modPanelCard" class="panel">
      <div class="panel-hdr" id="staffPanelHdr">🛡️ Moderation Panel</div>
      <div class="mod-box">
        <div class="row-between">
          <div style="flex:1">
            <label style="margin-top:0">Choose User</label>
            <select id="modTarget"></select>
          </div>
          <div style="width:140px">
            <label style="margin-top:0">Duration</label>
            <select id="modDur">
              <option value="60">1 Minute</option>
              <option value="300" selected>5 Minutes</option>
              <option value="900">15 Minutes</option>
              <option value="3600">60 Minutes</option>
              <option value="315360000">Indefinite</option>
            </select>
          </div>
        </div>
        <div class="mod-controls">
          <button class="btn btn-amber btn-sm" onclick="sendMod('suspend')">⏸ Suspend</button>
          <button class="btn btn-teal btn-sm" onclick="sendMod('unsuspend')">▶ Unsuspend</button>
          <span id="adminOnlyBtns" class="hidden" style="display:inline-flex;flex-wrap:wrap;gap:6px">
            <button class="btn btn-danger btn-sm" onclick="sendMod('ban')">🚫 Ban</button>
            <button class="btn btn-teal btn-sm" onclick="sendMod('unban')">✅ Unban</button>
            <button class="btn btn-indigo btn-sm" onclick="sendMod('mute')">🔇 Mute</button>
            <button class="btn btn-sky btn-sm" onclick="sendMod('unmute')">🔊 Unmute</button>
            <button class="btn btn-indigo btn-sm" onclick="sendMod('set_role','moderator')">⭐ Give Mod</button>
            <button class="btn btn-slate btn-sm" onclick="sendMod('set_role','user')">👤 Remove Mod</button>
          </span>
        </div>
        <div id="modFeedback" class="status-msg"></div>
      </div>
    </div>

    <div id="srvLogCard" class="panel hidden">
      <div class="panel-hdr">📜 Live Server Log (Admin Only)</div>
      <div id="srvLog" class="srv-log"></div>
    </div>
  </div>
</div>

<script>
let sid = "";
let myUser = "";
let myRole = "user";
let myCreatedAt = 0;
let sessionStartedAt = 0;
let onlineUsers = [];
let pollTimer = null;
let uiTimer = null;

function esc(s){
  return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
}
function fmtDur(sec){
  const t = Math.max(0, Math.floor(sec));
  const h = Math.floor(t/3600), m = Math.floor((t%3600)/60), s = t%60;
  const pad = n => String(n).padStart(2,"0");
  return h>0 ? `${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(m)}m ${pad(s)}s`;
}
async function api(path, body){
  const opts = body ? {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)} : {};
  const r = await fetch(path, opts);
  return await r.json();
}
function openRegModal(){
  document.getElementById("regStatus").textContent = "";
  document.getElementById("regUser").value = "";
  document.getElementById("regPass1").value = "";
  document.getElementById("regPass2").value = "";
  document.getElementById("regModal").classList.remove("hidden");
  document.getElementById("regUser").focus();
}
function closeRegModal(){
  document.getElementById("regModal").classList.add("hidden");
}
async function doRegister(){
  const u = document.getElementById("regUser").value.trim();
  const p1 = document.getElementById("regPass1").value;
  const p2 = document.getElementById("regPass2").value;
  const st = document.getElementById("regStatus");
  if(p1 !== p2){ st.className="status-msg err"; st.textContent="Passwords do not match."; return; }
  const res = await api("/api/register",{user:u,password:p1});
  if(!res.ok){ st.className="status-msg err"; st.textContent=res.message; return; }
  closeRegModal();
  document.getElementById("loginUser").value = u;
  document.getElementById("loginPass").value = p1;
  const ls = document.getElementById("loginStatus");
  ls.className = "status-msg ok";
  ls.textContent = res.message + " Click Login to sign in.";
}
async function doLogin(){
  const u = document.getElementById("loginUser").value.trim();
  const p = document.getElementById("loginPass").value;
  const ls = document.getElementById("loginStatus");
  ls.className = "status-msg";
  ls.textContent = "Signing in...";
  const res = await api("/api/login",{user:u,password:p});
  if(!res.ok){ ls.className="status-msg err"; ls.textContent=res.message; return; }
  sid = res.sid;
  myUser = res.user;
  myRole = res.role;
  myCreatedAt = res.created_at || 0;
  sessionStartedAt = Date.now()/1000;
  document.getElementById("chatLog").innerHTML = "";
  document.getElementById("srvLog").textContent = "";
  document.getElementById("loginView").classList.add("hidden");
  document.getElementById("appView").classList.remove("hidden");
  applyRoleView();
  if(pollTimer) clearInterval(pollTimer);
  if(uiTimer) clearInterval(uiTimer);
  await pollServer();
  pollTimer = setInterval(pollServer, 800);
  uiTimer = setInterval(refreshTimers, 1000);
}
async function doLogout(){
  if(sid){ try{ await api("/api/logout",{sid}); }catch(e){} }
  resetToLogin("Logged out. Sign in or create a new account.", false);
}
function resetToLogin(msg, isErr){
  sid = "";
  if(pollTimer){ clearInterval(pollTimer); pollTimer = null; }
  if(uiTimer){ clearInterval(uiTimer); uiTimer = null; }
  document.getElementById("appView").classList.add("hidden");
  document.getElementById("loginView").classList.remove("hidden");
  const ls = document.getElementById("loginStatus");
  ls.className = "status-msg " + (isErr ? "err" : "ok");
  ls.textContent = msg;
}
function applyRoleView(){
  const cls = myRole==="admin" ? "badge-admin" : (myRole==="moderator" ? "badge-mod" : "badge-user");
  document.getElementById("topIdentity").innerHTML = `${esc(myUser)} <span class="badge ${cls}">${esc(myRole.toUpperCase())}</span>`;
  const isAdmin = myRole === "admin";
  const isStaff = isAdmin || myRole === "moderator";
  document.getElementById("profilePanel").classList.toggle("hidden", isAdmin);
  document.getElementById("staffSection").classList.toggle("hidden", !isStaff);
  document.getElementById("srvLogCard").classList.toggle("hidden", !isAdmin);
  document.getElementById("adminOnlyBtns").classList.toggle("hidden", !isAdmin);
  document.getElementById("staffPanelHdr").textContent = isAdmin ? "🛡️ Admin Control Panel" : "🛡️ Moderator Control Panel (Suspend Users)";
  if(isStaff){ loadAccounts(); }
  refreshTimers();
}
function appendChat(html){
  const el = document.getElementById("chatLog");
  const div = document.createElement("div");
  div.innerHTML = html;
  el.appendChild(div);
  el.scrollTop = el.scrollHeight;
}
function refreshTimers(){
  const ul = document.getElementById("usersList");
  ul.innerHTML = "";
  const now = Date.now()/1000;
  let mutedMe = false;
  for(const u of onlineUsers){
    if(u.user.toLowerCase() === myUser.toLowerCase() && u.muted){ mutedMe = true; }
    const li = document.createElement("li");
    const icon = u.muted ? "🔇" : "🟢";
    const me = u.user===myUser ? " (You)" : "";
    const mtag = u.muted ? " [MUTED]" : "";
    li.textContent = `${icon} ${u.user} [${String(u.role||"user").toUpperCase()}]${me}${mtag} — ${fmtDur(now - u.joined_at)}`;
    ul.appendChild(li);
  }
  document.getElementById("onlineHdr").textContent = `👥 Online Users (${onlineUsers.length})`;
  document.getElementById("profUser").textContent = myUser;
  document.getElementById("profRole").textContent = myRole.toUpperCase();
  document.getElementById("profStatus").textContent = mutedMe ? "🔇 Muted (Read-only)" : "🟢 Active";
  document.getElementById("profSince").textContent = myCreatedAt ? new Date(myCreatedAt*1000).toLocaleString() : "—";
  document.getElementById("profUptime").textContent = fmtDur(now - sessionStartedAt);
}
async function loadAccounts(){
  if(!sid) return;
  const res = await api(`/api/accounts?sid=${encodeURIComponent(sid)}`);
  if(!res.ok) return;
  const sel = document.getElementById("modTarget");
  const prev = sel.value;
  sel.innerHTML = "";
  for(const a of res.accounts){
    if(a.role === "admin" || a.username.toLowerCase() === myUser.toLowerCase()) continue;
    const opt = document.createElement("option");
    opt.value = a.username;
    opt.textContent = `${a.username} [${a.role.toUpperCase()}]${a.online ? " (Online)" : ""}`;
    sel.appendChild(opt);
  }
  if(prev) sel.value = prev;
}
async function sendChat(e){
  e.preventDefault();
  const inp = document.getElementById("chatInput");
  const text = inp.value.trim();
  if(!text || !sid) return;
  inp.value = "";
  const res = await api("/api/chat",{sid,text});
  if(!res.ok && res.message){ appendChat(`<span class="msg-mod">${esc(res.message)}</span>`); }
}
async function sendMod(action, newRole="user"){
  const target = document.getElementById("modTarget").value;
  const duration = Number(document.getElementById("modDur").value || 300);
  const fb = document.getElementById("modFeedback");
  if(!target){ fb.className="status-msg err"; fb.textContent="Select a user first."; return; }
  const res = await api("/api/mod",{sid,action,target,duration,new_role:newRole});
  fb.className = "status-msg " + (res.ok ? "ok" : "err");
  fb.textContent = res.message;
  loadAccounts();
}
async function pollServer(){
  if(!sid) return;
  try{
    const res = await api(`/api/poll?sid=${encodeURIComponent(sid)}`);
    if(!res.ok){ resetToLogin(res.message || "Session expired.", true); return; }
    for(const ev of res.events){
      if(ev.type === "presence"){
        onlineUsers = ev.users || [];
        refreshTimers();
      }else if(ev.type === "chat"){
        const r = String(ev.role||"user");
        const rb = r==="admin" ? "[ADMIN] " : (r==="moderator" ? "[MOD] " : "");
        appendChat(`<span style="color:#64748b">[${esc(ev.ts||"")}]</span> <b>${esc(rb)}${esc(ev.sender)}:</b> ${esc(ev.body)}`);
      }else if(ev.type === "system"){
        const cls = ev.event==="join" ? "msg-join" : (ev.event==="leave" ? "msg-leave" : (ev.event==="mod" ? "msg-mod" : "msg-sys"));
        appendChat(`<span class="${cls}">[${esc(ev.ts||"")}] ${esc(ev.text||"")}</span>`);
      }else if(ev.type === "mod_notice"){
        appendChat(`<span class="msg-mod">${esc(ev.text||"")}</span>`);
      }else if(ev.type === "role_updated"){
        myRole = ev.role || "user";
        applyRoleView();
        appendChat(`<span class="msg-mod">🛡️ ${esc(ev.message||"Role updated.")}</span>`);
      }else if(ev.type === "accounts_list"){
        loadAccounts();
      }else if(ev.type === "server_log_history"){
        const box = document.getElementById("srvLog");
        box.textContent = (ev.entries || []).join("\\n") + "\\n";
        box.scrollTop = box.scrollHeight;
      }else if(ev.type === "server_log"){
        const box = document.getElementById("srvLog");
        box.textContent += (ev.entry || "") + "\\n";
        box.scrollTop = box.scrollHeight;
      }else if(ev.type === "kicked"){
        resetToLogin("Disconnected: " + (ev.reason || "Removed by moderation."), true);
        return;
      }
    }
  }catch(e){}
}
document.getElementById("loginPass").addEventListener("keydown", e => { if(e.key==="Enter") doLogin(); });
</script>
</body>
</html>
"""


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

            def _send_json(self, code: int, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)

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
                if parsed.path in ("/", "/index.html"):
                    body = _INDEX_HTML.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)
                    return

                qs = parse_qs(parsed.query)
                sid = qs.get("sid", [""])[0]

                if parsed.path == "/api/poll":
                    self._send_json(200, bridge.chat_server.handle_web_poll(sid))
                elif parsed.path == "/api/accounts":
                    self._send_json(200, bridge.chat_server.handle_web_accounts(sid))
                else:
                    self._send_json(404, {"ok": False, "message": "Not found."})

            def do_POST(self) -> None:
                parsed = urlparse(self.path)
                data = self._read_json()
                ip = self.client_address[0]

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
                    )
                    self._send_json(200, res)
                elif parsed.path == "/api/logout":
                    res = bridge.chat_server.handle_web_logout(str(data.get("sid", "")))
                    self._send_json(200, res)
                elif parsed.path == "/api/chat":
                    res = bridge.chat_server.handle_web_chat(
                        str(data.get("sid", "")),
                        str(data.get("text", "")),
                    )
                    self._send_json(200, res)
                elif parsed.path == "/api/mod":
                    res = bridge.chat_server.handle_web_mod(
                        str(data.get("sid", "")),
                        str(data.get("action", "")),
                        str(data.get("target", "")),
                        float(data.get("duration", 300.0) or 300.0),
                        str(data.get("new_role", "user")),
                    )
                    self._send_json(200, res)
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
