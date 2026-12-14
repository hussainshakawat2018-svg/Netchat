(function () {
  "use strict";

  const THEME_KEY = "netchat.theme";
  const STORE_SID = "netchat.sid";
  const STORE_ROOM = "netchat.room";
  const STORE_VIEW = "netchat.view";
  const STORE_IN_CHAT = "netchat.inChat";
  const STORE_CONSOLE_TAB = "netchat.consoleTab";

  const state = {
    themePref: "system",
    isRegister: false,
    sid: "",
    user: "",
    role: "user",
    createdAt: 0,
    sessionStartedAt: 0,
    activeView: "chat",
    consoleTab: "overview",
    activeRoom: "lab",
    inConversation: false,
    activeSheet: "",
    newMode: "dm",
    protoMode: "tcp",
    udpLoss: 30,
    onlineUsers: [],
    accounts: [],
    allUsers: [],
    rooms: [],
    dms: [],
    groups: [],
    roomReadBy: {},
    renderedMsgIds: new Set(),
    allLogs: [],
    selectedPerson: "",
    pendingBanTarget: "",
    pollTimer: null,
    pollInFlight: false,
    uiTimer: null,
    serverOffset: 0,
    burstRun: 0,
    publicUrlActive: false,
    lastRenderedDateKey: "",
    darkQuery: window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null
  };

  const el = {
    authScreen: document.getElementById("authScreen"),
    appShell: document.getElementById("appShell"),
    metaThemeColor: document.getElementById("metaThemeColor"),
    authThemeToggle: document.getElementById("authThemeToggle"),
    profileThemeSeg: document.getElementById("profileThemeSeg"),

    authSeg: document.getElementById("authSeg"),
    tabSignIn: document.getElementById("tabSignIn"),
    tabRegister: document.getElementById("tabRegister"),
    authForm: document.getElementById("authForm"),
    authUser: document.getElementById("authUser"),
    authPass: document.getElementById("authPass"),
    togglePassBtn: document.getElementById("togglePassBtn"),
    authConfirmWrap: document.getElementById("authConfirmWrap"),
    authConfirm: document.getElementById("authConfirm"),
    authStatus: document.getElementById("authStatus"),
    authSubmit: document.getElementById("authSubmit"),

    sideNav: document.getElementById("sideNav"),
    navBrand: document.getElementById("navBrand"),
    sideAvatar: document.getElementById("sideAvatar"),
    navIdentity: document.getElementById("navIdentity"),
    navProfileBtn: document.getElementById("navProfileBtn"),
    tabChatView: document.getElementById("tabChatView"),
    tabConsoleView: document.getElementById("tabConsoleView"),

    mobileTabBar: document.getElementById("mobileTabBar"),
    mobTabChats: document.getElementById("mobTabChats"),
    mobTabConsole: document.getElementById("mobTabConsole"),
    mobTabAccount: document.getElementById("mobTabAccount"),

    chatView: document.getElementById("chatView"),
    chatListPane: document.getElementById("chatListPane"),
    myAvatarBtn: document.getElementById("myAvatarBtn"),
    myAvatar: document.getElementById("myAvatar"),
    newChatBtn: document.getElementById("newChatBtn"),
    chatSearchInput: document.getElementById("chatSearchInput"),
    chatList: document.getElementById("chatList"),

    convPane: document.getElementById("convPane"),
    convBackBtn: document.getElementById("convBackBtn"),
    convTitleBtn: document.getElementById("convTitleBtn"),
    convAvatar: document.getElementById("convAvatar"),
    convOnlineDot: document.getElementById("convOnlineDot"),
    convTitle: document.getElementById("convTitle"),
    convSubtitle: document.getElementById("convSubtitle"),
    convMenuWrap: document.getElementById("convMenuWrap"),
    convMenuBtn: document.getElementById("convMenuBtn"),
    convMenu: document.getElementById("convMenu"),
    deleteChatBtn: document.getElementById("deleteChatBtn"),
    deleteChatConfirm: document.getElementById("deleteChatConfirm"),
    deleteChatConfirmText: document.getElementById("deleteChatConfirmText"),
    confirmDeleteChatYes: document.getElementById("confirmDeleteChatYes"),
    confirmDeleteChatNo: document.getElementById("confirmDeleteChatNo"),
    connBadge: document.getElementById("connBadge"),
    msgList: document.getElementById("msgList"),
    mutedBanner: document.getElementById("mutedBanner"),
    chatForm: document.getElementById("chatForm"),
    chatInput: document.getElementById("chatInput"),
    sendBtn: document.getElementById("sendBtn"),

    consoleView: document.getElementById("consoleView"),
    consoleSeg: document.getElementById("consoleSeg"),
    consolePanelOverview: document.getElementById("consolePanelOverview"),
    consolePanelPeople: document.getElementById("consolePanelPeople"),
    consolePanelLab: document.getElementById("consolePanelLab"),
    consolePanelLog: document.getElementById("consolePanelLog"),

    consolePorts: document.getElementById("consolePorts"),
    consoleOnlineCount: document.getElementById("consoleOnlineCount"),
    consoleOnlineSub: document.getElementById("consoleOnlineSub"),
    consoleOnlineList: document.getElementById("consoleOnlineList"),
    consoleUrlText: document.getElementById("consoleUrlText"),
    consolePublicUrlText: document.getElementById("consolePublicUrlText"),
    copyUrlBtn: document.getElementById("copyUrlBtn"),
    copyPublicUrlBtn: document.getElementById("copyPublicUrlBtn"),
    publicUrlBtn: document.getElementById("publicUrlBtn"),
    consoleQrBtn: document.getElementById("consoleQrBtn"),
    consoleQrBox: document.getElementById("consoleQrBox"),
    consoleQrImg: document.getElementById("consoleQrImg"),
    urlStatus: document.getElementById("urlStatus"),

    peopleCountBadge: document.getElementById("peopleCountBadge"),
    openBannedBtn: document.getElementById("openBannedBtn"),
    peopleSearchInput: document.getElementById("peopleSearchInput"),
    peopleList: document.getElementById("peopleList"),
    personActionsSlotDesktop: document.getElementById("personActionsSlotDesktop"),
    personActionsSlotSheet: document.getElementById("personActionsSlotSheet"),
    personEmptyHint: document.getElementById("personEmptyHint"),
    personActionsCard: document.getElementById("personActionsCard"),
    personCloseBtn: document.getElementById("personCloseBtn"),
    selectedPersonTitle: document.getElementById("selectedPersonTitle"),
    selectedPersonBadges: document.getElementById("selectedPersonBadges"),
    adminDurWrap: document.getElementById("adminDurWrap"),
    adminDurSelect: document.getElementById("adminDurSelect"),
    adminModButtons: document.getElementById("adminModButtons"),
    actKickBtn: document.getElementById("actKickBtn"),
    actSuspendBtn: document.getElementById("actSuspendBtn"),
    actMuteBtn: document.getElementById("actMuteBtn"),
    actRoleBtn: document.getElementById("actRoleBtn"),
    actBanBtn: document.getElementById("actBanBtn"),
    banConfirmBox: document.getElementById("banConfirmBox"),
    banConfirmText: document.getElementById("banConfirmText"),
    confirmBanYes: document.getElementById("confirmBanYes"),
    confirmBanNo: document.getElementById("confirmBanNo"),
    adminActionStatus: document.getElementById("adminActionStatus"),

    protoSeg: document.getElementById("protoSeg"),
    tabTcpMode: document.getElementById("tabTcpMode"),
    tabUdpMode: document.getElementById("tabUdpMode"),
    lossSlider: document.getElementById("lossSlider"),
    lossValue: document.getElementById("lossValue"),
    laneTrack: document.getElementById("laneTrack"),
    burstResult: document.getElementById("burstResult"),
    burstBtn: document.getElementById("burstBtn"),
    wirePayload: document.getElementById("wirePayload"),

    logFilterInput: document.getElementById("logFilterInput"),
    clearLogFilterBtn: document.getElementById("clearLogFilterBtn"),
    liveLogBox: document.getElementById("liveLogBox"),

    sheetBackdrop: document.getElementById("sheetBackdrop"),
    profileSheet: document.getElementById("profileSheet"),
    profileAvatar: document.getElementById("profileAvatar"),
    profileName: document.getElementById("profileName"),
    profileMeta: document.getElementById("profileMeta"),
    profileCloseBtn: document.getElementById("profileCloseBtn"),
    profileStatusLine: document.getElementById("profileStatusLine"),
    profileSinceLine: document.getElementById("profileSinceLine"),
    profileQrBtn: document.getElementById("profileQrBtn"),
    profileQrBox: document.getElementById("profileQrBox"),
    profileQrImg: document.getElementById("profileQrImg"),
    profileQrStatus: document.getElementById("profileQrStatus"),
    modPanel: document.getElementById("modPanel"),
    modUserSelect: document.getElementById("modUserSelect"),
    modDurSelect: document.getElementById("modDurSelect"),
    modKickBtn: document.getElementById("modKickBtn"),
    modSuspendBtn: document.getElementById("modSuspendBtn"),
    modUnsuspendBtn: document.getElementById("modUnsuspendBtn"),
    modStatus: document.getElementById("modStatus"),
    logoutBtn: document.getElementById("logoutBtn"),

    newSheet: document.getElementById("newSheet"),
    newCloseBtn: document.getElementById("newCloseBtn"),
    newModeSeg: document.getElementById("newModeSeg"),
    tabNewDm: document.getElementById("tabNewDm"),
    tabNewGroup: document.getElementById("tabNewGroup"),
    newDmSection: document.getElementById("newDmSection"),
    dmSearchInput: document.getElementById("dmSearchInput"),
    dmPickList: document.getElementById("dmPickList"),
    createGroupForm: document.getElementById("createGroupForm"),
    groupNameInput: document.getElementById("groupNameInput"),
    groupMemberChips: document.getElementById("groupMemberChips"),
    groupCreateStatus: document.getElementById("groupCreateStatus"),

    groupInfoSheet: document.getElementById("groupInfoSheet"),
    groupInfoName: document.getElementById("groupInfoName"),
    groupInfoMeta: document.getElementById("groupInfoMeta"),
    groupInfoCloseBtn: document.getElementById("groupInfoCloseBtn"),
    groupMembersList: document.getElementById("groupMembersList"),
    groupAddSelect: document.getElementById("groupAddSelect"),
    groupAddBtn: document.getElementById("groupAddBtn"),
    groupActionStatus: document.getElementById("groupActionStatus"),
    groupLeaveBtn: document.getElementById("groupLeaveBtn"),

    personSheet: document.getElementById("personSheet"),
    bannedSheet: document.getElementById("bannedSheet"),
    bannedCloseBtn: document.getElementById("bannedCloseBtn"),
    bannedSearchInput: document.getElementById("bannedSearchInput"),
    bannedList: document.getElementById("bannedList"),
    bannedStatus: document.getElementById("bannedStatus")
  };

  function isDesktop() {
    return window.innerWidth >= 768;
  }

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

  function saveStoredSession(sid, room, view, inChat) {
    const r = room || "lab";
    const v = view || "chat";
    const ic = inChat ? "1" : "0";
    if (sid && sid !== "host-cookie") {
      storageSet(window.sessionStorage, STORE_SID, sid);
      storageSet(window.localStorage, STORE_SID, sid);
    }
    storageSet(window.sessionStorage, STORE_ROOM, r);
    storageSet(window.sessionStorage, STORE_VIEW, v);
    storageSet(window.sessionStorage, STORE_IN_CHAT, ic);
    storageSet(window.localStorage, STORE_ROOM, r);
    storageSet(window.localStorage, STORE_VIEW, v);
    storageSet(window.localStorage, STORE_IN_CHAT, ic);
  }

  function saveStoredNav() {
    if (!state.sid) return;
    const r = state.activeRoom || "lab";
    const v = state.activeView || "chat";
    const ic = state.inConversation ? "1" : "0";
    const ct = state.consoleTab || "overview";
    storageSet(window.sessionStorage, STORE_ROOM, r);
    storageSet(window.sessionStorage, STORE_VIEW, v);
    storageSet(window.sessionStorage, STORE_IN_CHAT, ic);
    storageSet(window.sessionStorage, STORE_CONSOLE_TAB, ct);
    if (storageGet(window.localStorage, STORE_SID) === state.sid) {
      storageSet(window.localStorage, STORE_ROOM, r);
      storageSet(window.localStorage, STORE_VIEW, v);
      storageSet(window.localStorage, STORE_IN_CHAT, ic);
      storageSet(window.localStorage, STORE_CONSOLE_TAB, ct);
    }
  }

  function loadStoredSession() {
    const ssSid = storageGet(window.sessionStorage, STORE_SID);
    if (ssSid) {
      return {
        sid: ssSid,
        room: storageGet(window.sessionStorage, STORE_ROOM) || "lab",
        view: storageGet(window.sessionStorage, STORE_VIEW) || "chat",
        inChat: storageGet(window.sessionStorage, STORE_IN_CHAT) === "1",
        consoleTab: storageGet(window.sessionStorage, STORE_CONSOLE_TAB) || "overview"
      };
    }
    const lsSid = storageGet(window.localStorage, STORE_SID);
    return {
      sid: lsSid,
      room: storageGet(window.localStorage, STORE_ROOM) || "lab",
      view: storageGet(window.localStorage, STORE_VIEW) || "chat",
      inChat: storageGet(window.localStorage, STORE_IN_CHAT) === "1",
      consoleTab: storageGet(window.localStorage, STORE_CONSOLE_TAB) || "overview"
    };
  }

  function clearStoredSession(targetSid) {
    storageRemove(window.sessionStorage, STORE_SID);
    storageRemove(window.sessionStorage, STORE_ROOM);
    storageRemove(window.sessionStorage, STORE_VIEW);
    storageRemove(window.sessionStorage, STORE_IN_CHAT);
    storageRemove(window.sessionStorage, STORE_CONSOLE_TAB);
    const lsSid = storageGet(window.localStorage, STORE_SID);
    if (!targetSid || !lsSid || lsSid === targetSid) {
      storageRemove(window.localStorage, STORE_SID);
      storageRemove(window.localStorage, STORE_ROOM);
      storageRemove(window.localStorage, STORE_VIEW);
      storageRemove(window.localStorage, STORE_IN_CHAT);
      storageRemove(window.localStorage, STORE_CONSOLE_TAB);
    }
  }

  function resolveTheme(pref) {
    if (pref === "light" || pref === "dark") return pref;
    if (state.darkQuery && !state.darkQuery.matches) return "light";
    return "dark";
  }

  function syncThemeSeg(segNode, pref) {
    if (!segNode) return;
    const order = ["system", "light", "dark"];
    const idx = Math.max(0, order.indexOf(pref));
    segNode.dataset.idx = String(idx);
    for (const btn of segNode.querySelectorAll("button[data-theme-choice]")) {
      btn.setAttribute("aria-selected", String(btn.dataset.themeChoice === pref));
    }
  }

  function renderThemeToggleIcon(pref, resolved) {
    if (!el.authThemeToggle) return;
    const svg = el.authThemeToggle.querySelector("svg");
    if (!svg) return;
    const ns = "http://www.w3.org/2000/svg";
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    if (pref === "light" || (pref === "system" && resolved === "light")) {
      const c = document.createElementNS(ns, "circle");
      c.setAttribute("cx", "12");
      c.setAttribute("cy", "12");
      c.setAttribute("r", "4");
      const p = document.createElementNS(ns, "path");
      p.setAttribute("d", "M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41");
      svg.appendChild(c);
      svg.appendChild(p);
    } else {
      const p = document.createElementNS(ns, "path");
      p.setAttribute("d", "M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z");
      svg.appendChild(p);
    }
    const label = pref === "system" ? `Theme: System (${resolved})` : `Theme: ${pref === "dark" ? "Dark" : "Light"}`;
    el.authThemeToggle.title = label;
    el.authThemeToggle.setAttribute("aria-label", label);
  }

  function applyTheme(pref, persist) {
    const clean = pref === "light" || pref === "dark" ? pref : "system";
    state.themePref = clean;
    if (persist) {
      storageSet(window.localStorage, THEME_KEY, clean);
    }
    const resolved = resolveTheme(clean);
    document.documentElement.dataset.theme = resolved;
    if (el.metaThemeColor) {
      const bgVal = getComputedStyle(document.documentElement).getPropertyValue("--bg").trim();
      if (bgVal) el.metaThemeColor.setAttribute("content", bgVal);
    }
    renderThemeToggleIcon(clean, resolved);
    syncThemeSeg(el.profileThemeSeg, clean);
  }

  function initThemeControls() {
    const saved = storageGet(window.localStorage, THEME_KEY) || "system";
    applyTheme(saved, false);
    if (el.authThemeToggle) {
      el.authThemeToggle.addEventListener("click", () => {
        const current = resolveTheme(state.themePref);
        const next = current === "dark" ? "light" : "dark";
        applyTheme(next, true);
      });
    }
    if (el.profileThemeSeg) {
      for (const btn of el.profileThemeSeg.querySelectorAll("button[data-theme-choice]")) {
        btn.addEventListener("click", () => applyTheme(btn.dataset.themeChoice, true));
      }
    }
    if (state.darkQuery) {
      const listener = () => {
        if (state.themePref === "system") {
          applyTheme("system", false);
        }
      };
      if (state.darkQuery.addEventListener) {
        state.darkQuery.addEventListener("change", listener);
      } else if (state.darkQuery.addListener) {
        state.darkQuery.addListener(listener);
      }
    }
  }

  function fmtDur(sec) {
    const t = Math.max(0, Math.floor(sec));
    const h = Math.floor(t / 3600);
    const m = Math.floor((t % 3600) / 60);
    const s = t % 60;
    const pad = (n) => String(n).padStart(2, "0");
    return h > 0 ? `${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(m)}m ${pad(s)}s`;
  }

  function fmtMsgTime(epochSec) {
    if (!epochSec) return "";
    const d = new Date(epochSec * 1000);
    const now = new Date();
    const sameDay =
      d.getFullYear() === now.getFullYear() &&
      d.getMonth() === now.getMonth() &&
      d.getDate() === now.getDate();
    if (sameDay) {
      return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    }
    return d.toLocaleDateString([], { month: "short", day: "numeric" });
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
    let data;
    try {
      data = await resp.json();
    } catch (_e) {
      data = { ok: false, message: "Server connection error." };
    }
    if (!data || typeof data !== "object") {
      data = { ok: false, message: "Server connection error." };
    }
    data._httpStatus = resp.status;
    return data;
  }

  function clearAuthFields() {
    el.authUser.value = "";
    el.authPass.value = "";
    el.authConfirm.value = "";
    el.authPass.type = "password";
    el.authConfirm.type = "password";
    if (el.togglePassBtn) {
      el.togglePassBtn.textContent = "Show";
      el.togglePassBtn.setAttribute("aria-pressed", "false");
      el.togglePassBtn.setAttribute("aria-label", "Show password");
    }
  }

  function setAuthMode(reg) {
    state.isRegister = reg;
    el.authSeg.classList.toggle("is-second", reg);
    el.tabSignIn.setAttribute("aria-selected", String(!reg));
    el.tabRegister.setAttribute("aria-selected", String(reg));
    if (el.authConfirmWrap) {
      el.authConfirmWrap.classList.toggle("hidden", !reg);
    } else {
      el.authConfirm.classList.toggle("hidden", !reg);
    }
    el.authConfirm.required = reg;
    el.authPass.autocomplete = "new-password";
    el.authSubmit.textContent = reg ? "Create account" : "Sign in";
    clearAuthFields();
    setStatus(el.authStatus, "", "muted");
  }

  function isNearBottom(node) {
    return node.scrollHeight - node.scrollTop - node.clientHeight < 60;
  }

  function fmtBubbleTime(epochSec) {
    const ms = epochSec ? Number(epochSec) * 1000 : Date.now();
    return new Date(ms).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }

  function dateMetaFor(epochSec) {
    const ms = epochSec ? Number(epochSec) * 1000 : Date.now();
    const d = new Date(ms);
    const key = `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
    const now = new Date();
    const todayKey = `${now.getFullYear()}-${now.getMonth()}-${now.getDate()}`;
    const yest = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
    const yestKey = `${yest.getFullYear()}-${yest.getMonth()}-${yest.getDate()}`;
    let label;
    if (key === todayKey) {
      label = "Today";
    } else if (key === yestKey) {
      label = "Yesterday";
    } else {
      label = d.toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" });
    }
    return { key, label };
  }

  function removeEmptyState() {
    const empty = el.msgList.querySelector(".msg-empty");
    if (empty) empty.remove();
  }

  function ensureDateSeparator(epochSec) {
    const meta = dateMetaFor(epochSec);
    if (state.lastRenderedDateKey === meta.key) return;
    state.lastRenderedDateKey = meta.key;
    const sep = document.createElement("div");
    sep.className = "msg-date-sep";
    sep.textContent = meta.label;
    el.msgList.appendChild(sep);
  }

  function clearMessagesPane() {
    state.renderedMsgIds.clear();
    state.lastRenderedDateKey = "";
    el.msgList.textContent = "";
    const spacer = document.createElement("div");
    spacer.className = "msg-spacer";
    el.msgList.appendChild(spacer);
    const empty = document.createElement("div");
    empty.className = "msg-empty muted";
    empty.textContent = "No messages yet. Say hello to start the conversation.";
    el.msgList.appendChild(empty);
  }

  function canDeleteMessage(mine, role) {
    if (mine || state.role === "admin") return true;
    return state.role === "moderator" && String(role || "user").toLowerCase() !== "admin";
  }

  function removeMessageNode(msgId) {
    const numId = Number(msgId || 0);
    if (!numId) return;
    state.renderedMsgIds.delete(numId);
    const node = el.msgList.querySelector(`.msg-item[data-msg-id="${numId}"]`);
    if (node) {
      node.remove();
    }
    renderSeenIndicator();
  }

  async function deleteSingleMessage(msgId, btn) {
    if (!state.sid || !msgId) return;
    if (btn) btn.disabled = true;
    const res = await api("/api/chat/delete", {
      sid: state.sid,
      room: state.activeRoom,
      msg_id: msgId
    });
    if (res.ok) {
      removeMessageNode(msgId);
      refreshRooms();
    } else {
      if (btn) btn.disabled = false;
      appendSystemPill(res.message || "Could not delete message.", true, true);
    }
  }

  function appendChatBubble(sender, role, text, mine, animate, msgId, epochSec) {
    const numId = Number(msgId || 0);
    if (numId > 0) {
      if (state.renderedMsgIds.has(numId)) return;
      state.renderedMsgIds.add(numId);
    }
    const stick = isNearBottom(el.msgList);
    removeEmptyState();
    ensureDateSeparator(epochSec);
    const item = document.createElement("div");
    item.className = "msg-item " + (mine ? "mine" : "other") + (animate ? " in" : "");
    if (numId > 0) {
      item.dataset.msgId = String(numId);
    }

    const head = document.createElement("div");
    head.className = "msg-head";

    const tStr = fmtBubbleTime(epochSec);
    const who = document.createElement("div");
    who.className = "msg-who";
    const whoName = mine ? "You" : (role && role !== "user" ? `${sender}, ${role}` : sender);
    who.textContent = `${whoName}, ${tStr}`;
    head.appendChild(who);

    if (numId > 0 && canDeleteMessage(mine, role)) {
      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "msg-del-btn";
      delBtn.textContent = "Delete";
      delBtn.setAttribute("aria-label", "Delete message");
      delBtn.addEventListener("click", () => deleteSingleMessage(numId, delBtn));
      head.appendChild(delBtn);
    }

    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";
    bubble.textContent = text;

    item.appendChild(head);
    item.appendChild(bubble);
    el.msgList.appendChild(item);

    while (el.msgList.children.length > 501) {
      el.msgList.removeChild(el.msgList.children[1]);
    }
    if (stick || mine) {
      el.msgList.scrollTop = el.msgList.scrollHeight;
    }
  }

  function renderSeenIndicator() {
    for (const old of Array.from(el.msgList.querySelectorAll(".msg-receipt"))) {
      old.remove();
    }
    const mineNodes = Array.from(el.msgList.querySelectorAll(".msg-item.mine[data-msg-id]"));
    if (!mineNodes.length) return;
    const lastMine = mineNodes[mineNodes.length - 1];
    const latestId = Number(lastMine.dataset.msgId || 0);
    if (!latestId) return;

    const selfLower = state.user.toLowerCase();
    const readers = Object.entries(state.roomReadBy || {})
      .filter(([u, rid]) => u.toLowerCase() !== selfLower && Number(rid || 0) >= latestId)
      .map(([u]) => u)
      .sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()));

    const stick = isNearBottom(el.msgList);
    const receipt = document.createElement("div");
    receipt.className = "msg-receipt" + (readers.length ? " seen" : "");
    if (!readers.length) {
      receipt.textContent = "Sent";
    } else if (state.activeRoom.startsWith("dm:")) {
      receipt.textContent = "Seen";
    } else {
      receipt.textContent =
        readers.length <= 3
          ? `Seen by ${readers.join(", ")}`
          : `Seen by ${readers.slice(0, 2).join(", ")} +${readers.length - 2}`;
    }
    lastMine.after(receipt);
    if (stick) {
      el.msgList.scrollTop = el.msgList.scrollHeight;
    }
  }

  function appendSystemPill(text, isWarn, animate, msgId, epochSec) {
    const numId = Number(msgId || 0);
    if (numId > 0) {
      if (state.renderedMsgIds.has(numId)) return;
      state.renderedMsgIds.add(numId);
    }
    const stick = isNearBottom(el.msgList);
    removeEmptyState();
    if (epochSec) {
      ensureDateSeparator(epochSec);
    }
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

  function roomPreviewText(room) {
    const lm = room.last_message;
    if (!lm) return "No messages yet";
    if (lm.is_system) return lm.text || "";
    const sender = lm.sender || "";
    if (sender.toLowerCase() === state.user.toLowerCase()) {
      return `You: ${lm.text || ""}`;
    }
    if (room.kind === "dm") {
      return lm.text || "";
    }
    return sender ? `${sender}: ${lm.text || ""}` : (lm.text || "");
  }

  function buildChatRow(room) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chat-row";
    btn.dataset.room = room.id;

    const avWrap = document.createElement("div");
    avWrap.className = "av-wrap";
    const av = document.createElement("span");
    av.className = "av";
    const dot = document.createElement("span");
    dot.className = "online-dot hidden";
    avWrap.appendChild(av);
    avWrap.appendChild(dot);

    const body = document.createElement("div");
    body.className = "chat-row-body";

    const top = document.createElement("div");
    top.className = "chat-row-top";
    const nameEl = document.createElement("span");
    nameEl.className = "chat-row-name";
    const timeEl = document.createElement("span");
    timeEl.className = "chat-row-time";
    top.appendChild(nameEl);
    top.appendChild(timeEl);

    const bottom = document.createElement("div");
    bottom.className = "chat-row-bottom";
    const previewEl = document.createElement("span");
    previewEl.className = "chat-row-preview";
    const badge = document.createElement("span");
    badge.className = "unread-badge hidden";
    bottom.appendChild(previewEl);
    bottom.appendChild(badge);

    body.appendChild(top);
    body.appendChild(bottom);

    btn.appendChild(avWrap);
    btn.appendChild(body);

    btn.addEventListener("click", () => {
      openConversation(room.id, true);
    });
    return btn;
  }

  function updateChatRow(row, room) {
    const title = room.name || room.id;
    const isSel = room.id === state.activeRoom && (isDesktop() || state.inConversation);
    row.classList.toggle("selected", isSel);
    row.querySelector(".av").textContent = title.slice(0, 1).toUpperCase();
    row.querySelector(".online-dot").classList.toggle("hidden", !(room.kind === "dm" && room.online));
    row.querySelector(".chat-row-name").textContent = title;
    const timeStr = room.last_message && room.last_message.at ? fmtMsgTime(room.last_message.at) : "";
    row.querySelector(".chat-row-time").textContent = timeStr;
    row.querySelector(".chat-row-preview").textContent = roomPreviewText(room);
    const unread = Number(room.unread || 0);
    const badge = row.querySelector(".unread-badge");
    badge.textContent = String(unread);
    badge.classList.toggle("hidden", unread <= 0);
  }

  function renderChatList() {
    const query = (el.chatSearchInput.value || "").trim().toLowerCase();
    const list = state.rooms.length
      ? state.rooms
      : [{ id: "lab", kind: "lab", name: "General", online: true, last_message: null, unread: 0, sort_at: 0 }];

    const filtered = query
      ? list.filter((r) => {
          const nm = (r.name || "").toLowerCase();
          const pv = roomPreviewText(r).toLowerCase();
          return nm.includes(query) || pv.includes(query);
        })
      : list;

    const existing = new Map();
    for (const child of Array.from(el.chatList.children)) {
      if (child.dataset && child.dataset.room) {
        existing.set(child.dataset.room, child);
      } else {
        child.remove();
      }
    }

    const wantedIds = new Set(filtered.map((r) => r.id));
    for (const [rid, node] of existing.entries()) {
      if (!wantedIds.has(rid)) {
        node.remove();
        existing.delete(rid);
      }
    }

    if (!filtered.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No matching chats";
      el.chatList.appendChild(empty);
      return;
    }

    filtered.forEach((room, idx) => {
      let row = existing.get(room.id);
      if (!row) {
        row = buildChatRow(room);
      }
      updateChatRow(row, room);
      const currentAt = el.chatList.children[idx];
      if (currentAt !== row) {
        el.chatList.insertBefore(row, currentAt || null);
      }
    });
  }

  function closeConvMenu() {
    if (el.convMenu) el.convMenu.classList.add("hidden");
    if (el.convMenuBtn) el.convMenuBtn.setAttribute("aria-expanded", "false");
  }

  function hideDeleteChatConfirm() {
    el.deleteChatConfirm.classList.add("hidden");
  }

  function updateDeleteChatButton() {
    const rid = state.activeRoom;
    let canAction = false;
    if (rid === "lab") {
      canAction = state.role === "admin";
      el.deleteChatBtn.textContent = "Clear chat";
    } else if (rid.startsWith("dm:")) {
      canAction = true;
      el.deleteChatBtn.textContent = "Delete chat";
    } else if (rid.startsWith("grp:")) {
      const grp = state.groups.find((g) => g.id === rid);
      canAction = Boolean(
        grp && (state.role === "admin" || String(grp.creator || "").toLowerCase() === state.user.toLowerCase())
      );
      el.deleteChatBtn.textContent = "Delete group";
    }
    if (el.convMenuWrap) {
      el.convMenuWrap.classList.toggle("hidden", !canAction);
    }
    el.deleteChatBtn.classList.toggle("hidden", !canAction);
    if (!canAction) closeConvMenu();
  }

  function updateConvHeader() {
    const rid = state.activeRoom;
    if (rid === "lab") {
      el.convAvatar.textContent = "G";
      el.convOnlineDot.classList.add("hidden");
      el.convTitle.textContent = "General";
      el.convSubtitle.textContent = `${state.onlineUsers.length} online · Public channel`;
      el.chatInput.placeholder = "Message General";
    } else if (rid.startsWith("dm:")) {
      const parts = rid.split(":");
      const selfLower = state.user.trim().toLowerCase();
      const peerKey = parts[1] === selfLower ? parts[2] : parts[1];
      const uFound = state.allUsers.find((u) => u.username.toLowerCase() === peerKey);
      const peerName = uFound ? uFound.username : peerKey;
      const isOn = Boolean(uFound && uFound.online);
      el.convAvatar.textContent = peerName.slice(0, 1).toUpperCase();
      el.convOnlineDot.classList.toggle("hidden", !isOn);
      el.convTitle.textContent = peerName;
      el.convSubtitle.textContent = isOn ? "Online · Direct message" : "Offline · Direct message";
      el.chatInput.placeholder = `Message ${peerName}`;
    } else if (rid.startsWith("grp:")) {
      const grp = state.groups.find((g) => g.id === rid);
      if (!grp) {
        el.convAvatar.textContent = "G";
        el.convOnlineDot.classList.add("hidden");
        el.convTitle.textContent = "Group";
        el.convSubtitle.textContent = "Group chat";
        el.chatInput.placeholder = "Message group";
      } else {
        el.convAvatar.textContent = grp.name.slice(0, 1).toUpperCase();
        el.convOnlineDot.classList.add("hidden");
        el.convTitle.textContent = grp.name;
        el.convSubtitle.textContent = `${grp.member_count} members · Tap for info`;
        el.chatInput.placeholder = `Message ${grp.name}`;
      }
    }
    updateDeleteChatButton();
  }

  function renderConsoleOnlineUsers() {
    if (!el.consoleOnlineList || !el.consoleOnlineCount) return;
    const list = state.onlineUsers || [];
    const count = list.length;
    el.consoleOnlineCount.textContent = count === 1 ? "1 person" : `${count} people`;
    if (el.consoleOnlineSub) {
      el.consoleOnlineSub.textContent = count ? "Connected right now" : "Waiting for connections";
    }
    el.consoleOnlineList.textContent = "";
    if (!count) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No users online yet.";
      el.consoleOnlineList.appendChild(empty);
      return;
    }
    for (const u of list) {
      const row = document.createElement("div");
      row.className = "online-user-row";

      const avWrap = document.createElement("div");
      avWrap.className = "av-wrap";
      const av = document.createElement("span");
      av.className = "av";
      av.textContent = (u.user || "U").slice(0, 1).toUpperCase();
      const dot = document.createElement("span");
      dot.className = "online-dot";
      avWrap.appendChild(av);
      avWrap.appendChild(dot);

      const meta = document.createElement("div");
      meta.className = "online-user-meta";
      const nm = document.createElement("div");
      nm.className = "online-user-name";
      nm.textContent = u.user || "";
      const sub = document.createElement("div");
      sub.className = "muted";
      const modeText = u.user === "Host Admin" ? "this PC" : (u.mode || "web").toUpperCase();
      sub.textContent = `${roleLabel(u.role)}, ${modeText}`;
      meta.appendChild(nm);
      meta.appendChild(sub);

      row.appendChild(avWrap);
      row.appendChild(meta);

      if (u.muted) {
        const badge = document.createElement("span");
        badge.className = "badge warn";
        badge.textContent = "Muted";
        row.appendChild(badge);
      } else {
        const badge = document.createElement("span");
        badge.className = "badge ok";
        badge.textContent = "Online";
        row.appendChild(badge);
      }
      el.consoleOnlineList.appendChild(row);
    }
  }

  function updatePresenceState() {
    let mutedMe = false;
    for (const u of state.onlineUsers) {
      if (u.user.toLowerCase() === state.user.toLowerCase() && u.muted) {
        mutedMe = true;
      }
    }
    el.mutedBanner.textContent = mutedMe ? "You are muted by moderation and cannot send messages." : "";
    el.mutedBanner.classList.toggle("hidden", !mutedMe);
    el.chatInput.disabled = mutedMe;
    el.sendBtn.disabled = mutedMe;

    const initial = (state.user || "A").slice(0, 1).toUpperCase();
    el.myAvatar.textContent = initial;
    if (el.sideAvatar) el.sideAvatar.textContent = initial;
    el.profileAvatar.textContent = initial;
    el.profileName.textContent = state.user || "";
    el.profileMeta.textContent = roleLabel(state.role);
    const activeDur = Date.now() / 1000 - (state.sessionStartedAt || Date.now() / 1000);
    el.profileStatusLine.textContent = mutedMe ? "Muted" : "Online";
    el.profileStatusLine.className = mutedMe ? "err-text" : "ok-text";
    el.profileSinceLine.textContent = `Active ${fmtDur(activeDur)}`;
    renderConsoleOnlineUsers();
    updateConvHeader();
  }

  async function markRoomRead(roomId, lastId) {
    if (!state.sid || !roomId) return;
    const r = state.rooms.find((x) => x.id === roomId);
    if (r) {
      r.unread = 0;
      renderChatList();
    }
    try {
      await api("/api/room/read", { sid: state.sid, room: roomId, last_id: lastId });
    } catch (_e) {}
  }

  async function switchRoom(roomId) {
    state.activeRoom = roomId;
    state.roomReadBy = {};
    hideDeleteChatConfirm();
    saveStoredNav();
    updateConvHeader();
    renderChatList();
    clearMessagesPane();
    if (!state.sid) return false;
    const res = await api(`/api/room/messages?sid=${encodeURIComponent(state.sid)}&room=${encodeURIComponent(roomId)}`);
    if (!res.ok) {
      appendSystemPill(res.message || "Could not load room history.", true, false);
      return false;
    }
    const resolvedRoom = res.room || roomId;
    state.activeRoom = resolvedRoom;
    state.roomReadBy = res.read_by || {};
    clearMessagesPane();
    let maxMsgId = 0;
    for (const ev of res.messages || []) {
      if (ev.id && Number(ev.id) > maxMsgId) {
        maxMsgId = Number(ev.id);
      }
      if (ev.type === "chat") {
        const mine = ev.sender.toLowerCase() === state.user.toLowerCase();
        appendChatBubble(ev.sender, ev.role, ev.body, mine, false, ev.id, ev.at);
      } else if (ev.type === "system") {
        appendSystemPill(ev.text || "", ev.event === "leave" || ev.event === "mod", false, ev.id, ev.at);
      }
    }
    renderSeenIndicator();
    el.msgList.scrollTop = el.msgList.scrollHeight;
    await markRoomRead(resolvedRoom, maxMsgId);
    await refreshRooms();
    return true;
  }

  function updateTabBarVisibility() {
    const hideTab = state.activeView === "chat" && state.inConversation;
    el.appShell.classList.toggle("hide-tabbar", hideTab);
    el.mobileTabBar.classList.toggle("hidden", !state.sid);
  }

  async function openConversation(roomId, pushHistory) {
    state.inConversation = true;
    el.chatView.classList.add("in-conversation");
    updateTabBarVisibility();
    saveStoredNav();
    if (pushHistory && !isDesktop() && window.history && window.history.pushState) {
      const st = window.history.state;
      if (st && st.netchat === "sheet") {
        window.history.replaceState({ netchat: "conv", room: roomId }, "");
      } else if (!st || st.netchat !== "conv") {
        window.history.pushState({ netchat: "conv", room: roomId }, "");
      }
    }
    const ok = await switchRoom(roomId);
    if (!ok && roomId !== "lab") {
      await switchRoom("lab");
    }
    if (isDesktop()) {
      el.chatInput.focus();
    }
  }

  function closeConversation(fromPopstate) {
    hideDeleteChatConfirm();
    state.inConversation = false;
    el.chatView.classList.remove("in-conversation");
    updateTabBarVisibility();
    saveStoredNav();
    renderChatList();
    if (!fromPopstate && window.history && window.history.state && window.history.state.netchat === "conv") {
      window.history.back();
    }
  }

  async function handleRoomCleared(roomId, removed) {
    await refreshRooms();
    if (roomId !== state.activeRoom) return;
    hideDeleteChatConfirm();
    if (removed) {
      if (isDesktop()) {
        await openConversation("lab", false);
      } else {
        state.activeRoom = "lab";
        state.inConversation = false;
        el.chatView.classList.remove("in-conversation");
        updateTabBarVisibility();
        saveStoredNav();
        renderChatList();
      }
    } else {
      clearMessagesPane();
    }
  }

  function renderDmPicker() {
    const q = (el.dmSearchInput.value || "").trim().toLowerCase();
    el.dmPickList.textContent = "";
    const filtered = q
      ? state.allUsers.filter((u) => u.username.toLowerCase().includes(q))
      : state.allUsers;
    if (!filtered.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = state.allUsers.length ? "No matching people" : "No other users registered yet";
      el.dmPickList.appendChild(empty);
      return;
    }
    for (const u of filtered) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "person-row";
      const avWrap = document.createElement("div");
      avWrap.className = "av-wrap";
      const av = document.createElement("span");
      av.className = "av";
      av.textContent = u.username.slice(0, 1).toUpperCase();
      const dot = document.createElement("span");
      dot.className = "online-dot" + (u.online ? "" : " hidden");
      avWrap.appendChild(av);
      avWrap.appendChild(dot);

      const meta = document.createElement("div");
      meta.className = "person-meta";
      const nm = document.createElement("div");
      nm.className = "person-name";
      nm.textContent = u.username;
      const sub = document.createElement("div");
      sub.className = u.online ? "ok-text" : "muted";
      sub.textContent = u.online ? `Online · ${roleLabel(u.role)}` : `Offline · ${roleLabel(u.role)}`;
      meta.appendChild(nm);
      meta.appendChild(sub);

      btn.appendChild(avWrap);
      btn.appendChild(meta);
      btn.addEventListener("click", async () => {
        const rid = dmRoomFor(u.username);
        closeSheet(false, true);
        await openConversation(rid, true);
      });
      el.dmPickList.appendChild(btn);
    }
  }

  function renderGroupMemberChips() {
    const prevChecked = new Set(
      Array.from(el.groupMemberChips.querySelectorAll("input:checked")).map((i) => i.value)
    );
    el.groupMemberChips.textContent = "";
    if (!state.allUsers.length) {
      const empty = document.createElement("div");
      empty.className = "muted";
      empty.textContent = "No other accounts yet.";
      el.groupMemberChips.appendChild(empty);
      return;
    }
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

  function setNewMode(mode) {
    state.newMode = mode;
    const isGroup = mode === "group";
    el.newModeSeg.classList.toggle("is-second", isGroup);
    el.tabNewDm.setAttribute("aria-selected", String(!isGroup));
    el.tabNewGroup.setAttribute("aria-selected", String(isGroup));
    el.newDmSection.classList.toggle("hidden", isGroup);
    el.createGroupForm.classList.toggle("hidden", !isGroup);
    setStatus(el.groupCreateStatus, "", "muted");
    if (isGroup) {
      renderGroupMemberChips();
    } else {
      renderDmPicker();
    }
  }

  function renderGroupInfoSheet() {
    const grp = state.groups.find((g) => g.id === state.activeRoom);
    if (!grp) return;
    el.groupInfoName.textContent = grp.name;
    el.groupInfoMeta.textContent = `${grp.member_count} members`;
    setStatus(el.groupActionStatus, "", "muted");

    const onlineSet = new Set(state.onlineUsers.map((u) => u.user.toLowerCase()));
    el.groupMembersList.textContent = "";
    for (const member of grp.members) {
      const row = document.createElement("div");
      row.className = "person-row";
      const avWrap = document.createElement("div");
      avWrap.className = "av-wrap";
      const av = document.createElement("span");
      av.className = "av";
      av.textContent = member.slice(0, 1).toUpperCase();
      const dot = document.createElement("span");
      dot.className = "online-dot" + (onlineSet.has(member.toLowerCase()) ? "" : " hidden");
      avWrap.appendChild(av);
      avWrap.appendChild(dot);

      const meta = document.createElement("div");
      meta.className = "person-meta";
      const nm = document.createElement("div");
      nm.className = "person-name";
      nm.textContent = member.toLowerCase() === state.user.toLowerCase() ? `${member} (you)` : member;
      const sub = document.createElement("div");
      sub.className = onlineSet.has(member.toLowerCase()) ? "ok-text" : "muted";
      sub.textContent = onlineSet.has(member.toLowerCase()) ? "Online" : "Offline";
      meta.appendChild(nm);
      meta.appendChild(sub);

      row.appendChild(avWrap);
      row.appendChild(meta);
      el.groupMembersList.appendChild(row);
    }

    const nonMembers = state.allUsers.filter(
      (u) => !grp.members.some((m) => m.toLowerCase() === u.username.toLowerCase())
    );
    el.groupAddSelect.textContent = "";
    if (!nonMembers.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "All accounts are already members";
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

  function dockPersonActionsCard() {
    if (isDesktop()) {
      if (el.personActionsCard.parentElement !== el.personActionsSlotDesktop) {
        el.personActionsSlotDesktop.appendChild(el.personActionsCard);
      }
      el.personCloseBtn.classList.add("hidden");
    } else {
      if (el.personActionsCard.parentElement !== el.personActionsSlotSheet) {
        el.personActionsSlotSheet.appendChild(el.personActionsCard);
      }
      el.personCloseBtn.classList.remove("hidden");
    }
  }

  function openSheet(name, pushHistory) {
    state.activeSheet = name;
    el.profileSheet.classList.toggle("hidden", name !== "profile");
    el.newSheet.classList.toggle("hidden", name !== "new");
    el.groupInfoSheet.classList.toggle("hidden", name !== "group");
    el.personSheet.classList.toggle("hidden", name !== "person");
    el.bannedSheet.classList.toggle("hidden", name !== "banned");
    if (name === "person") {
      dockPersonActionsCard();
      el.personActionsCard.classList.remove("hidden");
    }
    el.sheetBackdrop.classList.remove("hidden");
    if (pushHistory && window.history && window.history.pushState) {
      if (!window.history.state || window.history.state.netchat !== "sheet") {
        window.history.pushState({ netchat: "sheet", sheet: name }, "");
      }
    }
  }

  function closeSheet(fromPopstate, keepHistoryEntry) {
    const was = state.activeSheet;
    if (!was) return;
    state.activeSheet = "";
    el.sheetBackdrop.classList.add("hidden");
    el.profileSheet.classList.add("hidden");
    el.newSheet.classList.add("hidden");
    el.groupInfoSheet.classList.add("hidden");
    el.personSheet.classList.add("hidden");
    el.bannedSheet.classList.add("hidden");
    if (was === "profile") {
      clearQrBox(el.profileQrImg, el.profileQrBox);
      setStatus(el.profileQrStatus, "", "muted");
    }
    if (was === "person") {
      dockPersonActionsCard();
    }
    if (!fromPopstate && !keepHistoryEntry && window.history && window.history.state && window.history.state.netchat === "sheet") {
      window.history.back();
    }
  }

  async function refreshRooms() {
    if (!state.sid) return;
    const res = await api(`/api/rooms?sid=${encodeURIComponent(state.sid)}`);
    if (!res.ok) return;
    state.allUsers = res.users || [];
    state.dms = res.dms || [];
    state.groups = res.groups || [];
    state.rooms = res.rooms || [];
    renderChatList();
    updateConvHeader();
    if (state.activeSheet === "new") {
      if (state.newMode === "group") renderGroupMemberChips();
      else renderDmPicker();
    }
    if (state.activeSheet === "group") {
      if (!state.groups.some((g) => g.id === state.activeRoom)) {
        closeSheet(false, true);
      } else {
        renderGroupInfoSheet();
      }
    }
    let activeMissing = false;
    if (state.activeRoom.startsWith("grp:")) {
      activeMissing = !state.groups.some((g) => g.id === state.activeRoom);
    } else if (state.activeRoom.startsWith("dm:")) {
      const parts = state.activeRoom.split(":");
      const selfLower = state.user.trim().toLowerCase();
      const peerKey = parts[1] === selfLower ? parts[2] : parts[1];
      activeMissing = !state.allUsers.some((u) => u.username.toLowerCase() === peerKey);
    }
    if (activeMissing) {
      state.activeRoom = "lab";
      if (isDesktop()) {
        await switchRoom("lab");
      } else if (state.inConversation) {
        closeConversation(false);
      } else {
        saveStoredNav();
        renderChatList();
      }
    }
  }

  function renderModSelect() {
    const currentVal = el.modUserSelect.value;
    el.modUserSelect.textContent = "";
    const nowServer = Date.now() / 1000 + state.serverOffset;
    const usersOnly = state.accounts.filter((a) => a.role === "user" && !a.banned);
    if (!usersOnly.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "No regular users available";
      el.modUserSelect.appendChild(opt);
      return;
    }
    for (const acct of usersOnly) {
      const opt = document.createElement("option");
      opt.value = acct.username;
      const flags = [];
      flags.push(acct.online ? "online" : "offline");
      if (acct.suspended_until > nowServer) flags.push("suspended");
      opt.textContent = `${acct.username} (${flags.join(", ")})`;
      el.modUserSelect.appendChild(opt);
    }
    if (currentVal && usersOnly.some((u) => u.username === currentVal)) {
      el.modUserSelect.value = currentVal;
    }
  }

  function makeBadge(text, cls) {
    const sp = document.createElement("span");
    sp.className = "badge" + (cls ? " " + cls : "");
    sp.textContent = text;
    return sp;
  }

  function buildConsolePersonRow(acct, nowServer) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "person-row";
    btn.dataset.user = acct.username;

    const avWrap = document.createElement("div");
    avWrap.className = "av-wrap";
    const av = document.createElement("span");
    av.className = "av";
    av.textContent = acct.username.slice(0, 1).toUpperCase();
    const dot = document.createElement("span");
    dot.className = "online-dot" + (acct.online ? "" : " hidden");
    avWrap.appendChild(av);
    avWrap.appendChild(dot);

    const meta = document.createElement("div");
    meta.className = "person-meta";
    const nameEl = document.createElement("div");
    nameEl.className = "person-name";
    nameEl.textContent = acct.username;
    const badgesEl = document.createElement("div");
    badgesEl.className = "badge-row";

    meta.appendChild(nameEl);
    meta.appendChild(badgesEl);
    btn.appendChild(avWrap);
    btn.appendChild(meta);

    btn.addEventListener("click", () => {
      state.selectedPerson = acct.username;
      state.pendingBanTarget = "";
      el.banConfirmBox.classList.add("hidden");
      setStatus(el.adminActionStatus, "", "muted");
      renderConsolePeople();
      if (!isDesktop()) {
        openSheet("person", true);
      }
    });
    return btn;
  }

  function fillPersonBadges(container, acct, nowServer) {
    container.textContent = "";
    container.appendChild(makeBadge(roleLabel(acct.role), acct.role === "moderator" ? "role" : ""));
    container.appendChild(makeBadge(acct.online ? "Online" : "Offline", acct.online ? "ok" : ""));
    if (acct.banned) {
      container.appendChild(makeBadge("Banned", "warn"));
    }
    if (acct.suspended_until > nowServer) {
      container.appendChild(makeBadge(`Suspended ${fmtDur(acct.suspended_until - nowServer)}`, "warn"));
    }
    if (acct.muted_until > nowServer) {
      container.appendChild(makeBadge(`Muted ${fmtDur(acct.muted_until - nowServer)}`, "warn"));
    }
  }

  function renderBannedSheet() {
    const bannedAll = state.accounts.filter(
      (a) => a.role !== "admin" && a.banned && a.username.toLowerCase() !== state.user.toLowerCase()
    );
    const q = (el.bannedSearchInput.value || "").trim().toLowerCase();
    const filtered = q
      ? bannedAll.filter((a) => a.username.toLowerCase().includes(q))
      : bannedAll;
    el.bannedList.textContent = "";
    if (!bannedAll.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No banned members";
      el.bannedList.appendChild(empty);
      return;
    }
    if (!filtered.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No matching banned members";
      el.bannedList.appendChild(empty);
      return;
    }
    for (const acct of filtered) {
      const row = document.createElement("div");
      row.className = "person-row";
      const avWrap = document.createElement("div");
      avWrap.className = "av-wrap";
      const av = document.createElement("span");
      av.className = "av";
      av.textContent = acct.username.slice(0, 1).toUpperCase();
      avWrap.appendChild(av);

      const meta = document.createElement("div");
      meta.className = "person-meta";
      const nameEl = document.createElement("div");
      nameEl.className = "person-name";
      nameEl.textContent = acct.username;
      const badges = document.createElement("div");
      badges.className = "badge-row";
      badges.appendChild(makeBadge("Banned", "warn"));
      meta.appendChild(nameEl);
      meta.appendChild(badges);

      const unbanBtn = document.createElement("button");
      unbanBtn.type = "button";
      unbanBtn.className = "btn-secondary btn-compact";
      unbanBtn.textContent = "Unban";
      unbanBtn.addEventListener("click", async () => {
        const res = await api("/api/mod", { sid: state.sid, action: "unban", target: acct.username });
        setStatus(el.bannedStatus, res.message || "", res.ok ? "ok" : "err");
        await refreshAccounts();
        await refreshRooms();
      });

      row.appendChild(avWrap);
      row.appendChild(meta);
      row.appendChild(unbanBtn);
      el.bannedList.appendChild(row);
    }
  }

  function renderConsolePeople() {
    dockPersonActionsCard();
    const nowServer = Date.now() / 1000 + state.serverOffset;
    const nonAdmins = state.accounts.filter(
      (a) => a.role !== "admin" && a.username.toLowerCase() !== state.user.toLowerCase()
    );
    const candidates = nonAdmins.filter((a) => !a.banned);
    const bannedCount = nonAdmins.length - candidates.length;
    el.openBannedBtn.textContent = `Banned (${bannedCount})`;
    el.peopleCountBadge.textContent = `${candidates.length} ${candidates.length === 1 ? "account" : "accounts"}`;

    if (state.activeSheet === "banned") {
      renderBannedSheet();
    }

    const q = (el.peopleSearchInput.value || "").trim().toLowerCase();
    const filtered = q
      ? candidates.filter((a) => a.username.toLowerCase().includes(q) || roleLabel(a.role).toLowerCase().includes(q))
      : candidates;

    if (state.selectedPerson && !candidates.some((a) => a.username === state.selectedPerson)) {
      state.selectedPerson = "";
    }
    if (!state.selectedPerson && candidates.length && isDesktop()) {
      state.selectedPerson = candidates[0].username;
    }

    el.peopleList.textContent = "";
    if (!candidates.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No accounts yet";
      el.peopleList.appendChild(empty);
    } else if (!filtered.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No matching accounts";
      el.peopleList.appendChild(empty);
    } else {
      for (const acct of filtered) {
        const row = buildConsolePersonRow(acct, nowServer);
        row.classList.toggle("selected", acct.username === state.selectedPerson);
        fillPersonBadges(row.querySelector(".badge-row"), acct, nowServer);
        el.peopleList.appendChild(row);
      }
    }

    const selAcct = candidates.find((a) => a.username === state.selectedPerson);
    if (!selAcct) {
      el.personActionsCard.classList.add("hidden");
      el.personEmptyHint.classList.remove("hidden");
      el.personEmptyHint.textContent = candidates.length ? "Select a person to manage." : "No accounts yet";
      return;
    }

    el.personEmptyHint.classList.add("hidden");
    el.personActionsCard.classList.remove("hidden");
    el.selectedPersonTitle.textContent = selAcct.username;
    fillPersonBadges(el.selectedPersonBadges, selAcct, nowServer);

    const isSusp = selAcct.suspended_until > nowServer;
    const isMuted = selAcct.muted_until > nowServer;
    const isMod = selAcct.role === "moderator";

    el.adminDurWrap.classList.remove("hidden");
    el.adminModButtons.classList.remove("hidden");

    el.actKickBtn.disabled = false;

    el.actSuspendBtn.textContent = isSusp ? "Unsuspend" : "Suspend";
    el.actSuspendBtn.dataset.action = isSusp ? "unsuspend" : "suspend";

    el.actMuteBtn.textContent = isMuted ? "Unmute" : "Mute";
    el.actMuteBtn.dataset.action = isMuted ? "unmute" : "mute";

    el.actRoleBtn.textContent = isMod ? "Remove mod" : "Give mod";
    el.actRoleBtn.dataset.newRole = isMod ? "user" : "moderator";

    el.actBanBtn.textContent = "Ban";
    el.actBanBtn.dataset.action = "ban";
    el.actBanBtn.className = "btn-danger";
  }

  function applyRoleUI() {
    const isAdmin = state.role === "admin";
    const isMod = state.role === "moderator";

    el.tabConsoleView.classList.toggle("hidden", !isAdmin);
    el.mobTabConsole.classList.toggle("hidden", !isAdmin);
    el.modPanel.classList.toggle("hidden", !isMod);
    el.navIdentity.textContent = state.user || "Account";
    updateTabBarVisibility();

    if (!isAdmin && state.activeView === "console") {
      setActiveView("chat");
    }
    if (isAdmin || isMod) {
      refreshAccounts();
    }
    if (isAdmin) {
      refreshUrls();
    }
    updatePresenceState();
  }

  function setActiveView(view) {
    if (view === "console" && state.role !== "admin") return;
    state.activeView = view;
    saveStoredNav();
    const isConsole = view === "console";
    el.tabChatView.classList.toggle("active", !isConsole);
    el.tabConsoleView.classList.toggle("active", isConsole);
    if (!isConsole) {
      el.tabChatView.setAttribute("aria-current", "page");
      el.tabConsoleView.removeAttribute("aria-current");
    } else {
      el.tabConsoleView.setAttribute("aria-current", "page");
      el.tabChatView.removeAttribute("aria-current");
    }
    el.mobTabChats.classList.toggle("active", !isConsole);
    el.mobTabConsole.classList.toggle("active", isConsole);
    el.chatView.classList.toggle("hidden", isConsole);
    el.consoleView.classList.toggle("hidden", !isConsole);
    updateTabBarVisibility();
  }

  function setConsoleTab(tab) {
    const tabs = ["overview", "people", "lab", "log"];
    const valid = tabs.includes(tab) ? tab : "overview";
    state.consoleTab = valid;
    saveStoredNav();
    el.consoleSeg.dataset.idx = String(tabs.indexOf(valid));
    for (const btn of el.consoleSeg.querySelectorAll("button[data-console-tab]")) {
      btn.setAttribute("aria-selected", String(btn.dataset.consoleTab === valid));
    }
    el.consolePanelOverview.classList.toggle("hidden", valid !== "overview");
    el.consolePanelPeople.classList.toggle("hidden", valid !== "people");
    el.consolePanelLab.classList.toggle("hidden", valid !== "lab");
    el.consolePanelLog.classList.toggle("hidden", valid !== "log");
    if (valid === "people") {
      renderConsolePeople();
    } else if (valid === "log") {
      el.liveLogBox.scrollTop = el.liveLogBox.scrollHeight;
    }
  }

  function setProtoMode(mode) {
    state.protoMode = mode;
    const isUdp = mode === "udp";
    el.protoSeg.classList.toggle("is-second", isUdp);
    el.tabTcpMode.setAttribute("aria-selected", String(!isUdp));
    el.tabUdpMode.setAttribute("aria-selected", String(isUdp));
    el.lossSlider.disabled = !isUdp;
    if (isUdp) {
      el.lossSlider.value = String(state.udpLoss);
      el.lossValue.textContent = `${state.udpLoss}%`;
      el.burstResult.textContent = "UDP can drop packets";
    } else {
      el.lossSlider.value = "0";
      el.lossValue.textContent = "0%";
      el.burstResult.textContent = "TCP delivers every packet";
    }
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

  function renderLogEntries() {
    const q = (el.logFilterInput.value || "").trim().toLowerCase();
    el.clearLogFilterBtn.classList.toggle("hidden", !q);
    el.liveLogBox.textContent = "";
    const filtered = q
      ? state.allLogs.filter((line) => line.toLowerCase().includes(q))
      : state.allLogs;
    if (!filtered.length) {
      const empty = document.createElement("div");
      empty.className = "muted";
      empty.textContent = state.allLogs.length ? "No matching log entries." : "Waiting for server logs...";
      el.liveLogBox.appendChild(empty);
      return;
    }
    for (const line of filtered) {
      const div = document.createElement("div");
      div.className = "log-line";
      div.textContent = line;
      el.liveLogBox.appendChild(div);
    }
    el.liveLogBox.scrollTop = el.liveLogBox.scrollHeight;
  }

  function appendLogLine(line) {
    if (!line) return;
    state.allLogs.push(line);
    if (state.allLogs.length > 250) {
      state.allLogs.splice(0, state.allLogs.length - 250);
    }
    const q = (el.logFilterInput.value || "").trim().toLowerCase();
    if (q && !line.toLowerCase().includes(q)) return;
    if (el.liveLogBox.firstChild && el.liveLogBox.firstChild.className === "muted") {
      el.liveLogBox.textContent = "";
    }
    const stick = isNearBottom(el.liveLogBox);
    const div = document.createElement("div");
    div.className = "log-line";
    div.textContent = line;
    el.liveLogBox.appendChild(div);
    while (el.liveLogBox.children.length > 250) {
      el.liveLogBox.removeChild(el.liveLogBox.firstChild);
    }
    if (stick) {
      el.liveLogBox.scrollTop = el.liveLogBox.scrollHeight;
    }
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

  function clearQrBox(imgEl, boxEl) {
    boxEl.classList.add("hidden");
    if (imgEl.dataset.blobUrl) {
      URL.revokeObjectURL(imgEl.dataset.blobUrl);
      delete imgEl.dataset.blobUrl;
    }
    imgEl.removeAttribute("src");
  }

  async function generatePublicQr(imgEl, boxEl, statusEl, btnEl) {
    if (!state.sid) return;
    btnEl.disabled = true;
    setStatus(statusEl, "Generating QR code...", "muted");
    try {
      const resp = await fetch(`/api/public-qr?sid=${encodeURIComponent(state.sid)}&t=${Date.now()}`, {
        credentials: "same-origin",
        cache: "no-store"
      });
      if (!resp.ok) {
        let msg = "No active public link yet.";
        try {
          const data = await resp.json();
          if (data && data.message) msg = data.message;
        } catch (_e) {}
        clearQrBox(imgEl, boxEl);
        setStatus(statusEl, msg, "err");
        return;
      }
      const blob = await resp.blob();
      clearQrBox(imgEl, boxEl);
      const url = URL.createObjectURL(blob);
      imgEl.dataset.blobUrl = url;
      imgEl.src = url;
      boxEl.classList.remove("hidden");
      setStatus(statusEl, "Public link QR code ready.", "ok");
    } catch (_err) {
      clearQrBox(imgEl, boxEl);
      setStatus(statusEl, "Could not generate QR code.", "err");
    } finally {
      if (btnEl === el.consoleQrBtn) {
        btnEl.disabled = !state.publicUrlActive;
      } else {
        btnEl.disabled = false;
      }
    }
  }

  function setPublicLinkUI(url) {
    if (url) {
      state.publicUrlActive = true;
      el.consolePublicUrlText.textContent = url;
      el.consolePublicUrlText.classList.remove("is-empty");
      el.copyPublicUrlBtn.disabled = false;
      el.publicUrlBtn.textContent = "Public link active";
      el.publicUrlBtn.disabled = true;
      el.consoleQrBtn.disabled = false;
    } else {
      state.publicUrlActive = false;
      el.consolePublicUrlText.textContent = "Not created yet";
      el.consolePublicUrlText.classList.add("is-empty");
      el.copyPublicUrlBtn.disabled = true;
      el.publicUrlBtn.textContent = "Create public link";
      el.publicUrlBtn.disabled = false;
      el.consoleQrBtn.disabled = true;
      clearQrBox(el.consoleQrImg, el.consoleQrBox);
    }
  }

  async function refreshUrls() {
    if (!state.sid || state.role !== "admin") return;
    const res = await api(`/api/urls?sid=${encodeURIComponent(state.sid)}`);
    if (!res.ok) return;
    el.consolePorts.textContent = `Running: TCP ${res.tcp_port}, UDP ${res.udp_port}, web ${res.http_port}`;
    const lan = res.lan_url || res.local_url;
    if (lan) el.consoleUrlText.textContent = lan;
    setPublicLinkUI(res.public_url || "");
  }

  function resetToAuth(msg, isError) {
    const prevSid = state.sid;
    state.sid = "";
    clearStoredSession(prevSid);
    state.user = "";
    state.role = "user";
    state.activeRoom = "lab";
    state.inConversation = false;
    state.onlineUsers = [];
    state.accounts = [];
    state.allUsers = [];
    state.rooms = [];
    state.dms = [];
    state.groups = [];
    state.roomReadBy = {};
    state.allLogs = [];
    state.selectedPerson = "";
    state.pendingBanTarget = "";
    setPublicLinkUI("");
    setStatus(el.urlStatus, "", "muted");
    clearQrBox(el.profileQrImg, el.profileQrBox);
    setStatus(el.profileQrStatus, "", "muted");
    hideDeleteChatConfirm();
    closeSheet(true);
    el.chatView.classList.remove("in-conversation");
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
    if (state.uiTimer) {
      clearInterval(state.uiTimer);
      state.uiTimer = null;
    }
    el.appShell.classList.add("hidden");
    el.authScreen.classList.remove("hidden");
    clearAuthFields();
    setActiveView("chat");
    setStatus(el.authStatus, msg || "", isError ? "err" : "ok");
  }

  async function pollOnce() {
    if (!state.sid || state.pollInFlight) return;
    state.pollInFlight = true;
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
          updatePresenceState();
          needRoomsRefresh = true;
        } else if (ev.type === "rooms_updated") {
          needRoomsRefresh = true;
        } else if (ev.type === "chat") {
          const evRoom = ev.room || "lab";
          const viewingRoom =
            state.activeView === "chat" &&
            evRoom === state.activeRoom &&
            (isDesktop() || state.inConversation);
          if (viewingRoom) {
            const mine = ev.sender.toLowerCase() === state.user.toLowerCase();
            appendChatBubble(ev.sender, ev.role, ev.body, mine, true, ev.id, ev.at);
            renderSeenIndicator();
            if (!mine && ev.id) {
              markRoomRead(evRoom, ev.id);
            }
          }
          needRoomsRefresh = true;
        } else if (ev.type === "read_receipt") {
          if (ev.room === state.activeRoom && ev.user) {
            const prevR = Number(state.roomReadBy[ev.user] || 0);
            state.roomReadBy[ev.user] = Math.max(prevR, Number(ev.last_read_id || 0));
            renderSeenIndicator();
          }
        } else if (ev.type === "chat_deleted") {
          if ((ev.room || "lab") === state.activeRoom) {
            removeMessageNode(ev.msg_id);
          }
          needRoomsRefresh = true;
        } else if (ev.type === "chat_cleared") {
          handleRoomCleared(ev.room || "lab", Boolean(ev.removed));
          needRoomsRefresh = true;
        } else if (ev.type === "system") {
          const evRoom = ev.room || "lab";
          const viewingRoom =
            state.activeView === "chat" &&
            evRoom === state.activeRoom &&
            (isDesktop() || state.inConversation);
          if (viewingRoom) {
            appendSystemPill(ev.text || "", ev.event === "leave" || ev.event === "mod", true, ev.id, ev.at);
          }
          needRoomsRefresh = true;
        } else if (ev.type === "mod_notice") {
          appendSystemPill(ev.text || "", true, true);
        } else if (ev.type === "role_updated") {
          state.role = ev.role || "user";
          applyRoleUI();
          appendSystemPill(ev.message || "Your role was updated.", true, true);
        } else if (ev.type === "accounts_list") {
          refreshAccounts();
        } else if (ev.type === "server_log_history") {
          state.allLogs = (ev.entries || []).slice(-250);
          renderLogEntries();
        } else if (ev.type === "server_log") {
          appendLogLine(ev.entry || "");
        } else if (ev.type === "wire") {
          el.wirePayload.textContent = ev.payload || "";
        } else if (ev.type === "server_urls") {
          const lan = ev.lan_url || ev.local_url;
          if (lan) el.consoleUrlText.textContent = lan;
          if (ev.public_url) {
            setPublicLinkUI(ev.public_url);
            setStatus(el.urlStatus, `Public link ready: ${ev.public_url}`, "ok");
          } else if (state.publicUrlActive) {
            setPublicLinkUI("");
            setStatus(el.urlStatus, "Public link disconnected. Click to create a new link.", "muted");
          }
        } else if (ev.type === "kicked") {
          resetToAuth(`Disconnected: ${ev.reason || "Removed by moderation."}`, true);
          return;
        }
      }
      if (needRoomsRefresh) {
        refreshRooms();
      }
      el.connBadge.textContent = "Connected";
      el.connBadge.className = "ok-text";
    } catch (_err) {
      el.connBadge.textContent = "Reconnecting...";
      el.connBadge.className = "err-text";
    } finally {
      state.pollInFlight = false;
    }
  }

  async function enterSession(sessionData, initialRoom, initialView, initialInChat, initialConsoleTab) {
    const targetRoom = initialRoom || "lab";
    const targetView = initialView === "console" && sessionData.role === "admin" ? "console" : "chat";
    const targetInChat = Boolean(initialInChat);

    state.sid = sessionData.sid;
    state.user = sessionData.user;
    state.role = sessionData.role;
    state.createdAt = sessionData.created_at || 0;
    state.sessionStartedAt = sessionData.joined_at || Date.now() / 1000;
    state.activeView = targetView;
    state.activeRoom = targetRoom;
    state.inConversation = targetInChat;
    state.roomReadBy = {};
    state.allLogs = (sessionData.log_history || []).slice(-250);

    saveStoredSession(state.sid, state.activeRoom, state.activeView, state.inConversation);

    clearAuthFields();
    clearMessagesPane();
    renderLogEntries();

    el.authScreen.classList.add("hidden");
    el.appShell.classList.remove("hidden");
    setProtoMode("tcp");
    applyRoleUI();
    setActiveView(targetView);
    setConsoleTab(initialConsoleTab || "overview");

    if (window.history && window.history.replaceState) {
      if (!targetInChat || isDesktop()) {
        window.history.replaceState({ netchat: "list" }, "");
      } else if (!window.history.state || window.history.state.netchat !== "conv") {
        window.history.replaceState({ netchat: "list" }, "");
      }
    }

    await pollOnce();
    await refreshRooms();

    if (isDesktop() || targetInChat) {
      await openConversation(targetRoom, targetInChat);
    } else {
      el.chatView.classList.remove("in-conversation");
      updateTabBarVisibility();
      renderChatList();
    }

    if (state.pollTimer) {
      clearInterval(state.pollTimer);
    }
    if (state.uiTimer) {
      clearInterval(state.uiTimer);
    }
    state.pollTimer = setInterval(pollOnce, 800);
    state.uiTimer = setInterval(() => {
      updatePresenceState();
      if (state.role === "admin" && state.activeView === "console" && state.consoleTab === "people") {
        renderConsolePeople();
      }
    }, 1000);
  }

  el.tabSignIn.addEventListener("click", () => setAuthMode(false));
  el.tabRegister.addEventListener("click", () => setAuthMode(true));
  if (el.togglePassBtn) {
    el.togglePassBtn.addEventListener("click", () => {
      const shown = el.authPass.type === "text";
      const nextType = shown ? "password" : "text";
      el.authPass.type = nextType;
      el.authConfirm.type = nextType;
      el.togglePassBtn.textContent = shown ? "Show" : "Hide";
      el.togglePassBtn.setAttribute("aria-pressed", String(!shown));
      el.togglePassBtn.setAttribute("aria-label", shown ? "Show password" : "Hide password");
    });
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
      if (p.length < 8) {
        setStatus(el.authStatus, "Password must be at least 8 characters.", "err");
        return;
      }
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

    await enterSession(res, "lab", res.role === "admin" ? "console" : "chat", false, "overview");
  });

  async function doLogout() {
    closeSheet(false);
    if (state.sid) {
      try {
        await api("/api/logout", { sid: state.sid });
      } catch (_e) {}
    }
    el.authPass.value = "";
    resetToAuth("Logged out.", false);
  }

  el.logoutBtn.addEventListener("click", doLogout);

  el.tabChatView.addEventListener("click", () => setActiveView("chat"));
  el.tabConsoleView.addEventListener("click", () => setActiveView("console"));
  el.mobTabChats.addEventListener("click", () => setActiveView("chat"));
  el.mobTabConsole.addEventListener("click", () => setActiveView("console"));

  for (const btn of el.consoleSeg.querySelectorAll("button[data-console-tab]")) {
    btn.addEventListener("click", () => setConsoleTab(btn.dataset.consoleTab));
  }

  el.myAvatarBtn.addEventListener("click", () => {
    updatePresenceState();
    openSheet("profile", true);
  });
  el.navProfileBtn.addEventListener("click", () => {
    updatePresenceState();
    openSheet("profile", true);
  });
  if (el.mobTabAccount) {
    el.mobTabAccount.addEventListener("click", () => {
      updatePresenceState();
      openSheet("profile", true);
    });
  }
  el.profileCloseBtn.addEventListener("click", () => closeSheet(false));

  el.newChatBtn.addEventListener("click", async () => {
    setNewMode("dm");
    el.dmSearchInput.value = "";
    el.groupNameInput.value = "";
    openSheet("new", true);
    await refreshRooms();
    renderDmPicker();
  });
  el.newCloseBtn.addEventListener("click", () => closeSheet(false));
  el.tabNewDm.addEventListener("click", () => setNewMode("dm"));
  el.tabNewGroup.addEventListener("click", () => setNewMode("group"));
  el.dmSearchInput.addEventListener("input", renderDmPicker);

  el.chatSearchInput.addEventListener("input", renderChatList);
  el.peopleSearchInput.addEventListener("input", renderConsolePeople);
  el.logFilterInput.addEventListener("input", renderLogEntries);
  el.clearLogFilterBtn.addEventListener("click", () => {
    el.logFilterInput.value = "";
    renderLogEntries();
  });

  el.convBackBtn.addEventListener("click", () => {
    closeConvMenu();
    closeConversation(false);
  });
  if (el.convMenuBtn) {
    el.convMenuBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = el.convMenu.classList.contains("hidden");
      el.convMenu.classList.toggle("hidden", !willOpen);
      el.convMenuBtn.setAttribute("aria-expanded", String(willOpen));
    });
  }
  document.addEventListener("click", (e) => {
    if (el.convMenu && !el.convMenu.classList.contains("hidden") && !el.convMenuWrap.contains(e.target)) {
      closeConvMenu();
    }
  });
  el.deleteChatBtn.addEventListener("click", () => {
    closeConvMenu();
    const rid = state.activeRoom;
    if (rid === "lab") {
      el.deleteChatConfirmText.textContent = "Clear all messages in General?";
    } else if (rid.startsWith("grp:")) {
      el.deleteChatConfirmText.textContent = "Delete this group for all members?";
    } else {
      el.deleteChatConfirmText.textContent = "Delete this entire conversation?";
    }
    el.deleteChatConfirm.classList.remove("hidden");
  });
  el.confirmDeleteChatNo.addEventListener("click", hideDeleteChatConfirm);
  el.confirmDeleteChatYes.addEventListener("click", async () => {
    const rid = state.activeRoom;
    el.confirmDeleteChatYes.disabled = true;
    const res = await api("/api/room/delete", { sid: state.sid, room: rid });
    el.confirmDeleteChatYes.disabled = false;
    hideDeleteChatConfirm();
    if (!res.ok) {
      appendSystemPill(res.message || "Could not delete chat.", true, true);
      return;
    }
    await handleRoomCleared(rid, Boolean(res.removed));
  });
  el.convTitleBtn.addEventListener("click", async () => {
    if (!state.activeRoom.startsWith("grp:")) return;
    await refreshRooms();
    renderGroupInfoSheet();
    openSheet("group", true);
  });
  el.groupInfoCloseBtn.addEventListener("click", () => closeSheet(false));
  el.personCloseBtn.addEventListener("click", () => closeSheet(false));
  el.openBannedBtn.addEventListener("click", () => {
    setStatus(el.bannedStatus, "", "muted");
    renderBannedSheet();
    openSheet("banned", true);
  });
  el.bannedCloseBtn.addEventListener("click", () => closeSheet(false));
  el.bannedSearchInput.addEventListener("input", renderBannedSheet);

  el.sheetBackdrop.addEventListener("click", (e) => {
    if (e.target === el.sheetBackdrop) {
      closeSheet(false);
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeConvMenu();
      if (state.activeSheet) {
        closeSheet(false);
      }
    }
  });

  window.addEventListener("popstate", (e) => {
    if (state.activeSheet) {
      closeSheet(true);
      return;
    }
    const navKind = e.state && e.state.netchat;
    if (state.inConversation && navKind !== "conv") {
      closeConversation(true);
    }
  });

  window.addEventListener("resize", () => {
    dockPersonActionsCard();
    if (state.sid) {
      renderChatList();
      if (state.role === "admin" && state.activeView === "console" && state.consoleTab === "people") {
        renderConsolePeople();
      }
    }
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
    await refreshRooms();
    closeSheet(false, true);
    if (res.group && res.group.id) {
      await openConversation(res.group.id, true);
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
      if (isDesktop()) {
        closeSheet(false);
        await openConversation("lab", false);
      } else {
        state.activeRoom = "lab";
        closeSheet(false, true);
        state.inConversation = false;
        el.chatView.classList.remove("in-conversation");
        updateTabBarVisibility();
        saveStoredNav();
        renderChatList();
        if (window.history && window.history.state && window.history.state.netchat === "sheet") {
          window.history.go(-2);
        } else {
          closeConversation(false);
        }
      }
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

  el.modKickBtn.addEventListener("click", async () => {
    const target = el.modUserSelect.value;
    if (!target) {
      setStatus(el.modStatus, "Select a user first.", "err");
      return;
    }
    const res = await api("/api/mod", { sid: state.sid, action: "kick", target });
    setStatus(el.modStatus, res.message, res.ok ? "ok" : "err");
    refreshAccounts();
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
      state.udpLoss = Number(el.lossSlider.value);
      el.lossValue.textContent = `${state.udpLoss}%`;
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

  async function copyUrlText(url, label) {
    if (!url) return;
    try {
      await navigator.clipboard.writeText(url);
      setStatus(el.urlStatus, `${label} copied to clipboard.`, "ok");
    } catch (_e) {
      setStatus(el.urlStatus, `Copy this ${label.toLowerCase()}: ${url}`, "muted");
    }
  }

  el.copyUrlBtn.addEventListener("click", () => {
    const url = el.consoleUrlText.textContent.trim();
    if (!url || url === "Loading...") return;
    copyUrlText(url, "LAN link");
  });

  el.copyPublicUrlBtn.addEventListener("click", () => {
    if (!state.publicUrlActive) return;
    const url = el.consolePublicUrlText.textContent.trim();
    copyUrlText(url, "Public link");
  });

  el.publicUrlBtn.addEventListener("click", async () => {
    setStatus(el.urlStatus, "Requesting public link...", "muted");
    const res = await api("/api/public-url", { sid: state.sid });
    if (!res.ok) {
      setStatus(el.urlStatus, res.message || "Could not create public link.", "err");
      return;
    }
    if (res.public_url) {
      setPublicLinkUI(res.public_url);
      setStatus(el.urlStatus, `Public link ready: ${res.public_url}`, "ok");
    } else {
      setStatus(el.urlStatus, res.message || "Creating public link...", "muted");
    }
  });

  el.consoleQrBtn.addEventListener("click", () => {
    generatePublicQr(el.consoleQrImg, el.consoleQrBox, el.urlStatus, el.consoleQrBtn);
  });

  el.profileQrBtn.addEventListener("click", () => {
    generatePublicQr(el.profileQrImg, el.profileQrBox, el.profileQrStatus, el.profileQrBtn);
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
    await refreshAccounts();
    if ((action === "ban" || action === "kick") && res.ok) {
      await refreshRooms();
      if (state.activeSheet === "person") {
        closeSheet(false);
      }
    }
  }

  el.actKickBtn.addEventListener("click", () => runAdminMod("kick"));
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
        const savedView = storageGet(window.sessionStorage, STORE_VIEW) || storageGet(window.localStorage, STORE_VIEW);
        const targetView = savedView || (res.role === "admin" ? "console" : "chat");
        await enterSession(res, stored.room, targetView, stored.inChat, stored.consoleTab);
        return;
      }
      if (res && res._httpStatus === 401 && hadSid) {
        clearStoredSession(stored.sid);
      }
    } catch (_err) {}
    el.authScreen.classList.remove("hidden");
  }

  function syncVisualViewport() {
    if (!window.visualViewport) return;
    const h = Math.round(window.visualViewport.height);
    if (h > 200) {
      document.documentElement.style.setProperty("--vvh", `${h}px`);
    }
    if (document.activeElement === el.chatInput && el.msgList) {
      el.msgList.scrollTop = el.msgList.scrollHeight;
    }
  }

  if (window.visualViewport) {
    syncVisualViewport();
    window.visualViewport.addEventListener("resize", syncVisualViewport);
    window.visualViewport.addEventListener("scroll", syncVisualViewport);
  }

  initThemeControls();
  clearAuthFields();
  setTimeout(() => {
    if (!state.sid && document.activeElement !== el.authUser && document.activeElement !== el.authPass) {
      clearAuthFields();
    }
  }, 50);
  restoreSessionOnLoad();
})();
