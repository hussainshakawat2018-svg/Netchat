from __future__ import annotations

import argparse
import json
import queue
import socket
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from typing import Any

from auth_store import format_remaining
from crypto_utils import decrypt_message, encrypt_message


def format_duration(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}m {secs:02d}s"


_DURATION_MAP = {
    "1 Minute": 60.0,
    "5 Minutes": 300.0,
    "15 Minutes": 900.0,
    "60 Minutes": 3600.0,
    "Indefinite": 315_360_000.0,
}


class NetChatClientApp:
    def __init__(
        self,
        root: tk.Tk,
        default_host: str = "127.0.0.1",
        default_port: int = 5000,
        default_user: str = "alice",
        default_password: str = "alice123",
        default_key: str = "netlab2026",
        autoconnect: bool = False,
    ) -> None:
        self.root = root
        self.root.title("NetChat Suite — TCP/UDP • Encrypted • Online Status • Moderation")
        self.root.geometry("1040x730")
        self.root.minsize(900, 620)
        self.root.configure(bg="#F3F5F9")

        self.connected = False
        self.tcp_sock: socket.socket | None = None
        self.udp_sock: socket.socket | None = None
        self.server_host = default_host
        self.server_udp_port = default_port + 1
        self.assigned_user = default_user
        self.assigned_role = "user"
        self.udp_token = ""
        self.seq_counter = 0

        self.online_users: list[dict[str, Any]] = []
        self.listbox_usernames: list[str] = []
        self.all_accounts: list[dict[str, Any]] = []
        self.server_clock_offset = 0.0

        self.ui_queue: queue.Queue[tuple[str, Any]] = queue.Queue()

        self.host_var = tk.StringVar(value=default_host)
        self.port_var = tk.StringVar(value=str(default_port))
        self.user_var = tk.StringVar(value=default_user)
        self.password_var = tk.StringVar(value=default_password)
        self.status_var = tk.StringVar(value="● Offline")

        self.proto_var = tk.StringVar(value="TCP")
        self.drop_rate_var = tk.IntVar(value=40)
        self.drop_label_var = tk.StringVar(value="TCP Mode Packet Loss = 0% (Reliable)")

        self.enc_enabled_var = tk.BooleanVar(value=True)
        self.key_var = tk.StringVar(value=default_key)
        self.msg_var = tk.StringVar()

        self.reg_window: tk.Toplevel | None = None
        self.reg_status_var: tk.StringVar | None = None
        self.reg_auto_login_var: tk.BooleanVar | None = None
        self.reg_pending_creds: tuple[str, str] | None = None

        self.staff_window: tk.Toplevel | None = None
        self.staff_tree: ttk.Treeview | None = None
        self.staff_feedback_var: tk.StringVar | None = None
        self.staff_duration_var: tk.StringVar | None = None
        self.staff_target_var: tk.StringVar | None = None
        self.staff_user_combo: ttk.Combobox | None = None

        self._build_ui()
        self._on_protocol_change()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(50, self._process_ui_queue)
        self.root.after(1000, self._refresh_online_timers)

        if autoconnect:
            self.root.after(300, self.connect)

    def _build_ui(self) -> None:
        ui_font = ("Segoe UI", 10)
        bold_font = ("Segoe UI", 10, "bold")
        mono_font = ("Consolas", 9)

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        conn_frame = tk.Frame(self.root, bg="#1E293B", padx=12, pady=8)
        conn_frame.pack(fill=tk.X)

        tk.Label(conn_frame, text="Server:", fg="#E2E8F0", bg="#1E293B", font=ui_font).pack(side=tk.LEFT)
        self.host_entry = tk.Entry(conn_frame, textvariable=self.host_var, width=12, font=ui_font)
        self.host_entry.pack(side=tk.LEFT, padx=(4, 8))

        tk.Label(conn_frame, text="Port:", fg="#E2E8F0", bg="#1E293B", font=ui_font).pack(side=tk.LEFT)
        self.port_entry = tk.Entry(conn_frame, textvariable=self.port_var, width=5, font=ui_font)
        self.port_entry.pack(side=tk.LEFT, padx=(4, 8))

        tk.Label(conn_frame, text="User:", fg="#E2E8F0", bg="#1E293B", font=ui_font).pack(side=tk.LEFT)
        self.user_entry = tk.Entry(conn_frame, textvariable=self.user_var, width=11, font=ui_font)
        self.user_entry.pack(side=tk.LEFT, padx=(4, 8))

        tk.Label(conn_frame, text="Pass:", fg="#E2E8F0", bg="#1E293B", font=ui_font).pack(side=tk.LEFT)
        self.pass_entry = tk.Entry(conn_frame, textvariable=self.password_var, width=11, font=ui_font, show="*")
        self.pass_entry.pack(side=tk.LEFT, padx=(4, 8))

        self.connect_btn = tk.Button(
            conn_frame,
            text="Login & Connect",
            command=self.toggle_connection,
            bg="#2563EB",
            fg="white",
            activebackground="#1D4ED8",
            activeforeground="white",
            font=bold_font,
            relief=tk.FLAT,
            padx=10,
            pady=3,
            cursor="hand2",
        )
        self.connect_btn.pack(side=tk.LEFT, padx=(2, 6))

        self.create_acc_btn = tk.Button(
            conn_frame,
            text="Create Account",
            command=self.open_register_window,
            bg="#0EA5E9",
            fg="white",
            activebackground="#0284C7",
            activeforeground="white",
            font=bold_font,
            relief=tk.FLAT,
            padx=10,
            pady=3,
            cursor="hand2",
        )
        self.create_acc_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.staff_btn = tk.Button(
            conn_frame,
            text="🛡️ Admin Panel",
            command=self.open_staff_panel,
            bg="#F59E0B",
            fg="#0F172A",
            activebackground="#D97706",
            activeforeground="#0F172A",
            font=bold_font,
            relief=tk.FLAT,
            padx=10,
            pady=3,
            cursor="hand2",
        )

        self.status_label = tk.Label(
            conn_frame,
            textvariable=self.status_var,
            fg="#F87171",
            bg="#1E293B",
            font=bold_font,
        )
        self.status_label.pack(side=tk.RIGHT)

        ctrl_frame = tk.Frame(self.root, bg="#E2E8F0", padx=12, pady=8, bd=1, relief=tk.GROOVE)
        ctrl_frame.pack(fill=tk.X)

        proto_box = tk.LabelFrame(ctrl_frame, text="Protocol Mode (TCP vs UDP)", bg="#E2E8F0", font=bold_font, padx=8, pady=4)
        proto_box.pack(side=tk.LEFT, padx=(0, 10), fill=tk.Y)

        tk.Radiobutton(
            proto_box,
            text="TCP Mode (Reliable)",
            variable=self.proto_var,
            value="TCP",
            command=self._on_protocol_change,
            bg="#E2E8F0",
            font=ui_font,
            fg="#1D4ED8",
        ).pack(side=tk.LEFT, padx=(0, 8))

        tk.Radiobutton(
            proto_box,
            text="UDP Mode (Unreliable)",
            variable=self.proto_var,
            value="UDP",
            command=self._on_protocol_change,
            bg="#E2E8F0",
            font=ui_font,
            fg="#C2410C",
        ).pack(side=tk.LEFT)

        loss_box = tk.LabelFrame(ctrl_frame, text="UDP Packet Loss Simulation", bg="#E2E8F0", font=bold_font, padx=8, pady=4)
        loss_box.pack(side=tk.LEFT, padx=(0, 10), fill=tk.Y)

        self.loss_scale = tk.Scale(
            loss_box,
            from_=0,
            to=80,
            orient=tk.HORIZONTAL,
            variable=self.drop_rate_var,
            length=120,
            showvalue=False,
            bg="#E2E8F0",
            highlightthickness=0,
            command=lambda _v: self._on_protocol_change(),
        )
        self.loss_scale.pack(side=tk.LEFT)

        self.loss_info_label = tk.Label(loss_box, textvariable=self.drop_label_var, bg="#E2E8F0", font=("Segoe UI", 9, "bold"))
        self.loss_info_label.pack(side=tk.LEFT, padx=(6, 0))

        enc_box = tk.LabelFrame(ctrl_frame, text="Security (Encryption)", bg="#E2E8F0", font=bold_font, padx=8, pady=4)
        enc_box.pack(side=tk.LEFT, padx=(0, 10), fill=tk.Y)

        tk.Checkbutton(
            enc_box,
            text="🔒 Encryption ON",
            variable=self.enc_enabled_var,
            bg="#E2E8F0",
            font=ui_font,
            fg="#15803D",
        ).pack(side=tk.LEFT, padx=(0, 6))

        tk.Label(enc_box, text="Key:", bg="#E2E8F0", font=ui_font).pack(side=tk.LEFT)
        tk.Entry(enc_box, textvariable=self.key_var, width=10, font=ui_font).pack(side=tk.LEFT, padx=(3, 0))

        self.burst_btn = tk.Button(
            ctrl_frame,
            text="⚡ Send 5 Test Packets\n(Burst Test)",
            command=self.send_burst_test,
            bg="#7C3AED",
            fg="white",
            activebackground="#6D28D9",
            activeforeground="white",
            font=("Segoe UI", 9, "bold"),
            relief=tk.FLAT,
            padx=10,
            pady=4,
            cursor="hand2",
        )
        self.burst_btn.pack(side=tk.RIGHT)

        main_pane = tk.PanedWindow(self.root, orient=tk.HORIZONTAL, bg="#F3F5F9", sashwidth=6)
        main_pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=(8, 4))

        chat_col = tk.Frame(main_pane, bg="#F3F5F9")
        main_pane.add(chat_col, minsize=580, stretch="always")

        self.chat_text = ScrolledText(
            chat_col,
            wrap=tk.WORD,
            state=tk.DISABLED,
            bg="white",
            fg="#0F172A",
            font=ui_font,
            padx=10,
            pady=8,
            relief=tk.SOLID,
            bd=1,
        )
        self.chat_text.pack(fill=tk.BOTH, expand=True)

        self.chat_text.tag_configure("ts", foreground="#64748B", font=("Consolas", 9))
        self.chat_text.tag_configure("tcp_badge", foreground="#1D4ED8", font=("Consolas", 9, "bold"))
        self.chat_text.tag_configure("udp_badge", foreground="#C2410C", font=("Consolas", 9, "bold"))
        self.chat_text.tag_configure("enc_badge", foreground="#15803D", font=("Consolas", 9, "bold"))
        self.chat_text.tag_configure("plain_badge", foreground="#B45309", font=("Consolas", 9, "bold"))
        self.chat_text.tag_configure("role_admin", foreground="#B91C1C", font=("Consolas", 9, "bold"))
        self.chat_text.tag_configure("role_mod", foreground="#7C3AED", font=("Consolas", 9, "bold"))
        self.chat_text.tag_configure("sender", foreground="#0F172A", font=bold_font)
        self.chat_text.tag_configure("body", foreground="#1E293B", font=ui_font)
        self.chat_text.tag_configure("sys_join", foreground="#15803D", font=bold_font)
        self.chat_text.tag_configure("sys_leave", foreground="#DC2626", font=bold_font)
        self.chat_text.tag_configure("sys_mod", foreground="#B45309", font=bold_font)
        self.chat_text.tag_configure("sys_info", foreground="#475569", font=ui_font)
        self.chat_text.tag_configure("drop_warn", foreground="#DC2626", font=bold_font)
        self.chat_text.tag_configure("dec_fail", foreground="#991B1B", font=bold_font)

        input_row = tk.Frame(chat_col, bg="#F3F5F9", pady=6)
        input_row.pack(fill=tk.X)

        self.msg_entry = tk.Entry(input_row, textvariable=self.msg_var, font=("Segoe UI", 11), relief=tk.SOLID, bd=1)
        self.msg_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=5, padx=(0, 8))
        self.msg_entry.bind("<Return>", lambda _e: self.send_message())

        self.send_btn = tk.Button(
            input_row,
            text="Send",
            command=self.send_message,
            bg="#0F766E",
            fg="white",
            activebackground="#115E59",
            activeforeground="white",
            font=bold_font,
            relief=tk.FLAT,
            padx=16,
            pady=6,
            cursor="hand2",
        )
        self.send_btn.pack(side=tk.RIGHT)

        sidebar = tk.Frame(main_pane, bg="white", bd=1, relief=tk.SOLID)
        main_pane.add(sidebar, minsize=270)

        self.online_header_var = tk.StringVar(value="👥 Online Users (0)")
        tk.Label(
            sidebar,
            textvariable=self.online_header_var,
            bg="#0F172A",
            fg="white",
            font=bold_font,
            pady=8,
            padx=10,
            anchor="w",
        ).pack(fill=tk.X)

        self.users_listbox = tk.Listbox(
            sidebar,
            bg="white",
            fg="#0F172A",
            font=ui_font,
            bd=0,
            highlightthickness=0,
            activestyle="none",
            selectbackground="#E2E8F0",
            selectforeground="#0F172A",
        )
        self.users_listbox.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        self.users_listbox.bind("<Button-3>", self._on_users_right_click)

        self.sidebar_footer = tk.Label(
            sidebar,
            text="Default Accounts:\nadmin / admin123  (Admin)\nmod / mod123  (Moderator)\nalice / alice123  (User)",
            bg="#F8FAFC",
            fg="#475569",
            font=("Segoe UI", 8),
            justify=tk.LEFT,
            pady=6,
            padx=8,
        )
        self.sidebar_footer.pack(fill=tk.X, side=tk.BOTTOM)

        self.quick_role_frame = tk.Frame(sidebar, bg="#EEF2FF", padx=8, pady=6)
        tk.Label(
            self.quick_role_frame,
            text="Admin Quick Role (Select user above):",
            bg="#EEF2FF",
            fg="#1E1B4B",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))
        qbtn_row = tk.Frame(self.quick_role_frame, bg="#EEF2FF")
        qbtn_row.pack(fill=tk.X)
        tk.Button(
            qbtn_row,
            text="⭐ Give Mod",
            command=lambda: self._quick_role_from_listbox("moderator"),
            bg="#4F46E5",
            fg="white",
            font=("Segoe UI", 8, "bold"),
            relief=tk.FLAT,
            padx=8,
            pady=3,
            cursor="hand2",
        ).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 3))
        tk.Button(
            qbtn_row,
            text="👤 Remove Mod",
            command=lambda: self._quick_role_from_listbox("user"),
            bg="#475569",
            fg="white",
            font=("Segoe UI", 8, "bold"),
            relief=tk.FLAT,
            padx=8,
            pady=3,
            cursor="hand2",
        ).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(3, 0))

        wire_frame = tk.LabelFrame(
            self.root,
            text="🔍 Wire / Packet Inspector (Live payload on the wire — matches Wireshark capture)",
            bg="#F3F5F9",
            font=bold_font,
            padx=8,
            pady=4,
        )
        wire_frame.pack(fill=tk.X, padx=10, pady=(0, 8))

        wire_top = tk.Frame(wire_frame, bg="#F3F5F9")
        wire_top.pack(fill=tk.X)

        tk.Label(
            wire_top,
            text="When Encryption is ON, body shows 'ENC$...' ciphertext; when OFF, plaintext is visible.",
            bg="#F3F5F9",
            fg="#475569",
            font=("Segoe UI", 8),
        ).pack(side=tk.LEFT)

        tk.Button(
            wire_top,
            text="Clear Wire Log",
            command=self._clear_wire_log,
            bg="#CBD5E1",
            fg="#0F172A",
            font=("Segoe UI", 8),
            relief=tk.FLAT,
            padx=8,
        ).pack(side=tk.RIGHT)

        self.wire_text = ScrolledText(
            wire_frame,
            height=5,
            wrap=tk.NONE,
            state=tk.DISABLED,
            bg="#0F172A",
            fg="#38BDF8",
            font=mono_font,
            padx=8,
            pady=4,
        )
        self.wire_text.pack(fill=tk.X, pady=(4, 0))
        self.wire_text.tag_configure("tx", foreground="#38BDF8")
        self.wire_text.tag_configure("rx", foreground="#4ADE80")
        self.wire_text.tag_configure("drop", foreground="#F87171")

        self._append_system(
            "Welcome! Enter your credentials and click 'Login & Connect', or click 'Create Account'.",
            "sys_info",
        )

    def _on_protocol_change(self) -> None:
        if self.proto_var.get() == "UDP":
            self.loss_scale.configure(state=tk.NORMAL)
            rate = self.drop_rate_var.get()
            self.drop_label_var.set(f"Packet Loss: {rate}%")
            self.loss_info_label.configure(fg="#C2410C")
        else:
            self.loss_scale.configure(state=tk.DISABLED)
            self.drop_label_var.set("TCP Mode Packet Loss = 0% (Reliable)")
            self.loss_info_label.configure(fg="#1D4ED8")

    def open_register_window(self) -> None:
        if self.reg_window is not None and self.reg_window.winfo_exists():
            self.reg_window.lift()
            self.reg_window.focus_force()
            return

        win = tk.Toplevel(self.root)
        win.title("Create User Account")
        win.geometry("400x310")
        win.resizable(False, False)
        win.configure(bg="#F8FAFC")
        win.transient(self.root)
        win.grab_set()
        self.reg_window = win

        ui_font = ("Segoe UI", 10)
        bold_font = ("Segoe UI", 10, "bold")

        tk.Label(
            win,
            text="Create New NetChat Account",
            bg="#1E293B",
            fg="white",
            font=("Segoe UI", 11, "bold"),
            pady=10,
        ).pack(fill=tk.X)

        form = tk.Frame(win, bg="#F8FAFC", padx=20, pady=14)
        form.pack(fill=tk.BOTH, expand=True)

        u_var = tk.StringVar()
        p1_var = tk.StringVar()
        p2_var = tk.StringVar()
        show_var = tk.BooleanVar(value=False)
        auto_login_var = tk.BooleanVar(value=True)
        status_var = tk.StringVar(value="Username: 3-24 chars | Password: min 4 chars")
        self.reg_status_var = status_var
        self.reg_auto_login_var = auto_login_var

        tk.Label(form, text="Username:", bg="#F8FAFC", font=bold_font).grid(row=0, column=0, sticky="w", pady=5)
        u_entry = tk.Entry(form, textvariable=u_var, width=26, font=ui_font)
        u_entry.grid(row=0, column=1, pady=5, padx=(8, 0))
        u_entry.focus_set()

        tk.Label(form, text="Password:", bg="#F8FAFC", font=bold_font).grid(row=1, column=0, sticky="w", pady=5)
        p1_entry = tk.Entry(form, textvariable=p1_var, width=26, font=ui_font, show="*")
        p1_entry.grid(row=1, column=1, pady=5, padx=(8, 0))

        tk.Label(form, text="Confirm Password:", bg="#F8FAFC", font=bold_font).grid(row=2, column=0, sticky="w", pady=5)
        p2_entry = tk.Entry(form, textvariable=p2_var, width=26, font=ui_font, show="*")
        p2_entry.grid(row=2, column=1, pady=5, padx=(8, 0))

        def toggle_pw() -> None:
            ch = "" if show_var.get() else "*"
            p1_entry.configure(show=ch)
            p2_entry.configure(show=ch)

        tk.Checkbutton(
            form,
            text="Show Passwords",
            variable=show_var,
            command=toggle_pw,
            bg="#F8FAFC",
            font=("Segoe UI", 9),
        ).grid(row=3, column=1, sticky="w", padx=(8, 0), pady=(2, 0))

        tk.Checkbutton(
            form,
            text="Auto-login after creating account",
            variable=auto_login_var,
            bg="#F8FAFC",
            font=("Segoe UI", 9),
        ).grid(row=4, column=1, sticky="w", padx=(8, 0), pady=(2, 8))

        status_lbl = tk.Label(form, textvariable=status_var, bg="#F8FAFC", fg="#475569", font=("Segoe UI", 9), wraplength=350)
        status_lbl.grid(row=5, column=0, columnspan=2, pady=(4, 10))

        def submit_register() -> None:
            uname = u_var.get().strip()
            pwd1 = p1_var.get()
            pwd2 = p2_var.get()
            if not uname:
                status_var.set("Please enter a username.")
                status_lbl.configure(fg="#DC2626")
                return
            if len(pwd1) < 4:
                status_var.set("Password must be at least 4 characters long.")
                status_lbl.configure(fg="#DC2626")
                return
            if pwd1 != pwd2:
                status_var.set("Passwords do not match.")
                status_lbl.configure(fg="#DC2626")
                return

            host = self.host_var.get().strip() or "127.0.0.1"
            try:
                port = int(self.port_var.get().strip())
            except ValueError:
                status_var.set("Invalid TCP Port on main window.")
                status_lbl.configure(fg="#DC2626")
                return

            status_var.set("Creating account on server...")
            status_lbl.configure(fg="#2563EB")
            self.reg_pending_creds = (uname, pwd1)
            threading.Thread(
                target=self._register_worker,
                args=(host, port, uname, pwd1),
                daemon=True,
            ).start()

        btn_row = tk.Frame(form, bg="#F8FAFC")
        btn_row.grid(row=6, column=0, columnspan=2)

        tk.Button(
            btn_row,
            text="Create Account",
            command=submit_register,
            bg="#0EA5E9",
            fg="white",
            font=bold_font,
            relief=tk.FLAT,
            padx=16,
            pady=5,
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=6)

        tk.Button(
            btn_row,
            text="Cancel",
            command=win.destroy,
            bg="#CBD5E1",
            fg="#0F172A",
            font=ui_font,
            relief=tk.FLAT,
            padx=14,
            pady=5,
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=6)

        p2_entry.bind("<Return>", lambda _e: submit_register())

    def _register_worker(self, host: str, port: int, username: str, password: str) -> None:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(4.0)
                s.connect((host, port))
                req = json.dumps({"type": "register", "user": username, "password": password}, ensure_ascii=False)
                s.sendall((req + "\n").encode("utf-8"))
                buf = b""
                while b"\n" not in buf:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                line = buf.split(b"\n", 1)[0].decode("utf-8", errors="replace").strip()
                res = json.loads(line) if line else {"ok": False, "message": "Empty response from server."}
                self.ui_queue.put(("register_result", res))
        except OSError as exc:
            self.ui_queue.put(("register_result", {"ok": False, "message": f"Connection failed: {exc}"}))
        except json.JSONDecodeError:
            self.ui_queue.put(("register_result", {"ok": False, "message": "Invalid response from server."}))
