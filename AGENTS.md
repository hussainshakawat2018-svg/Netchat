# NetChat Suite: project rules

## What this is
A computer networking lab project: TCP + UDP chat server, Tkinter desktop client, and a browser client served by web_bridge.py on port 8080.

## Hard constraints
- Python 3 standard library only. No pip packages, npm, frameworks, build step or CDN. It must work on a LAN with no internet.
- Web UI is plain HTML, CSS and JavaScript.
- Do not change the TCP/UDP wire protocol, crypto_utils.py, or the desktop client (client.py).
- Keep `python test_suite.py` passing. Run it after every task.
- Every permission check happens on the server. Hiding a button is not security.
- Put user-supplied text into the page with textContent, never innerHTML.
- Browser messages travel as plain HTTP to the server. Never label the web chat "end-to-end encrypted".

## Design source
design/*.dc.html are references for layout and motion only, not colour. Ignore support.js, x-dc, sc-for, sc-if and {{ }} syntax. The names, messages and log lines in them are sample data.

## Tokens
- All colours live in CSS variables on `:root` / `[data-theme="dark"]` and `[data-theme="light"]`, with no hard-coded colours in component rules or JS.
- Dark: bg `#0C111B`, surface `#171F2F`, glass `rgba(255,255,255,.07)`, border `rgba(255,255,255,.12)`, text `#EEF2F8`, muted `#9AA6BC`, primary `#2F6BDE`, ok `#4FD1B5`, danger `#C0382B`.
- Light: bg `#EEF1F6`, surface `#FFFFFF`, glass `rgba(255,255,255,.72)`, border `rgba(15,23,42,.10)`, text `#121826`, muted `#55617A`, primary `#1F5FD1`, ok `#0A6E5A`, danger `#B3261E`, soft shadows.
- Background: two faint orbs (blue `#2F6FE8` and teal `#0F8F84`, 14s alternate). Dark orb opacity `.22`, light `.14`.
- Outgoing bubbles use primary with white text; incoming bubbles use surface.
- Radii: panels 30px, bubbles 24px, avatars 14px, buttons and inputs fully round. Controls at least 44px tall.
- Font: -apple-system, BlinkMacSystemFont, "SF Pro Text", Inter, system-ui, sans-serif.

## Motion
- Press: scale(.93). Hover: translateY(-2px). .35s cubic-bezier(.34,1.8,.5,1).
- Segmented control thumb slides .55s cubic-bezier(.34,1.45,.5,1).
- New message or panel: from opacity 0, translateY(18px) scale(.85); .6s cubic-bezier(.34,1.56,.64,1). Animate only newly added items, never on each poll.
- Animate transform and opacity only. Honour prefers-reduced-motion.
- Fallback: if backdrop-filter is unsupported, use `--surface` instead of glass transparency.
