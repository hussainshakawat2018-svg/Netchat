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
design/*.dc.html are visual references. Copy their layout, CSS values and motion. Ignore support.js, x-dc, sc-for, sc-if and {{ }} syntax. The names, messages and log lines in them are sample data.

## Tokens
- Background #081226 with three blurred drifting orbs: #2F6FE8, #0F8F84, #C2503F (14s, alternate).
- Text #F4F8FF, muted #B8C6E3, primary #1466E0, secure/ok #7CF0D6, packet ok #4FE0C2, lost #FF8A72, danger #B83A2A.
- Glass: linear-gradient(160deg, rgba(255,255,255,.14), rgba(255,255,255,.06)); backdrop-filter blur(28px) saturate(180%) plus -webkit- prefix; 1px rgba(255,255,255,.18) border; inset 0 1px 0 rgba(255,255,255,.28) and 0 24px 60px rgba(0,0,0,.32).
- Radii: panels 30px, bubbles 24px, avatars 14px, buttons and inputs fully round. Controls at least 44px tall.
- Font: -apple-system, BlinkMacSystemFont, "SF Pro Text", Inter, system-ui, sans-serif.

## Motion
- Press: scale(.93). Hover: translateY(-2px). .35s cubic-bezier(.34,1.8,.5,1).
- Segmented control thumb slides .55s cubic-bezier(.34,1.45,.5,1).
- New message or panel: from opacity 0, translateY(18px) scale(.85); .6s cubic-bezier(.34,1.56,.64,1). Animate only newly added items, never on each poll.
- Animate transform and opacity only. Honour prefers-reduced-motion.
- Fallback: if backdrop-filter is unsupported, use a solid #17264A panel.
