(function () {
  "use strict";

  const state = {
    isRegister: false,
    sid: "",
    user: "",
    role: "user",
    createdAt: 0,
    sessionStartedAt: 0,
    activeView: "chat",
    activeRoom: "lab",
    protoMode: "tcp",
    onlineUsers: [],
    accounts: [],
    allUsers: [],
    dms: [],
    groups: [],
    unread: {},
    selectedPerson: "",
    pendingBanTarget: "",
    pollTimer: null,
    uiTimer: null,
    serverOffset: 0,
    burstRun: 0,
    publicUrlActive: false,
    logLines: 0
  };

  const STORE_SID = "netchat.sid";
  const STORE_ROOM = "netchat.room";
  const STORE_VIEW = "netchat.view";

  function storageGet(store, key) {
    try {
      return store.getItem(key) || "";
    } catch (_e) {
      return "";
    }
  }

  function storageSet(store, key, val) {
    try {
      store.setItem(key, val);
    } catch (_e) {}
  }

  function storageRemove(store, key) {
    try {
      store.removeItem(key);
    } catch (_e) {}
  }

  function saveStoredSession(sid, room, view) {
    const r = room || "lab";
    const v = view || "chat";
    storageSet(window.sessionStorage, STORE_SID, sid);
    storageSet(window.sessionStorage, STORE_ROOM, r);
    storageSet(window.sessionStorage, STORE_VIEW, v);
    storageSet(window.localStorage, STORE_SID, sid);
    storageSet(window.localStorage, STORE_ROOM, r);
    storageSet(window.localStorage, STORE_VIEW, v);
  }

  function saveStoredNav(room, view) {
    if (!state.sid) return;
    const r = room || "lab";
    const v = view || "chat";
    storageSet(window.sessionStorage, STORE_ROOM, r);
    storageSet(window.sessionStorage, STORE_VIEW, v);
    if (storageGet(window.localStorage, STORE_SID) === state.sid) {
      storageSet(window.localStorage, STORE_ROOM, r);
      storageSet(window.localStorage, STORE_VIEW, v);
    }
  }

  function loadStoredSession() {
    const ssSid = storageGet(window.sessionStorage, STORE_SID);
    if (ssSid) {
      return {
        sid: ssSid,
        room: storageGet(window.sessionStorage, STORE_ROOM) || "lab",
        view: storageGet(window.sessionStorage, STORE_VIEW) || "chat"
      };
    }
    const lsSid = storageGet(window.localStorage, STORE_SID);
    return {
      sid: lsSid,
      room: storageGet(window.localStorage, STORE_ROOM) || "lab",
      view: storageGet(window.localStorage, STORE_VIEW) || "chat"
    };
  }

  function clearStoredSession(targetSid) {
    storageRemove(window.sessionStorage, STORE_SID);
    storageRemove(window.sessionStorage, STORE_ROOM);
    storageRemove(window.sessionStorage, STORE_VIEW);
    const lsSid = storageGet(window.localStorage, STORE_SID);
    if (!targetSid || !lsSid || lsSid === targetSid) {
      storageRemove(window.localStorage, STORE_SID);
      storageRemove(window.localStorage, STORE_ROOM);
      storageRemove(window.localStorage, STORE_VIEW);
    }
  }

  const el = {
    authScreen: document.getElementById("authScreen"),
    appShell: document.getElementById("appShell"),
    authSeg: document.getElementById("authSeg"),
    tabSignIn: document.getElementById("tabSignIn"),
    tabRegister: document.getElementById("tabRegister"),
    authForm: document.getElementById("authForm"),
    authUser: document.getElementById("authUser"),
    authPass: document.getElementById("authPass"),
    authConfirm: document.getElementById("authConfirm"),
    authStatus: document.getElementById("authStatus"),
    authSubmit: document.getElementById("authSubmit"),

    adminNav: document.getElementById("adminNav"),
    navBrand: document.getElementById("navBrand"),
    navIdentity: document.getElementById("navIdentity"),
    viewSeg: document.getElementById("viewSeg"),
    tabChatView: document.getElementById("tabChatView"),
    tabConsoleView: document.getElementById("tabConsoleView"),
    adminLogoutBtn: document.getElementById("adminLogoutBtn"),

    chatView: document.getElementById("chatView"),
    consoleView: document.getElementById("consoleView"),

    myAvatar: document.getElementById("myAvatar"),
    myName: document.getElementById("myName"),
    myMeta: document.getElementById("myMeta"),
    myStatusLine: document.getElementById("myStatusLine"),
    mySinceLine: document.getElementById("mySinceLine"),
    onlineList: document.getElementById("onlineList"),

    toggleGroupFormBtn: document.getElementById("toggleGroupFormBtn"),
    createGroupForm: document.getElementById("createGroupForm"),
    groupNameInput: document.getElementById("groupNameInput"),
    groupMemberChips: document.getElementById("groupMemberChips"),
    groupCreateStatus: document.getElementById("groupCreateStatus"),
    cancelGroupBtn: document.getElementById("cancelGroupBtn"),
    roomsList: document.getElementById("roomsList"),
    dmUsersList: document.getElementById("dmUsersList"),

    modPanel: document.getElementById("modPanel"),
    modUserSelect: document.getElementById("modUserSelect"),
    modDurSelect: document.getElementById("modDurSelect"),
    modSuspendBtn: document.getElementById("modSuspendBtn"),
    modUnsuspendBtn: document.getElementById("modUnsuspendBtn"),
    modStatus: document.getElementById("modStatus"),
    chatLogoutBtn: document.getElementById("chatLogoutBtn"),

    roomTitle: document.getElementById("roomTitle"),
    roomSubtitle: document.getElementById("roomSubtitle"),
    groupActionsBar: document.getElementById("groupActionsBar"),
    groupAddSelect: document.getElementById("groupAddSelect"),
    groupAddBtn: document.getElementById("groupAddBtn"),
    groupLeaveBtn: document.getElementById("groupLeaveBtn"),
    groupActionStatus: document.getElementById("groupActionStatus"),

    connBadge: document.getElementById("connBadge"),
    msgList: document.getElementById("msgList"),
    mutedBanner: document.getElementById("mutedBanner"),
    chatForm: document.getElementById("chatForm"),
    chatInput: document.getElementById("chatInput"),
    sendBtn: document.getElementById("sendBtn"),

    consolePorts: document.getElementById("consolePorts"),
    consoleUrlText: document.getElementById("consoleUrlText"),
    copyUrlBtn: document.getElementById("copyUrlBtn"),
    publicUrlBtn: document.getElementById("publicUrlBtn"),
    urlStatus: document.getElementById("urlStatus"),

    protoSeg: document.getElementById("protoSeg"),
    tabTcpMode: document.getElementById("tabTcpMode"),
    tabUdpMode: document.getElementById("tabUdpMode"),
    lossSlider: document.getElementById("lossSlider"),
    lossValue: document.getElementById("lossValue"),
    laneTrack: document.getElementById("laneTrack"),
    burstResult: document.getElementById("burstResult"),
    burstBtn: document.getElementById("burstBtn"),

    wirePayload: document.getElementById("wirePayload"),
    liveLogBox: document.getElementById("liveLogBox"),

    pwForm: document.getElementById("pwForm"),
    pwCurrent: document.getElementById("pwCurrent"),
    pwNew: document.getElementById("pwNew"),
    pwConfirm: document.getElementById("pwConfirm"),
    pwStatus: document.getElementById("pwStatus"),

    peopleList: document.getElementById("peopleList"),
    consoleActionsWrap: document.getElementById("consoleActionsWrap"),
    selectedPersonTitle: document.getElementById("selectedPersonTitle"),
    adminDurSelect: document.getElementById("adminDurSelect"),
    actSuspendBtn: document.getElementById("actSuspendBtn"),
    actMuteBtn: document.getElementById("actMuteBtn"),
    actRoleBtn: document.getElementById("actRoleBtn"),
    actBanBtn: document.getElementById("actBanBtn"),
    banConfirmBox: document.getElementById("banConfirmBox"),
    banConfirmText: document.getElementById("banConfirmText"),
    confirmBanYes: document.getElementById("confirmBanYes"),
    confirmBanNo: document.getElementById("confirmBanNo"),
    adminActionStatus: document.getElementById("adminActionStatus")
  };

  function fmtDur(sec) {
    const t = Math.max(0, Math.floor(sec));
    const h = Math.floor(t / 3600);
    const m = Math.floor((t % 3600) / 60);
    const s = t % 60;
    const pad = (n) => String(n).padStart(2, "0");
    return h > 0 ? `${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(m)}m ${pad(s)}s`;
  }

  function roleLabel(role) {
    if (role === "admin") return "Admin";
    if (role === "moderator") return "Moderator";
    return "Member";
  }

  function dmRoomFor(peer) {
    const pair = [state.user.trim().toLowerCase(), peer.trim().toLowerCase()].sort();
    return `dm:${pair[0]}:${pair[1]}`;
  }

  function setStatus(node, msg, kind) {
    node.textContent = msg;
    node.className = kind === "ok" ? "ok-text" : (kind === "err" ? "err-text" : "muted");
  }

  async function api(path, body) {
    const opts = body
      ? {
          method: "POST",
          credentials: "same-origin",
          cache: "no-store",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body)
        }
      : {
          credentials: "same-origin",
          cache: "no-store"
        };
    const resp = await fetch(path, opts);
    const data = await resp.json();
    data._httpStatus = resp.status;
    return data;
  }

  function setAuthMode(reg) {
    state.isRegister = reg;
    el.authSeg.classList.toggle("is-second", reg);
    el.tabSignIn.setAttribute("aria-selected", String(!reg));
    el.tabRegister.setAttribute("aria-selected", String(reg));
    el.authConfirm.classList.toggle("hidden", !reg);
    el.authConfirm.required = reg;
    el.authPass.autocomplete = reg ? "new-password" : "current-password";
    el.authSubmit.textContent = reg ? "Create account" : "Sign in";
    setStatus(el.authStatus, "", "muted");
  }

  function isNearBottom(node) {
    return node.scrollHeight - node.scrollTop - node.clientHeight < 60;
  }

  function clearMessagesPane() {
    el.msgList.textContent = "";
    const spacer = document.createElement("div");
    spacer.className = "msg-spacer";
    el.msgList.appendChild(spacer);
  }

  function appendChatBubble(sender, role, text, mine, animate) {
    const stick = isNearBottom(el.msgList);
    const item = document.createElement("div");
    item.className = "msg-item " + (mine ? "mine" : "other") + (animate ? " in" : "");

    const who = document.createElement("div");
    who.className = "msg-who";
    who.textContent = mine ? "You" : (role && role !== "user" ? `${sender}, ${role}` : sender);

    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";
    bubble.textContent = text;

    item.appendChild(who);
    item.appendChild(bubble);
    el.msgList.appendChild(item);

    while (el.msgList.children.length > 501) {
      el.msgList.removeChild(el.msgList.children[1]);
    }
    if (stick || mine) {
      el.msgList.scrollTop = el.msgList.scrollHeight;
    }
  }

  function appendSystemPill(text, isWarn, animate) {
    const stick = isNearBottom(el.msgList);
    const pill = document.createElement("div");
    pill.className = "sys-pill" + (animate ? " in" : "") + (isWarn ? " warn" : "");
    pill.textContent = text;
    el.msgList.appendChild(pill);
    while (el.msgList.children.length > 501) {
      el.msgList.removeChild(el.msgList.children[1]);
    }
    if (stick) {
      el.msgList.scrollTop = el.msgList.scrollHeight;
    }
  }

  function appendLogLine(line) {
    if (!line) return;
    const stick = isNearBottom(el.liveLogBox);
    const div = document.createElement("div");
    div.className = "log-line";
    div.textContent = line;
    el.liveLogBox.appendChild(div);
    state.logLines += 1;
    while (el.liveLogBox.children.length > 250) {
      el.liveLogBox.removeChild(el.liveLogBox.firstChild);
    }
    if (stick) {
      el.liveLogBox.scrollTop = el.liveLogBox.scrollHeight;
    }
  }

  function buildPersonRow(key, avatarText, titleText, subText, selectable, isSelected, unreadCount) {
    const row = document.createElement("div");
    row.className = "person-row" + (selectable ? " selectable" : "") + (isSelected ? " selected" : "");
    row.dataset.user = key;

    const av = document.createElement("span");
    av.className = "av";
    av.textContent = avatarText.slice(0, 1).toUpperCase();

    const meta = document.createElement("div");
    meta.className = "person-meta";

    const nameDiv = document.createElement("div");
    nameDiv.className = "person-name";
    nameDiv.textContent = titleText;

    const subDiv = document.createElement("div");
    subDiv.className = "muted";
    subDiv.textContent = subText;

    meta.appendChild(nameDiv);
    meta.appendChild(subDiv);
    row.appendChild(av);
    row.appendChild(meta);

    const badge = document.createElement("span");
    badge.className = "unread-badge" + (unreadCount > 0 ? "" : " hidden");
    badge.textContent = String(unreadCount || 0);
    row.appendChild(badge);
    return row;
  }

  function updateRow(row, titleText, subText, isSelected, unreadCount) {
    row.classList.toggle("selected", Boolean(isSelected));
    row.querySelector(".person-name").textContent = titleText;
    row.querySelector(".muted").textContent = subText;
    const badge = row.querySelector(".unread-badge");
    if (badge) {
      badge.textContent = String(unreadCount || 0);
      badge.classList.toggle("hidden", !(unreadCount > 0));
    }
  }

  function renderRoomsAndDms() {
    const existingRooms = new Map();
    for (const child of Array.from(el.roomsList.children)) {
      if (child.dataset && child.dataset.room) {
        existingRooms.set(child.dataset.room, child);
      }
    }

    const desiredRooms = [
      { id: "lab", avatar: "L", title: "Lab room", sub: "Public channel" }
    ];
    for (const g of state.groups) {
      desiredRooms.push({
        id: g.id,
        avatar: g.name,
        title: g.name,
        sub: `${g.member_count} members`
      });
    }

    const validRoomIds = new Set();
    for (const r of desiredRooms) {
      validRoomIds.add(r.id);
      const isSel = state.activeRoom === r.id;
      const unread = state.unread[r.id] || 0;
      let row = existingRooms.get(r.id);
      if (!row) {
        row = buildPersonRow(r.id, r.avatar, r.title, r.sub, true, isSel, unread);
        row.dataset.room = r.id;
        row.addEventListener("click", () => switchRoom(r.id));
        el.roomsList.appendChild(row);
      } else {
        updateRow(row, r.title, r.sub, isSel, unread);
      }
    }
    for (const [rid, node] of existingRooms.entries()) {
      if (!validRoomIds.has(rid)) {
        node.remove();
      }
    }

    const existingDms = new Map();
    for (const child of Array.from(el.dmUsersList.children)) {
      if (child.dataset && child.dataset.room) {
        existingDms.set(child.dataset.room, child);
      }
    }

    const validDmIds = new Set();
    for (const u of state.allUsers) {
      const rid = dmRoomFor(u.username);
      validDmIds.add(rid);
      const isSel = state.activeRoom === rid;
      const unread = state.unread[rid] || 0;
      const subText = `${roleLabel(u.role)} · ${u.online ? "online" : "offline"}`;
      let row = existingDms.get(rid);
      if (!row) {
        row = buildPersonRow(rid, u.username, u.username, subText, true, isSel, unread);
        row.dataset.room = rid;
        row.addEventListener("click", () => switchRoom(rid));
        el.dmUsersList.appendChild(row);
      } else {
        updateRow(row, u.username, subText, isSel, unread);
      }
    }
    for (const [rid, node] of existingDms.entries()) {
      if (!validDmIds.has(rid)) {
        node.remove();
      }
    }

    renderRoomHeader();
    renderGroupMemberChips();
  }

  function renderRoomHeader() {
    const rid = state.activeRoom;
    el.groupActionsBar.classList.add("hidden");
    setStatus(el.groupActionStatus, "", "muted");

    if (rid === "lab") {
      el.roomTitle.textContent = "Lab room";
      el.roomSubtitle.textContent = "Public network room";
      el.chatInput.placeholder = "Message Lab room";
      return;
    }

    if (rid.startsWith("dm:")) {
      const parts = rid.split(":");
      const peerKey = parts[1] === state.user.toLowerCase() ? parts[2] : parts[1];
      const found = state.allUsers.find((u) => u.username.toLowerCase() === peerKey);
      const peerName = found ? found.username : peerKey;
      const peerStatus = found && found.online ? "online" : "offline";
      el.roomTitle.textContent = peerName;
      el.roomSubtitle.textContent = `Private direct message · ${peerStatus}`;
      el.chatInput.placeholder = `Message ${peerName} privately`;
      return;
    }

    if (rid.startsWith("grp:")) {
      const grp = state.groups.find((g) => g.id === rid);
      if (!grp) {
        switchRoom("lab");
        return;
      }
      el.roomTitle.textContent = grp.name;
      el.roomSubtitle.textContent = `Group · ${grp.members.join(", ")}`;
      el.chatInput.placeholder = `Message ${grp.name}`;
      el.groupActionsBar.classList.remove("hidden");

      const nonMembers = state.allUsers.filter(
        (u) => !grp.members.some((m) => m.toLowerCase() === u.username.toLowerCase())
      );
      el.groupAddSelect.textContent = "";
      if (!nonMembers.length) {
        const opt = document.createElement("option");
        opt.value = "";
        opt.textContent = "All users are in this group";
        el.groupAddSelect.appendChild(opt);
        el.groupAddBtn.disabled = true;
      } else {
        el.groupAddBtn.disabled = false;
        for (const nm of nonMembers) {
          const opt = document.createElement("option");
          opt.value = nm.username;
          opt.textContent = nm.online ? `${nm.username} (online)` : nm.username;
          el.groupAddSelect.appendChild(opt);
        }
      }
    }
  }

  function renderGroupMemberChips() {
    if (el.createGroupForm.classList.contains("hidden")) return;
    const prevChecked = new Set(
      Array.from(el.groupMemberChips.querySelectorAll("input:checked")).map((i) => i.value)
    );
    el.groupMemberChips.textContent = "";
    for (const u of state.allUsers) {
      const lbl = document.createElement("label");
      lbl.className = "member-chip";
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.value = u.username;
      cb.checked = prevChecked.has(u.username);
      const span = document.createElement("span");
      span.textContent = u.online ? `${u.username} (online)` : u.username;
      lbl.appendChild(cb);
      lbl.appendChild(span);
      el.groupMemberChips.appendChild(lbl);
    }
  }

  async function switchRoom(roomId) {
    state.activeRoom = roomId;
    state.unread[roomId] = 0;
    if (state.sid) {
      saveStoredNav(state.activeRoom, state.activeView);
    }
    renderRoomsAndDms();
    clearMessagesPane();
    if (!state.sid) return false;
    const res = await api(`/api/room/messages?sid=${encodeURIComponent(state.sid)}&room=${encodeURIComponent(roomId)}`);
    if (!res.ok) {
      appendSystemPill(res.message || "Could not load room history.", true, false);
      return false;
    }
    if (state.activeRoom !== roomId) return true;
    clearMessagesPane();
    for (const ev of res.messages || []) {
      if (ev.type === "chat") {
        const mine = ev.sender.toLowerCase() === state.user.toLowerCase();
        appendChatBubble(ev.sender, ev.role, ev.body, mine, false);
      } else if (ev.type === "system") {
        appendSystemPill(ev.text || "", ev.event === "leave" || ev.event === "mod", false);
      }
    }
    el.msgList.scrollTop = el.msgList.scrollHeight;
    return true;
  }

  async function refreshRooms() {
    if (!state.sid) return;
    const res = await api(`/api/rooms?sid=${encodeURIComponent(state.sid)}`);
    if (!res.ok) return;
    state.allUsers = res.users || [];
    state.dms = res.dms || [];
    state.groups = res.groups || [];
    renderRoomsAndDms();
  }

  function renderOnlineList() {
    const existing = new Map();
    for (const child of Array.from(el.onlineList.children)) {
      if (child.dataset && child.dataset.user) {
        existing.set(child.dataset.user, child);
      }
    }

    const activeNames = new Set();
    let mutedMe = false;

    for (const u of state.onlineUsers) {
      const uname = u.user;
      activeNames.add(uname);
      if (uname.toLowerCase() === state.user.toLowerCase() && u.muted) {
        mutedMe = true;
      }

      const isSelf = uname.toLowerCase() === state.user.toLowerCase();
      const subParts = [roleLabel(u.role)];
      if (u.muted) subParts.push("Muted");
      const subText = subParts.join(" · ");

      let row = existing.get(uname);
      if (!row) {
        row = buildPersonRow(uname, uname, uname, subText, !isSelf, false, 0);
        if (!isSelf) {
          row.addEventListener("click", () => switchRoom(dmRoomFor(uname)));
        }
        el.onlineList.appendChild(row);
      } else {
        updateRow(row, uname, subText, false, 0);
      }
    }

    for (const [uname, node] of existing.entries()) {
      if (!activeNames.has(uname)) {
        node.remove();
      }
    }

    el.myAvatar.textContent = (state.user || "U").slice(0, 1).toUpperCase();
    el.myName.textContent = state.user;
    const uptime = fmtDur(Date.now() / 1000 - state.sessionStartedAt);
    el.myMeta.textContent = `${roleLabel(state.role)} · online ${uptime}`;
    el.myStatusLine.textContent = mutedMe ? "Status: Muted (read-only)" : "Status: Active";
    el.myStatusLine.className = mutedMe ? "err-text" : "ok-text";
    el.mySinceLine.textContent = state.createdAt
      ? `Member since: ${new Date(state.createdAt * 1000).toLocaleDateString()}`
      : "Member since: -";

    el.chatInput.disabled = mutedMe;
    el.sendBtn.disabled = mutedMe;
    if (mutedMe) {
      el.mutedBanner.textContent = "You are muted by an admin and cannot send messages right now.";
      el.mutedBanner.classList.remove("hidden");
    } else {
      el.mutedBanner.classList.add("hidden");
    }
  }

  function renderModSelect() {
    const prev = el.modUserSelect.value;
    const targets = state.accounts.filter(
      (a) => a.role === "user" && a.username.toLowerCase() !== state.user.toLowerCase()
    );
    el.modUserSelect.textContent = "";
    if (!targets.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "No regular users available";
      el.modUserSelect.appendChild(opt);
      return;
    }
    for (const a of targets) {
      const opt = document.createElement("option");
      opt.value = a.username;
      opt.textContent = a.online ? `${a.username} (online)` : a.username;
      el.modUserSelect.appendChild(opt);
    }
    if (prev && targets.some((t) => t.username === prev)) {
      el.modUserSelect.value = prev;
    }
  }

  function accountSummary(acct, nowServer) {
    const parts = [roleLabel(acct.role)];
    parts.push(acct.online ? "online" : "offline");
    if (acct.banned) parts.push("Banned");
    if (acct.suspended_until > nowServer) parts.push(`Suspended ${fmtDur(acct.suspended_until - nowServer)}`);
    if (acct.muted_until > nowServer) parts.push(`Muted ${fmtDur(acct.muted_until - nowServer)}`);
    return parts.join(", ");
  }

  function renderConsolePeople() {
    const nowServer = Date.now() / 1000 + state.serverOffset;
    const existing = new Map();
    for (const child of Array.from(el.peopleList.children)) {
      if (child.dataset && child.dataset.user) {
        existing.set(child.dataset.user, child);
      }
    }

    const seen = new Set();
    const candidates = state.accounts.filter(
      (a) => a.role !== "admin" && a.username.toLowerCase() !== state.user.toLowerCase()
    );

    if (state.selectedPerson && !candidates.some((a) => a.username === state.selectedPerson)) {
      state.selectedPerson = "";
    }
    if (!state.selectedPerson && candidates.length) {
      state.selectedPerson = candidates[0].username;
    }

    for (const acct of candidates) {
      const uname = acct.username;
      seen.add(uname);
      const subText = accountSummary(acct, nowServer);
      const isSel = uname === state.selectedPerson;
      let row = existing.get(uname);
      if (!row) {
        row = buildPersonRow(uname, uname, uname, subText, true, isSel, 0);
        row.addEventListener("click", () => {
          state.selectedPerson = uname;
          state.pendingBanTarget = "";
          el.banConfirmBox.classList.add("hidden");
          renderConsolePeople();
        });
        el.peopleList.appendChild(row);
      } else {
        updateRow(row, uname, subText, isSel, 0);
      }
    }

    for (const [uname, node] of existing.entries()) {
      if (!seen.has(uname)) {
        node.remove();
      }
    }

    const selAcct = candidates.find((a) => a.username === state.selectedPerson);
    if (!selAcct) {
      el.consoleActionsWrap.classList.add("hidden");
      return;
    }

    el.consoleActionsWrap.classList.remove("hidden");
    el.selectedPersonTitle.textContent = `Actions for ${selAcct.username}`;

    const isSusp = selAcct.suspended_until > nowServer;
    const isMuted = selAcct.muted_until > nowServer;
    const isBanned = Boolean(selAcct.banned);
    const isMod = selAcct.role === "moderator";

    el.actSuspendBtn.textContent = isSusp ? "Unsuspend" : "Suspend";
    el.actSuspendBtn.dataset.action = isSusp ? "unsuspend" : "suspend";

    el.actMuteBtn.textContent = isMuted ? "Unmute" : "Mute";
    el.actMuteBtn.dataset.action = isMuted ? "unmute" : "mute";

    el.actRoleBtn.textContent = isMod ? "Remove mod" : "Give mod";
    el.actRoleBtn.dataset.newRole = isMod ? "user" : "moderator";

    el.actBanBtn.textContent = isBanned ? "Unban" : "Ban";
    el.actBanBtn.dataset.action = isBanned ? "unban" : "ban";
  }

  function applyRoleUI() {
    const isAdmin = state.role === "admin";
    const isMod = state.role === "moderator";

    el.adminNav.classList.toggle("hidden", !isAdmin);
    el.chatLogoutBtn.classList.toggle("hidden", isAdmin);
    el.modPanel.classList.toggle("hidden", !isMod);
    el.navBrand.textContent = (state.user || "A").slice(0, 1).toUpperCase();
    el.navIdentity.textContent = state.user;

    if (!isAdmin && state.activeView === "console") {
      setActiveView("chat");
    }
    if (isAdmin || isMod) {
      refreshAccounts();
    }
    if (isAdmin) {
      refreshUrls();
    }
    renderOnlineList();
  }

  function setActiveView(view) {
    if (view === "console" && state.role !== "admin") return;
    state.activeView = view;
    if (state.sid) {
      saveStoredNav(state.activeRoom, state.activeView);
    }
    const isConsole = view === "console";
    el.viewSeg.classList.toggle("is-second", isConsole);
    el.tabChatView.setAttribute("aria-selected", String(!isConsole));
    el.tabConsoleView.setAttribute("aria-selected", String(isConsole));
    el.chatView.classList.toggle("hidden", isConsole);
    el.consoleView.classList.toggle("hidden", !isConsole);
  }

  function setProtoMode(mode) {
    state.protoMode = mode;
    const isUdp = mode === "udp";
    el.protoSeg.classList.toggle("is-second", isUdp);
    el.tabTcpMode.setAttribute("aria-selected", String(!isUdp));
    el.tabUdpMode.setAttribute("aria-selected", String(isUdp));
    el.lossSlider.disabled = !isUdp;
    el.lossValue.textContent = isUdp ? `${el.lossSlider.value}%` : "0%";
    el.burstResult.textContent = isUdp ? "UDP can drop packets" : "TCP delivers every packet";
    resetLaneDots();
  }

  function resetLaneDots() {
    const carriers = Array.from(el.laneTrack.querySelectorAll(".dot-carrier"));
    for (const c of carriers) {
      c.className = "dot-carrier";
      c.style.animationDelay = "0s";
    }
  }

  function animateBurstDots(results) {
    const carriers = Array.from(el.laneTrack.querySelectorAll(".dot-carrier"));
    state.burstRun += 1;
    for (const c of carriers) {
      c.className = "dot-carrier";
    }
    void el.laneTrack.offsetWidth;
    carriers.forEach((c, idx) => {
      const ok = Boolean(results[idx]);
      c.style.animationDelay = `${idx * 0.22}s`;
      c.className = "dot-carrier " + (ok ? "anim-ok" : "lost anim-drop");
    });
  }

  async function refreshAccounts() {
    if (!state.sid || (state.role !== "admin" && state.role !== "moderator")) return;
    const res = await api(`/api/accounts?sid=${encodeURIComponent(state.sid)}`);
    if (!res.ok) return;
    state.accounts = res.accounts || [];
    if (state.role === "moderator") {
      renderModSelect();
    } else if (state.role === "admin") {
      renderConsolePeople();
    }
  }

  async function refreshUrls() {
    if (!state.sid || state.role !== "admin") return;
    const res = await api(`/api/urls?sid=${encodeURIComponent(state.sid)}`);
    if (!res.ok) return;
    el.consolePorts.textContent = `Running: TCP ${res.tcp_port}, UDP ${res.udp_port}, web ${res.http_port}`;
    const best = res.public_url || res.lan_url || res.local_url;
    if (best) el.consoleUrlText.textContent = best;
    if (res.public_url) {
      state.publicUrlActive = true;
      el.publicUrlBtn.textContent = "Public link active";
      el.publicUrlBtn.disabled = true;
    }
  }

  function resetToAuth(msg, isError) {
    const prevSid = state.sid;
    state.sid = "";
    clearStoredSession(prevSid);
    state.user = "";
    state.role = "user";
    state.activeRoom = "lab";
    state.onlineUsers = [];
    state.accounts = [];
    state.allUsers = [];
    state.dms = [];
    state.groups = [];
    state.unread = {};
    state.selectedPerson = "";
    state.pendingBanTarget = "";
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
    if (state.uiTimer) {
      clearInterval(state.uiTimer);
      state.uiTimer = null;
    }
    el.createGroupForm.classList.add("hidden");
    el.appShell.classList.add("hidden");
    el.authScreen.classList.remove("hidden");
    setActiveView("chat");
    setStatus(el.authStatus, msg || "", isError ? "err" : "ok");
  }

  async function pollOnce() {
    if (!state.sid) return;
    try {
      const res = await api(`/api/poll?sid=${encodeURIComponent(state.sid)}`);
      if (!res.ok) {
        resetToAuth(res.message || "Session expired.", true);
        return;
      }
      let needRoomsRefresh = false;
      for (const ev of res.events || []) {
        if (ev.type === "presence") {
          state.onlineUsers = ev.users || [];
          if (ev.server_time) {
            state.serverOffset = ev.server_time - Date.now() / 1000;
          }
          renderOnlineList();
          needRoomsRefresh = true;
        } else if (ev.type === "rooms_updated") {
          needRoomsRefresh = true;
        } else if (ev.type === "chat") {
          const evRoom = ev.room || "lab";
          if (evRoom === state.activeRoom) {
            const mine = ev.sender.toLowerCase() === state.user.toLowerCase();
            appendChatBubble(ev.sender, ev.role, ev.body, mine, true);
          } else {
            state.unread[evRoom] = (state.unread[evRoom] || 0) + 1;
            renderRoomsAndDms();
          }
        } else if (ev.type === "system") {
          const evRoom = ev.room || "lab";
          if (evRoom === state.activeRoom) {
            appendSystemPill(ev.text || "", ev.event === "leave" || ev.event === "mod", true);
          }
        } else if (ev.type === "mod_notice") {
          appendSystemPill(ev.text || "", true, true);
        } else if (ev.type === "role_updated") {
          state.role = ev.role || "user";
          applyRoleUI();
          appendSystemPill(ev.message || "Your role was updated.", true, true);
        } else if (ev.type === "accounts_list") {
          refreshAccounts();
        } else if (ev.type === "server_log_history") {
          el.liveLogBox.textContent = "";
          state.logLines = 0;
          for (const line of ev.entries || []) {
            appendLogLine(line);
          }
        } else if (ev.type === "server_log") {
          appendLogLine(ev.entry || "");
        } else if (ev.type === "wire") {
          el.wirePayload.textContent = ev.payload || "";
        } else if (ev.type === "server_urls") {
          const best = ev.public_url || ev.lan_url || ev.local_url;
          if (best) el.consoleUrlText.textContent = best;
          if (ev.public_url) {
            state.publicUrlActive = true;
            el.publicUrlBtn.textContent = "Public link active";
            el.publicUrlBtn.disabled = true;
            setStatus(el.urlStatus, `Public link ready: ${ev.public_url}`, "ok");
          }
        } else if (ev.type === "kicked") {
          resetToAuth(`Disconnected: ${ev.reason || "Removed by moderation."}`, true);
          return;
        }
      }
      if (needRoomsRefresh) {
        refreshRooms();
      }
    } catch (_err) {
      el.connBadge.textContent = "Reconnecting...";
      el.connBadge.className = "err-text";
      return;
    }
    el.connBadge.textContent = "Connected";
    el.connBadge.className = "ok-text";
  }

  el.tabSignIn.addEventListener("click", () => setAuthMode(false));
  el.tabRegister.addEventListener("click", () => setAuthMode(true));

  async function enterSession(sessionData, initialRoom, initialView) {
    const targetRoom = initialRoom || "lab";
    const targetView = initialView === "console" && sessionData.role === "admin" ? "console" : "chat";

    state.sid = sessionData.sid;
    state.user = sessionData.user;
    state.role = sessionData.role;
    state.createdAt = sessionData.created_at || 0;
    state.sessionStartedAt = sessionData.joined_at || Date.now() / 1000;
    state.activeView = targetView;
    state.activeRoom = targetRoom;
    state.unread = {};

    saveStoredSession(state.sid, state.activeRoom, state.activeView);

    clearMessagesPane();
    el.liveLogBox.textContent = "";
    state.logLines = 0;
    for (const line of sessionData.log_history || []) {
      appendLogLine(line);
    }

    el.authScreen.classList.add("hidden");
    el.appShell.classList.remove("hidden");
    setProtoMode("tcp");
    applyRoleUI();
    setActiveView(targetView);

    await pollOnce();
    await refreshRooms();
    const ok = await switchRoom(targetRoom);
    if (!ok && targetRoom !== "lab") {
      await switchRoom("lab");
    }

    if (state.pollTimer) {
      clearInterval(state.pollTimer);
    }
    if (state.uiTimer) {
      clearInterval(state.uiTimer);
    }
    state.pollTimer = setInterval(pollOnce, 800);
    state.uiTimer = setInterval(() => {
      renderOnlineList();
      if (state.role === "admin" && state.activeView === "console") {
        renderConsolePeople();
      }
    }, 1000);
  }

  el.authForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const u = el.authUser.value.trim();
    const p = el.authPass.value;
    if (!u || !p) {
      setStatus(el.authStatus, "Enter both username and password.", "err");
      return;
    }

    if (state.isRegister) {
      if (p !== el.authConfirm.value) {
        setStatus(el.authStatus, "Passwords do not match.", "err");
        return;
      }
      setStatus(el.authStatus, "Creating account...", "muted");
      const res = await api("/api/register", { user: u, password: p });
      if (!res.ok) {
        setStatus(el.authStatus, res.message || "Registration failed.", "err");
        return;
      }
      setAuthMode(false);
      el.authConfirm.value = "";
      setStatus(el.authStatus, `${res.message} Sign in to continue.`, "ok");
      return;
    }

    setStatus(el.authStatus, "Signing in...", "muted");
    const res = await api("/api/login", { user: u, password: p });
    if (!res.ok) {
      setStatus(el.authStatus, res.message || "Sign in failed.", "err");
      return;
    }

    await enterSession(res, "lab", "chat");
  });

  async function doLogout() {
    if (state.sid) {
      try {
        await api("/api/logout", { sid: state.sid });
      } catch (_e) {}
    }
    el.authPass.value = "";
    resetToAuth("Logged out.", false);
  }

  el.chatLogoutBtn.addEventListener("click", doLogout);
  el.adminLogoutBtn.addEventListener("click", doLogout);

  el.tabChatView.addEventListener("click", () => setActiveView("chat"));
  el.tabConsoleView.addEventListener("click", () => setActiveView("console"));

  el.toggleGroupFormBtn.addEventListener("click", async () => {
    const opening = el.createGroupForm.classList.contains("hidden");
    el.createGroupForm.classList.toggle("hidden", !opening);
    setStatus(el.groupCreateStatus, "", "muted");
    if (opening) {
      el.groupNameInput.value = "";
      await refreshRooms();
      renderGroupMemberChips();
      el.groupNameInput.focus();
    }
  });

  el.cancelGroupBtn.addEventListener("click", () => {
    el.createGroupForm.classList.add("hidden");
  });

  el.createGroupForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const gname = el.groupNameInput.value.trim();
    if (gname.length < 2) {
      setStatus(el.groupCreateStatus, "Group name must be at least 2 characters.", "err");
      return;
    }
    const members = Array.from(el.groupMemberChips.querySelectorAll("input:checked")).map((c) => c.value);
    const res = await api("/api/groups", { sid: state.sid, name: gname, members });
    if (!res.ok) {
      setStatus(el.groupCreateStatus, res.message || "Could not create group.", "err");
      return;
    }
    el.createGroupForm.classList.add("hidden");
    await refreshRooms();
    if (res.group && res.group.id) {
      await switchRoom(res.group.id);
    }
  });

  el.groupAddBtn.addEventListener("click", async () => {
    const target = el.groupAddSelect.value;
    if (!target || !state.activeRoom.startsWith("grp:")) return;
    const res = await api("/api/groups/add", { sid: state.sid, room: state.activeRoom, user: target });
    setStatus(el.groupActionStatus, res.message || "", res.ok ? "ok" : "err");
    await refreshRooms();
  });

  el.groupLeaveBtn.addEventListener("click", async () => {
    if (!state.activeRoom.startsWith("grp:")) return;
    const res = await api("/api/groups/leave", { sid: state.sid, room: state.activeRoom });
    if (res.ok) {
      await refreshRooms();
      await switchRoom("lab");
    } else {
      setStatus(el.groupActionStatus, res.message || "Could not leave group.", "err");
    }
  });

  el.chatForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = el.chatInput.value.trim();
    if (!text || !state.sid) return;
    el.chatInput.value = "";
    const res = await api("/api/chat", { sid: state.sid, text, room: state.activeRoom });
    if (!res.ok && res.message) {
      appendSystemPill(res.message, true, true);
    }
  });

  el.modSuspendBtn.addEventListener("click", async () => {
    const target = el.modUserSelect.value;
    if (!target) {
      setStatus(el.modStatus, "Select a user first.", "err");
      return;
    }
    const dur = Number(el.modDurSelect.value || 300);
    const res = await api("/api/mod", { sid: state.sid, action: "suspend", target, duration: dur });
    setStatus(el.modStatus, res.message, res.ok ? "ok" : "err");
    refreshAccounts();
  });

  el.modUnsuspendBtn.addEventListener("click", async () => {
    const target = el.modUserSelect.value;
    if (!target) {
      setStatus(el.modStatus, "Select a user first.", "err");
      return;
    }
    const res = await api("/api/mod", { sid: state.sid, action: "unsuspend", target });
    setStatus(el.modStatus, res.message, res.ok ? "ok" : "err");
    refreshAccounts();
  });

  el.tabTcpMode.addEventListener("click", () => setProtoMode("tcp"));
  el.tabUdpMode.addEventListener("click", () => setProtoMode("udp"));
  el.lossSlider.addEventListener("input", () => {
    if (state.protoMode === "udp") {
      el.lossValue.textContent = `${el.lossSlider.value}%`;
    }
  });

  el.burstBtn.addEventListener("click", async () => {
    const loss = state.protoMode === "udp" ? Number(el.lossSlider.value) : 0;
    const res = await api("/api/burst", { sid: state.sid, mode: state.protoMode, loss });
    if (!res.ok) {
      setStatus(el.burstResult, res.message || "Burst simulation failed.", "err");
      return;
    }
    animateBurstDots(res.results);
    const summary = state.protoMode === "tcp"
      ? `${res.delivered} of 5 delivered`
      : `${res.delivered} of 5 delivered, ${res.lost} lost`;
    setStatus(el.burstResult, summary, res.lost > 0 ? "muted" : "ok");
  });

  el.copyUrlBtn.addEventListener("click", async () => {
    const url = el.consoleUrlText.textContent.trim();
    if (!url) return;
    try {
      await navigator.clipboard.writeText(url);
      setStatus(el.urlStatus, "Link copied to clipboard.", "ok");
    } catch (_e) {
      setStatus(el.urlStatus, `Copy this link: ${url}`, "muted");
    }
  });

  el.publicUrlBtn.addEventListener("click", async () => {
    setStatus(el.urlStatus, "Requesting public link...", "muted");
    const res = await api("/api/public-url", { sid: state.sid });
    if (!res.ok) {
      setStatus(el.urlStatus, res.message || "Could not create public link.", "err");
      return;
    }
    if (res.public_url) {
      el.consoleUrlText.textContent = res.public_url;
      el.publicUrlBtn.textContent = "Public link active";
      el.publicUrlBtn.disabled = true;
      setStatus(el.urlStatus, `Public link ready: ${res.public_url}`, "ok");
    } else {
      setStatus(el.urlStatus, res.message || "Creating public link...", "muted");
    }
  });

  async function runAdminMod(action, newRole) {
    const target = state.selectedPerson;
    if (!target) {
      setStatus(el.adminActionStatus, "Select a person first.", "err");
      return;
    }
    const duration = Number(el.adminDurSelect.value || 300);
    const res = await api("/api/mod", {
      sid: state.sid,
      action,
      target,
      duration,
      new_role: newRole || "user"
    });
    setStatus(el.adminActionStatus, res.message, res.ok ? "ok" : "err");
    el.banConfirmBox.classList.add("hidden");
    state.pendingBanTarget = "";
    refreshAccounts();
  }

  el.actSuspendBtn.addEventListener("click", () => runAdminMod(el.actSuspendBtn.dataset.action || "suspend"));
  el.actMuteBtn.addEventListener("click", () => runAdminMod(el.actMuteBtn.dataset.action || "mute"));
  el.actRoleBtn.addEventListener("click", () => runAdminMod("set_role", el.actRoleBtn.dataset.newRole || "moderator"));
  el.actBanBtn.addEventListener("click", () => {
    const act = el.actBanBtn.dataset.action || "ban";
    if (act === "unban") {
      runAdminMod("unban");
      return;
    }
    state.pendingBanTarget = state.selectedPerson;
    el.banConfirmText.textContent = `Permanently ban ${state.pendingBanTarget}?`;
    el.banConfirmBox.classList.remove("hidden");
  });
  el.confirmBanYes.addEventListener("click", () => {
    if (state.pendingBanTarget) {
      runAdminMod("ban");
    }
  });
  el.confirmBanNo.addEventListener("click", () => {
    state.pendingBanTarget = "";
    el.banConfirmBox.classList.add("hidden");
  });

  el.pwForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const cur = el.pwCurrent.value;
    const nw = el.pwNew.value;
    const cnf = el.pwConfirm.value;
    if (nw !== cnf) {
      setStatus(el.pwStatus, "New passwords do not match.", "err");
      return;
    }
    const res = await api("/api/password", {
      sid: state.sid,
      current_password: cur,
      new_password: nw
    });
    setStatus(el.pwStatus, res.message, res.ok ? "ok" : "err");
    if (res.ok) {
      el.pwCurrent.value = "";
      el.pwNew.value = "";
      el.pwConfirm.value = "";
    }
  });

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && state.sid) {
      pollOnce();
    }
  });

  window.addEventListener("pageshow", () => {
    if (state.sid) {
      pollOnce();
    }
  });

  async function restoreSessionOnLoad() {
    const stored = loadStoredSession();
    const hadSid = Boolean(stored.sid);
    if (hadSid) {
      el.authScreen.classList.add("hidden");
    }
    const url = hadSid ? `/api/session?sid=${encodeURIComponent(stored.sid)}` : "/api/session";
    try {
      const res = await api(url);
      if (res && res.ok) {
        await enterSession(res, stored.room, stored.view);
        return;
      }
      if (res && res._httpStatus === 401 && hadSid) {
        clearStoredSession(stored.sid);
      }
    } catch (_err) {}
    el.authScreen.classList.remove("hidden");
  }

  restoreSessionOnLoad();
})();
