# NetChat Suite — Computer Networking Project Guide

Built purely with the **Python 3 Standard Library (`socket`, `threading`, `tkinter`, `hashlib`, `hmac`)** with zero external dependencies, combining networking protocols, end-to-end encryption, live presence, user account registration, and role-based moderation.

---

## 1. Features
1. **TCP vs. UDP Mode Switch + Packet Loss Simulation:**
   - Switch live between **TCP Mode (Reliable)** and **UDP Mode (Unreliable)**.
   - In UDP mode, adjust the **UDP Packet Loss Simulation** slider (`0%` – `80%`, default `40%`); in TCP mode, loss is always `0%`.
   - Click **⚡ Send 5 Test Packets (Burst Test)** to send 5 sequential packets—TCP delivers 5/5 reliably, whereas UDP drops packets according to the configured drop rate (`❌ [UDP PACKET LOST]`).
2. **End-to-End Encrypted Chat + Wire Inspector / Wireshark Demo:**
   - Messages are encrypted before leaving the client using **SHA-256 CTR Keystream + HMAC-SHA256** (`ENC$<base64>`) and decrypted on the receiver using the shared **Secret Key** (default `netlab2026`).
   - If two clients use different Secret Keys, decryption fails with an authentication error.
   - The bottom **Wire / Packet Inspector** shows the raw payload actually transmitted on the wire (matching Wireshark): ciphertext `ENC$...` when Encryption is ON, and readable plaintext when Encryption is OFF.
3. **Role-Specific Views After Login (User vs. Admin):**
   - **User View**: Clean **Chat Window** + **👤 My Profile** card (Username, Role, Active/Muted status, Member Since date, Live Session Online duration) + **👥 Online Users** list (plus `🛡️ Moderator Panel` if promoted). Server logs, Wire Inspector, and TCP/UDP test controls are hidden.
   - **Admin View**: Full **Admin Dashboard** showing **📜 Live Server Log (Admin Only)** streamed from the server, **🔍 Wire / Packet Inspector**, **TCP vs UDP Mode + Packet Loss Simulation + Burst Test**, **Encryption ON/OFF + Key**, **👥 Online Users** with quick role buttons, **🛡️ Admin Panel**, and **➕ New Client** to launch another client window on demand.
4. **Single-Window Login & Separate Account Creation Window:**
   - Launching the client opens a single **Login Window** shared by Users and Admin.
   - Only the default **Admin** account exists initially (`admin` / `admin123`)—no pre-created users exist.
   - Clicking **Create New Account** opens a separate **Create User Account** window to register with username and password (stored securely in `users_db.json` using PBKDF2-HMAC-SHA256 salted hashes), then returns to the Login view to sign in.
5. **Admin Panel & Moderator Role (RBAC):**
   - **Admin (`🛡️ Admin Panel`)**: Can **Ban / Unban**, **Mute / Unmute**, **Suspend / Unsuspend** (with selectable duration), and **Give / Remove the Moderator Role** for any chosen user:
     - In **Admin Panel**, pick any user from the **Choose User** dropdown or click a row in the table and click **⭐ Give Moderator Role** (or **👤 Remove Moderator Role**).
     - On the main window's **Online Users** sidebar, Admin can also select any online user and click **⭐ Give Mod** / **👤 Remove Mod**, or right-click a user for quick actions.
     - As soon as a user is granted the Moderator role, **🛡️ Moderator Panel** appears live in their window without reconnecting.
   - **Moderator (`🛡️ Moderator Panel`)**: Can **Suspend / Unsuspend** regular users (cannot ban, mute, change roles, or target staff).
   - Banned or suspended users are kicked immediately and blocked from logging in; muted users stay online and can read messages, but both TCP and UDP sends from them are blocked by the server.

---

## 2. How to Run

### One-Click Single-PC Demo
Double-click `start_demo.bat` or run:
```powershell
python run_demo.py
```
This automatically starts `server.py` (if not already running) and opens a single Login Window. Sign in as `admin` (`admin123`) to access the Admin Dashboard (or click **➕ New Client** inside the Admin toolbar to open a second window for multi-user chat testing), or click **Create New Account** to register a new user.

### Across Two Computers on a LAN (or via Browser URL)
1. **Browser Join URL (No installation needed for other users):**
   - When the server starts, it also starts a built-in Web Chat Server on port `8080`.
   - Log in as `admin` (`admin123`) and look at the **🌐 Shareable Join URL** bar at the top:
     - **Same Wi-Fi / LAN:** Share `http://<your-lan-ip>:8080` (e.g., `http://192.168.0.103:8080`) so anyone on the same network can open it in their phone or laptop browser, create an account, and chat live with desktop clients.
     - **Over the Internet (Anyone Anywhere):** Click **🌍 Create Public URL** in the Admin View (or run `python server.py --public`) to generate a public `https://...lhr.life` link via SSH tunnel and share it with anyone.
2. **Desktop Client over LAN:**
   ```powershell
   python client.py
   ```
   Enter the server's IP in the Login Window's `Server IP` field and sign in (or click **Create New Account**).

### Wireshark Filter (For Lab Demo)
Select the **Adapter for loopback traffic capture** (single PC) or Wi-Fi/Ethernet (LAN) and apply the display filter:
```text
tcp.port == 5000 || udp.port == 5001
```

---

## 3. Viva Q&A
- **Q: How are TCP and UDP used together in this app?**
  - **A:** Authentication, moderation commands, presence updates, and reliable TCP chat run over `SOCK_STREAM` on port `5000`. UDP chat datagrams run over `SOCK_DGRAM` on port `5001` authenticated by a per-session `udp_token`.
- **Q: Why does sending the exact same message twice produce different `ENC$...` ciphertext?**
  - **A:** Each message generates a fresh 8-byte random **Nonce** (`secrets.token_bytes(8)`), ensuring identical plaintexts encrypt to completely different ciphertexts.
- **Q: How are passwords stored and how does Role-Based Access Control (RBAC) work?**
  - **A:** Passwords are hashed with PBKDF2-HMAC-SHA256 and a random 16-byte salt per user. Every moderation command is verified server-side against the authenticated socket's role (`admin` vs `moderator` vs `user`).
