# Antigravity prompts for NetChat Suite

## Setup (once)
1. Unzip this pack into your `netchat_suite` folder, so AGENTS.md sits beside server.py.
2. Back up the folder, or run `git init` and commit.
3. Open the folder in Antigravity. Use Planning mode and keep review on request, not Turbo.
4. Send one prompt at a time. Read the implementation plan before you press Proceed, and test before the next one.

## Prompt 1: separate the web UI (no visual change)
```
Read AGENTS.md and web_bridge.py. Move the _INDEX_HTML string into web/index.html, web/app.css and web/app.js. Serve them from web_bridge.py using a fixed allowlist of those three files with correct content types, so no path traversal is possible. Keep Cache-Control: no-store. Watch for Python string escapes such as "\\n" that must become "\n" in the .js file. Do not change looks or behaviour. Run test_suite.py.
```

## Prompt 2: glass foundation, sign in, register
```
Read AGENTS.md and design/signin.dc.html. Rewrite web/app.css with the tokens and motion rules as CSS variables and reusable classes (glass panel, button, input, segmented control, avatar, orbs). Rebuild sign in and register as one glass card with a sliding "Sign in / Create account" segmented control, replacing the old modal. Keep the existing API calls, validation and status messages. Enter submits. Visible keyboard focus. Remove all emoji from the UI.
Done when: register then sign in works at 390px and 1280px wide.
```

## Prompt 3: chat screen
```
Read AGENTS.md and design/chat.dc.html. Rebuild the signed-in chat view: left glass sidebar (my profile with role, status, member since, session time; online list; Log out) and the chat panel (own messages right in blue, others left, pill composer). Keep every event type handled in the current app.js, including kicked, mod_notice and role_updated. System events appear as small centred pills. Do not rebuild the whole list on each poll. Auto-scroll only if the user is already at the bottom. Muted users see a disabled composer with the reason. Moderators also get a glass panel with user picker, duration, Suspend and Unsuspend. Below 800px the sidebar stacks under the chat.
Done when: two browser windows can chat, and a promoted user gets the moderator panel live.
```

## Prompt 4: server console backend
```
Read AGENTS.md, server.py and web_bridge.py. Plan first, then add these, with server-side session and role checks:
1. GET /api/urls (admin): the data from _urls_payload().
2. POST /api/public-url (admin): call start_public_tunnel(). Refuse with a clear message while admin can still sign in with admin123.
3. POST /api/password (signed-in user): requires the current password; store with the same hashing as auth_store.py.
4. POST /api/burst (admin): {mode: "tcp"|"udp", loss: 0-80}. A server-side SIMULATION returning five true/false results. TCP is always 5/5; UDP drops each packet with the given probability.
5. A "wire" event, sent to admin web sessions only, holding the latest ENC$ chat payload the server broadcast.
Add tests for each, including refusal for non-admins.
```

## Prompt 5: server console screen
```
Read AGENTS.md and design/console.dc.html. For admins add a "Chat / Console" segmented control. Console contains: status header with LAN URL, Copy link and Create public link; packet lane with TCP/UDP switch, loss slider (0-80, default 40, disabled in TCP), Send 5 test packets and the dot animation driven by /api/burst results, labelled "Simulation"; wire inspector (note that the browser leg is plain HTTP); live server log; people list from /api/accounts. Selecting a person shows the duration picker and only the valid actions: Suspend or Unsuspend, Mute or Unmute, Ban or Unban, Give mod or Remove mod. Ban asks for confirmation inside the page. Add a change-password form. On phones, panels stack and the log scrolls in its own box.
Done when: every action works against a second signed-in browser.
```

## Prompt 6: verify and polish
```
Start the server, then use the browser to test as admin, moderator and user at 390, 768 and 1280px. Compare each screen with design/. Check: no horizontal scroll, no console errors, animations do not replay on polling, reduced motion works, text contrast is at least 4.5:1, scrolling stays smooth with 200 messages. Fix what fails, run test_suite.py, and give me a walkthrough with screenshots.
```

## If something looks off
```
Compare [screen] with design/[file]. List the differences in spacing, radius, blur, colour and motion, then fix only those. Do not change behaviour.
```
