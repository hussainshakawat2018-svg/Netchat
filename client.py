from __future__ import annotations

import argparse
import json
import queue
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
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
        default_user: str = "",
        default_password: str = "",
        default_key: str = "netlab2026",
        autoconnect: bool = False,
    ) -> None:
        self.root = root
        self.root.configure(bg="#F3F5F9")

        self.connected = False
        self.authenticated = False
        self.tcp_sock: socket.socket | None = None
        self.udp_sock: socket.socket | None = None
        self.server_host = default_host
        self.server_udp_port = default_port + 1
        self.assigned_user = default_user
        self.assigned_role = "user"
        self.account_created_at = 0.0
        self.session_started_at = 0.0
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
        self.endpoint_var = tk.StringVar(value=f"Server: {default_host}:{default_port}")
        self.join_url_var = tk.StringVar(value="http://127.0.0.1:8080")
        self.status_var = tk.StringVar(value="● Offline")
        self.login_status_var = tk.StringVar(value="Enter your credentials and click Login.")

        self.profile_user_var = tk.StringVar(value="Username: —")
        self.profile_role_var = tk.StringVar(value="Role: USER")
        self.profile_state_var = tk.StringVar(value="Status: Active")
        self.profile_joined_var = tk.StringVar(value="Member Since: —")
        self.profile_uptime_var = tk.StringVar(value="Session Online: 00m 00s")

        self.proto_var = tk.StringVar(value="TCP")
        self.drop_rate_var = tk.IntVar(value=40)
        self.drop_label_var = tk.StringVar(value="TCP Mode Packet Loss = 0% (Reliable)")

        self.enc_enabled_var = tk.BooleanVar(value=True)
        self.key_var = tk.StringVar(value=default_key)
        self.msg_var = tk.StringVar()

        self.reg_window: tk.Toplevel | None = None
        self.reg_status_var: tk.StringVar | None = None
        self.reg_status_lbl: tk.Label | None = None
        self.reg_pending_creds: tuple[str, str] | None = None

        self.staff_window: tk.Toplevel | None = None
        self.staff_tree: ttk.Treeview | None = None
        self.staff_feedback_var: tk.StringVar | None = None
        self.staff_duration_var: tk.StringVar | None = None
        self.staff_target_var: tk.StringVar | None = None
        self.staff_user_combo: ttk.Combobox | None = None

        self._build_login_view()
        self._build_app_view()
        self._on_protocol_change()
        self._show_login_view()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(50, self._process_ui_queue)
        self.root.after(1000, self._refresh_online_timers)

        if autoconnect and default_user and default_password:
            self.root.after(300, self.connect)

    def _build_login_view(self) -> None:
        ui_font = ("Segoe UI", 10)
        bold_font = ("Segoe UI", 10, "bold")

        self.login_view = tk.Frame(self.root, bg="#F8FAFC")

        hdr = tk.Frame(self.login_view, bg="#1E293B", padx=18, pady=14)
        hdr.pack(fill=tk.X)
        tk.Label(
            hdr,
            text="NetChat Suite Login",
            bg="#1E293B",
            fg="white",
            font=("Segoe UI", 14, "bold"),
        ).pack(anchor="w")
        tk.Label(
            hdr,
            text="Sign in as User or Admin to continue",
            bg="#1E293B",
            fg="#94A3B8",
            font=("Segoe UI", 9),
        ).pack(anchor="w")

        form = tk.Frame(self.login_view, bg="#F8FAFC", padx=26, pady=18)
        form.pack(fill=tk.BOTH, expand=True)

        tk.Label(form, text="Server IP:", bg="#F8FAFC", font=bold_font).grid(row=0, column=0, sticky="w", pady=6)
        srv_row = tk.Frame(form, bg="#F8FAFC")
        srv_row.grid(row=0, column=1, sticky="ew", pady=6, padx=(8, 0))
        tk.Entry(srv_row, textvariable=self.host_var, width=16, font=ui_font).pack(side=tk.LEFT)
        tk.Label(srv_row, text="Port:", bg="#F8FAFC", font=bold_font).pack(side=tk.LEFT, padx=(10, 4))
        tk.Entry(srv_row, textvariable=self.port_var, width=6, font=ui_font).pack(side=tk.LEFT)

        tk.Label(form, text="Username:", bg="#F8FAFC", font=bold_font).grid(row=1, column=0, sticky="w", pady=6)
        self.login_user_entry = tk.Entry(form, textvariable=self.user_var, width=28, font=ui_font)
        self.login_user_entry.grid(row=1, column=1, sticky="ew", pady=6, padx=(8, 0))

        tk.Label(form, text="Password:", bg="#F8FAFC", font=bold_font).grid(row=2, column=0, sticky="w", pady=6)
        self.login_pass_entry = tk.Entry(form, textvariable=self.password_var, width=28, font=ui_font, show="*")
        self.login_pass_entry.grid(row=2, column=1, sticky="ew", pady=6, padx=(8, 0))

        show_pw = tk.BooleanVar(value=False)

        def toggle_login_pw() -> None:
            self.login_pass_entry.configure(show="" if show_pw.get() else "*")

        tk.Checkbutton(
            form,
            text="Show Password",
            variable=show_pw,
            command=toggle_login_pw,
            bg="#F8FAFC",
            font=("Segoe UI", 9),
        ).grid(row=3, column=1, sticky="w", padx=(8, 0))

        self.login_status_lbl = tk.Label(
            form,
            textvariable=self.login_status_var,
            bg="#F8FAFC",
            fg="#475569",
            font=("Segoe UI", 9),
            wraplength=370,
        )
        self.login_status_lbl.grid(row=4, column=0, columnspan=2, pady=(10, 12))

        self.login_btn = tk.Button(
            form,
            text="Login",
            command=self.connect,
            bg="#2563EB",
            fg="white",
            activebackground="#1D4ED8",
            activeforeground="white",
            font=bold_font,
            relief=tk.FLAT,
            pady=7,
            cursor="hand2",
        )
        self.login_btn.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(0, 14))

        tk.Frame(form, height=1, bg="#CBD5E1").grid(row=6, column=0, columnspan=2, sticky="ew", pady=(0, 12))

        reg_row = tk.Frame(form, bg="#F8FAFC")
        reg_row.grid(row=7, column=0, columnspan=2, sticky="ew")
        tk.Label(reg_row, text="Don't have an account?", bg="#F8FAFC", fg="#334155", font=ui_font).pack(side=tk.LEFT)
        tk.Button(
            reg_row,
            text="Create New Account",
            command=self.open_register_window,
            bg="#0EA5E9",
            fg="white",
            activebackground="#0284C7",
            activeforeground="white",
            font=bold_font,
            relief=tk.FLAT,
            padx=12,
            pady=5,
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        tk.Label(
            form,
            text="Default Admin Account: admin / admin123",
            bg="#F8FAFC",
            fg="#64748B",
            font=("Segoe UI", 8),
        ).grid(row=8, column=0, columnspan=2, pady=(14, 0))

        form.columnconfigure(1, weight=1)
        self.login_pass_entry.bind("<Return>", lambda _e: self.connect())
        self.login_user_entry.bind("<Return>", lambda _e: self.login_pass_entry.focus_set())

    def _build_app_view(self) -> None:
        ui_font = ("Segoe UI", 10)
        bold_font = ("Segoe UI", 10, "bold")
        mono_font = ("Consolas", 9)

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        self.app_view = tk.Frame(self.root, bg="#F3F5F9")

        conn_frame = tk.Frame(self.app_view, bg="#1E293B", padx=12, pady=8)
        conn_frame.pack(fill=tk.X)

        tk.Label(
            conn_frame,
            text="NetChat Suite",
            fg="#38BDF8",
            bg="#1E293B",
            font=("Segoe UI", 11, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 14))

        tk.Label(
            conn_frame,
            textvariable=self.endpoint_var,
            fg="#CBD5E1",
            bg="#1E293B",
            font=ui_font,
        ).pack(side=tk.LEFT, padx=(0, 14))

        self.status_label = tk.Label(
            conn_frame,
            textvariable=self.status_var,
            fg="#4ADE80",
            bg="#1E293B",
            font=bold_font,
        )
        self.status_label.pack(side=tk.LEFT)

        self.logout_btn = tk.Button(
            conn_frame,
            text="Logout",
            command=self.logout,
            bg="#DC2626",
            fg="white",
            activebackground="#B91C1C",
            activeforeground="white",
            font=bold_font,
            relief=tk.FLAT,
            padx=12,
            pady=3,
            cursor="hand2",
        )
        self.logout_btn.pack(side=tk.RIGHT)

        self.spawn_client_btn = tk.Button(
            conn_frame,
            text="➕ New Client",
            command=self.spawn_new_client,
            bg="#334155",
            fg="white",
            activebackground="#475569",
            activeforeground="white",
            font=bold_font,
            relief=tk.FLAT,
            padx=10,
            pady=3,
            cursor="hand2",
        )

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

        self.url_bar = tk.Frame(self.app_view, bg="#DBEAFE", padx=12, pady=6, bd=1, relief=tk.GROOVE)
        tk.Label(
            self.url_bar,
            text="🌐 Shareable Join URL (Other users can open in browser):",
            bg="#DBEAFE",
            fg="#1E3A8A",
            font=bold_font,
        ).pack(side=tk.LEFT, padx=(0, 8))
        self.url_entry = tk.Entry(
            self.url_bar,
            textvariable=self.join_url_var,
            state="readonly",
            font=("Consolas", 10, "bold"),
            fg="#0F172A",
            readonlybackground="white",
            width=42,
        )
        self.url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        tk.Button(
            self.url_bar,
            text="📋 Copy URL",
            command=self._copy_join_url,
            bg="#2563EB",
            fg="white",
            activebackground="#1D4ED8",
            activeforeground="white",
            font=("Segoe UI", 9, "bold"),
            relief=tk.FLAT,
            padx=10,
            pady=3,
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=(0, 6))
        self.public_url_btn = tk.Button(
            self.url_bar,
            text="🌍 Create Public URL",
            command=self._request_public_url,
            bg="#0F766E",
            fg="white",
            activebackground="#115E59",
            activeforeground="white",
            font=("Segoe UI", 9, "bold"),
            relief=tk.FLAT,
            padx=10,
            pady=3,
            cursor="hand2",
        )
        self.public_url_btn.pack(side=tk.LEFT)

        self.ctrl_frame = tk.Frame(self.app_view, bg="#E2E8F0", padx=12, pady=8, bd=1, relief=tk.GROOVE)

        proto_box = tk.LabelFrame(self.ctrl_frame, text="Protocol Mode (TCP vs UDP)", bg="#E2E8F0", font=bold_font, padx=8, pady=4)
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

        loss_box = tk.LabelFrame(self.ctrl_frame, text="UDP Packet Loss Simulation", bg="#E2E8F0", font=bold_font, padx=8, pady=4)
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

        enc_box = tk.LabelFrame(self.ctrl_frame, text="Security (Encryption)", bg="#E2E8F0", font=bold_font, padx=8, pady=4)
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
            self.ctrl_frame,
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

        self.main_pane = tk.PanedWindow(self.app_view, orient=tk.HORIZONTAL, bg="#F3F5F9", sashwidth=6)
        self.main_pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=(8, 6))

        chat_col = tk.Frame(self.main_pane, bg="#F3F5F9")
        self.main_pane.add(chat_col, minsize=520, stretch="always")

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

        self.sidebar = tk.Frame(self.main_pane, bg="white", bd=1, relief=tk.SOLID)
        self.main_pane.add(self.sidebar, minsize=270)

        self.profile_frame = tk.Frame(self.sidebar, bg="#EFF6FF", bd=0)
        tk.Label(
            self.profile_frame,
            text="👤 My Profile",
            bg="#1D4ED8",
            fg="white",
            font=bold_font,
            pady=7,
            padx=10,
            anchor="w",
        ).pack(fill=tk.X)
        prof_body = tk.Frame(self.profile_frame, bg="#EFF6FF", padx=10, pady=8)
        prof_body.pack(fill=tk.X)
        tk.Label(prof_body, textvariable=self.profile_user_var, bg="#EFF6FF", fg="#0F172A", font=bold_font, anchor="w").pack(fill=tk.X, pady=1)
        tk.Label(prof_body, textvariable=self.profile_role_var, bg="#EFF6FF", fg="#1E40AF", font=ui_font, anchor="w").pack(fill=tk.X, pady=1)
        tk.Label(prof_body, textvariable=self.profile_state_var, bg="#EFF6FF", fg="#15803D", font=ui_font, anchor="w").pack(fill=tk.X, pady=1)
        tk.Label(prof_body, textvariable=self.profile_joined_var, bg="#EFF6FF", fg="#475569", font=("Segoe UI", 9), anchor="w").pack(fill=tk.X, pady=1)
        tk.Label(prof_body, textvariable=self.profile_uptime_var, bg="#EFF6FF", fg="#475569", font=("Segoe UI", 9), anchor="w").pack(fill=tk.X, pady=1)

        self.online_header_var = tk.StringVar(value="👥 Online Users (0)")
        self.online_header_lbl = tk.Label(
            self.sidebar,
            textvariable=self.online_header_var,
            bg="#0F172A",
            fg="white",
            font=bold_font,
            pady=8,
            padx=10,
            anchor="w",
        )
        self.online_header_lbl.pack(fill=tk.X)

        self.users_listbox = tk.Listbox(
            self.sidebar,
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
            self.sidebar,
            text="Tip: Online durations update live every second.",
            bg="#F8FAFC",
            fg="#475569",
            font=("Segoe UI", 8),
            justify=tk.LEFT,
            pady=6,
            padx=8,
        )
        self.sidebar_footer.pack(fill=tk.X, side=tk.BOTTOM)

        self.quick_role_frame = tk.Frame(self.sidebar, bg="#EEF2FF", padx=8, pady=6)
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

        self.bottom_console = tk.PanedWindow(self.app_view, orient=tk.HORIZONTAL, bg="#F3F5F9", sashwidth=6)

        srv_log_frame = tk.LabelFrame(
            self.bottom_console,
            text="📜 Live Server Log (Admin Only)",
            bg="#F3F5F9",
            font=bold_font,
            padx=8,
            pady=4,
        )
        self.bottom_console.add(srv_log_frame, minsize=420, stretch="always")

        srv_top = tk.Frame(srv_log_frame, bg="#F3F5F9")
        srv_top.pack(fill=tk.X)
        tk.Label(
            srv_top,
            text="Real-time server activity, logins, drops, and moderation events",
            bg="#F3F5F9",
            fg="#475569",
            font=("Segoe UI", 8),
        ).pack(side=tk.LEFT)
        tk.Button(
            srv_top,
            text="Clear",
            command=self._clear_server_log,
            bg="#CBD5E1",
            fg="#0F172A",
            font=("Segoe UI", 8),
            relief=tk.FLAT,
            padx=8,
        ).pack(side=tk.RIGHT)

        self.server_log_text = ScrolledText(
            srv_log_frame,
            height=6,
            wrap=tk.NONE,
            state=tk.DISABLED,
            bg="#090D16",
            fg="#FDE047",
            font=mono_font,
            padx=8,
            pady=4,
        )
        self.server_log_text.pack(fill=tk.BOTH, expand=True, pady=(4, 0))

        wire_frame = tk.LabelFrame(
            self.bottom_console,
            text="🔍 Wire / Packet Inspector (Matches Wireshark Capture)",
            bg="#F3F5F9",
            font=bold_font,
            padx=8,
            pady=4,
        )
        self.bottom_console.add(wire_frame, minsize=420, stretch="always")

        wire_top = tk.Frame(wire_frame, bg="#F3F5F9")
        wire_top.pack(fill=tk.X)

        tk.Label(
            wire_top,
            text="Encryption ON shows 'ENC$...' ciphertext; OFF shows plaintext.",
            bg="#F3F5F9",
            fg="#475569",
            font=("Segoe UI", 8),
        ).pack(side=tk.LEFT)

        tk.Button(
            wire_top,
            text="Clear",
            command=self._clear_wire_log,
            bg="#CBD5E1",
            fg="#0F172A",
            font=("Segoe UI", 8),
            relief=tk.FLAT,
            padx=8,
        ).pack(side=tk.RIGHT)

        self.wire_text = ScrolledText(
            wire_frame,
            height=6,
            wrap=tk.NONE,
            state=tk.DISABLED,
            bg="#0F172A",
            fg="#38BDF8",
            font=mono_font,
            padx=8,
            pady=4,
        )
        self.wire_text.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
        self.wire_text.tag_configure("tx", foreground="#38BDF8")
        self.wire_text.tag_configure("rx", foreground="#4ADE80")
        self.wire_text.tag_configure("drop", foreground="#F87171")

    def _show_login_view(self, info_msg: str = "", is_error: bool = False) -> None:
        if self.app_view.winfo_manager() == "pack":
            self.app_view.pack_forget()
        self.root.title("NetChat Suite — Login")
        self.root.resizable(False, False)
        self.root.minsize(440, 420)
        self.root.geometry("440x420")
        if self.login_view.winfo_manager() != "pack":
            self.login_view.pack(fill=tk.BOTH, expand=True)

        if info_msg:
            self.login_status_var.set(info_msg)
            self.login_status_lbl.configure(fg="#DC2626" if is_error else "#15803D")
        else:
            self.login_status_var.set("Enter your credentials and click Login.")
            self.login_status_lbl.configure(fg="#475569")

        if self.user_var.get():
            self.login_pass_entry.focus_set()
        else:
            self.login_user_entry.focus_set()

    def _show_app_view(self) -> None:
        if self.login_view.winfo_manager() == "pack":
            self.login_view.pack_forget()
        if self.app_view.winfo_manager() != "pack":
            self.app_view.pack(fill=tk.BOTH, expand=True)
        self.root.resizable(True, True)
        self._apply_role_layout()

    def _apply_role_layout(self) -> None:
        is_admin = self.assigned_role == "admin"

        if is_admin:
            self.root.title(f"NetChat Suite — Admin Panel ({self.assigned_user})")
            self.root.minsize(960, 680)
            self.root.geometry("1140x760")

            if self.profile_frame.winfo_manager() == "pack":
                self.profile_frame.pack_forget()

            if self.ctrl_frame.winfo_manager() != "pack":
                self.ctrl_frame.pack(fill=tk.X, before=self.main_pane)
            if self.url_bar.winfo_manager() != "pack":
                self.url_bar.pack(fill=tk.X, before=self.ctrl_frame)
            if self.bottom_console.winfo_manager() != "pack":
                self.bottom_console.pack(fill=tk.X, padx=10, pady=(0, 8))

            if self.spawn_client_btn.winfo_manager() != "pack":
                self.spawn_client_btn.pack(side=tk.RIGHT, padx=(0, 8))
        else:
            self.proto_var.set("TCP")
            self.enc_enabled_var.set(True)
            self._on_protocol_change()

            role_label = "Moderator" if self.assigned_role == "moderator" else "User"
            self.root.title(f"NetChat Suite — {role_label} Chat ({self.assigned_user})")
            self.root.minsize(780, 540)
            self.root.geometry("880x620")

            if self.url_bar.winfo_manager() == "pack":
                self.url_bar.pack_forget()
            if self.ctrl_frame.winfo_manager() == "pack":
                self.ctrl_frame.pack_forget()
            if self.bottom_console.winfo_manager() == "pack":
                self.bottom_console.pack_forget()
            if self.spawn_client_btn.winfo_manager() == "pack":
                self.spawn_client_btn.pack_forget()

            if self.profile_frame.winfo_manager() != "pack":
                self.profile_frame.pack(fill=tk.X, before=self.online_header_lbl)

        self._update_staff_button()
        self._update_profile_card()

    def _update_profile_card(self) -> None:
        self.profile_user_var.set(f"Username: {self.assigned_user or '—'}")
        self.profile_role_var.set(f"Role: {self.assigned_role.upper()}")

        muted = False
        for entry in self.online_users:
            if str(entry.get("user", "")).lower() == self.assigned_user.lower():
                muted = bool(entry.get("muted"))
                break
        self.profile_state_var.set("Status: 🔇 Muted (Read-only)" if muted else "Status: 🟢 Active")

        if self.account_created_at > 0:
            joined_str = time.strftime("%Y-%m-%d %H:%M", time.localtime(self.account_created_at))
        else:
            joined_str = "—"
        self.profile_joined_var.set(f"Member Since: {joined_str}")

        if self.authenticated and self.session_started_at > 0:
            self.profile_uptime_var.set(f"Session Online: {format_duration(time.time() - self.session_started_at)}")
        else:
            self.profile_uptime_var.set("Session Online: 00m 00s")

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

    def spawn_new_client(self) -> None:
        subprocess.Popen([sys.executable, str(Path(__file__).resolve())], cwd=str(Path(__file__).resolve().parent))

    def _copy_join_url(self) -> None:
        url = self.join_url_var.get().strip()
        if not url:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(url)
        self.root.update()
        self._append_system(f"📋 Copied Join URL: {url}", "sys_info")

    def _request_public_url(self) -> None:
        if not self.connected or self.assigned_role != "admin":
            return
        self.public_url_btn.configure(text="⏳ Creating...", state=tk.DISABLED)
        try:
            self._send_tcp_json({"type": "start_public_url"})
        except OSError:
            self.public_url_btn.configure(text="🌍 Create Public URL", state=tk.NORMAL)

    def open_register_window(self) -> None:
        if self.reg_window is not None and self.reg_window.winfo_exists():
            self.reg_window.lift()
            self.reg_window.focus_force()
            return

        win = tk.Toplevel(self.root)
        win.title("NetChat Suite — Create User Account")
        win.geometry("420x340")
        win.resizable(False, False)
        win.configure(bg="#F8FAFC")
        win.transient(self.root)
        win.grab_set()
        self.reg_window = win

        ui_font = ("Segoe UI", 10)
        bold_font = ("Segoe UI", 10, "bold")

        hdr = tk.Frame(win, bg="#0F172A", padx=16, pady=12)
        hdr.pack(fill=tk.X)
        tk.Label(
            hdr,
            text="Create User Account",
            bg="#0F172A",
            fg="white",
            font=("Segoe UI", 12, "bold"),
        ).pack(anchor="w")
        tk.Label(
            hdr,
            text="Register a new user account to sign in",
            bg="#0F172A",
            fg="#94A3B8",
            font=("Segoe UI", 9),
        ).pack(anchor="w")

        form = tk.Frame(win, bg="#F8FAFC", padx=22, pady=14)
        form.pack(fill=tk.BOTH, expand=True)

        u_var = tk.StringVar()
        p1_var = tk.StringVar()
        p2_var = tk.StringVar()
        show_var = tk.BooleanVar(value=False)
        status_var = tk.StringVar(value="Username: 3-24 chars | Password: min 4 chars")
        self.reg_status_var = status_var

        tk.Label(form, text="Username:", bg="#F8FAFC", font=bold_font).grid(row=0, column=0, sticky="w", pady=6)
        u_entry = tk.Entry(form, textvariable=u_var, width=26, font=ui_font)
        u_entry.grid(row=0, column=1, pady=6, padx=(8, 0))
        u_entry.focus_set()

        tk.Label(form, text="Password:", bg="#F8FAFC", font=bold_font).grid(row=1, column=0, sticky="w", pady=6)
        p1_entry = tk.Entry(form, textvariable=p1_var, width=26, font=ui_font, show="*")
        p1_entry.grid(row=1, column=1, pady=6, padx=(8, 0))

        tk.Label(form, text="Confirm Password:", bg="#F8FAFC", font=bold_font).grid(row=2, column=0, sticky="w", pady=6)
        p2_entry = tk.Entry(form, textvariable=p2_var, width=26, font=ui_font, show="*")
        p2_entry.grid(row=2, column=1, pady=6, padx=(8, 0))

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
        ).grid(row=3, column=1, sticky="w", padx=(8, 0), pady=(2, 4))

        status_lbl = tk.Label(form, textvariable=status_var, bg="#F8FAFC", fg="#475569", font=("Segoe UI", 9), wraplength=360)
        status_lbl.grid(row=4, column=0, columnspan=2, pady=(6, 12))
        self.reg_status_lbl = status_lbl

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
                status_var.set("Invalid TCP Port on Login screen.")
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
        btn_row.grid(row=5, column=0, columnspan=2)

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
            text="Back to Login",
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

    def open_staff_panel(self) -> None:
        if not self.connected or self.assigned_role not in ("admin", "moderator"):
            messagebox.showwarning("Access Denied", "Only Admins and Moderators can open this panel.")
            return

        if self.staff_window is not None and self.staff_window.winfo_exists():
            self.staff_window.lift()
            self.staff_window.focus_force()
            self._request_accounts_list()
            return

        is_admin = self.assigned_role == "admin"
        win = tk.Toplevel(self.root)
        win.title("Admin Control Panel" if is_admin else "Moderator Control Panel")
        win.geometry("820x520")
        win.minsize(740, 460)
        win.configure(bg="#F8FAFC")
        self.staff_window = win

        ui_font = ("Segoe UI", 10)
        bold_font = ("Segoe UI", 10, "bold")

        perm_text = (
            "Permissions: Ban/Unban • Mute/Unmute • Suspend/Unsuspend • Assign Moderator Role"
            if is_admin
            else "Permissions: Suspend / Unsuspend regular users"
        )
        hdr = tk.Frame(win, bg="#0F172A", padx=12, pady=10)
        hdr.pack(fill=tk.X, side=tk.TOP)
        tk.Label(
            hdr,
            text=f"🛡️ {self.assigned_user} [{self.assigned_role.upper()}]",
            bg="#0F172A",
            fg="#FBBF24",
            font=("Segoe UI", 11, "bold"),
        ).pack(side=tk.LEFT)
        tk.Label(hdr, text=perm_text, bg="#0F172A", fg="#CBD5E1", font=("Segoe UI", 9)).pack(side=tk.RIGHT)

        fb_var = tk.StringVar(value="Choose a user from the table or dropdown and select an action.")
        self.staff_feedback_var = fb_var
        tk.Label(win, textvariable=fb_var, bg="#F1F5F9", fg="#0F172A", font=ui_font, anchor="w", padx=12, pady=6).pack(
            fill=tk.X, side=tk.BOTTOM
        )

        if is_admin:
            role_frame = tk.LabelFrame(
                win,
                text="Assign Moderator Role (Admin Only)",
                bg="#EEF2FF",
                fg="#1E1B4B",
                font=bold_font,
                padx=12,
                pady=8,
            )
            role_frame.pack(fill=tk.X, side=tk.BOTTOM, padx=12, pady=(0, 6))

            tk.Label(role_frame, text="Choose User:", bg="#EEF2FF", font=bold_font).pack(side=tk.LEFT)
            target_var = tk.StringVar()
            self.staff_target_var = target_var
            user_combo = ttk.Combobox(role_frame, textvariable=target_var, state="readonly", width=18)
            user_combo.pack(side=tk.LEFT, padx=(6, 12))
            self.staff_user_combo = user_combo

            tk.Button(
                role_frame,
                text="⭐ Give Moderator Role",
                command=lambda: self._send_role_for_chosen_user("moderator"),
                bg="#4F46E5",
                fg="white",
                font=bold_font,
                relief=tk.FLAT,
                padx=12,
                pady=4,
                cursor="hand2",
            ).pack(side=tk.LEFT, padx=4)

            tk.Button(
                role_frame,
                text="👤 Remove Moderator Role",
                command=lambda: self._send_role_for_chosen_user("user"),
                bg="#475569",
                fg="white",
                font=ui_font,
                relief=tk.FLAT,
                padx=12,
                pady=4,
                cursor="hand2",
            ).pack(side=tk.LEFT, padx=4)

            tk.Button(
                role_frame,
                text="🔄 Refresh",
                command=self._request_accounts_list,
                bg="#CBD5E1",
                fg="#0F172A",
                font=ui_font,
                relief=tk.FLAT,
                padx=10,
                pady=4,
                cursor="hand2",
            ).pack(side=tk.RIGHT)
        else:
            self.staff_target_var = tk.StringVar()
            self.staff_user_combo = None

        ctrl = tk.Frame(win, bg="#E2E8F0", padx=12, pady=8)
        ctrl.pack(fill=tk.X, side=tk.BOTTOM, padx=12, pady=(4, 6))

        tk.Label(ctrl, text="Duration:", bg="#E2E8F0", font=bold_font).pack(side=tk.LEFT)
        dur_var = tk.StringVar(value="5 Minutes")
        self.staff_duration_var = dur_var
        dur_combo = ttk.Combobox(
            ctrl,
            textvariable=dur_var,
            values=list(_DURATION_MAP.keys()),
            state="readonly",
            width=12,
        )
        dur_combo.pack(side=tk.LEFT, padx=(6, 12))

        tk.Button(
            ctrl,
            text="⏸ Suspend",
            command=lambda: self._send_mod_action("suspend"),
            bg="#D97706",
            fg="white",
            font=bold_font,
            relief=tk.FLAT,
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=3)

        tk.Button(
            ctrl,
            text="▶ Unsuspend",
            command=lambda: self._send_mod_action("unsuspend"),
            bg="#059669",
            fg="white",
            font=bold_font,
            relief=tk.FLAT,
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=3)

        if is_admin:
            tk.Button(
                ctrl,
                text="🚫 Ban",
                command=lambda: self._send_mod_action("ban"),
                bg="#DC2626",
                fg="white",
                font=bold_font,
                relief=tk.FLAT,
                padx=10,
                pady=4,
                cursor="hand2",
            ).pack(side=tk.LEFT, padx=3)

            tk.Button(
                ctrl,
                text="✅ Unban",
                command=lambda: self._send_mod_action("unban"),
                bg="#16A34A",
                fg="white",
                font=bold_font,
                relief=tk.FLAT,
                padx=10,
                pady=4,
                cursor="hand2",
            ).pack(side=tk.LEFT, padx=3)

            tk.Button(
                ctrl,
                text="🔇 Mute",
                command=lambda: self._send_mod_action("mute"),
                bg="#7C3AED",
                fg="white",
                font=bold_font,
                relief=tk.FLAT,
                padx=10,
                pady=4,
                cursor="hand2",
            ).pack(side=tk.LEFT, padx=3)

            tk.Button(
                ctrl,
                text="🔊 Unmute",
                command=lambda: self._send_mod_action("unmute"),
                bg="#0284C7",
                fg="white",
                font=bold_font,
                relief=tk.FLAT,
                padx=10,
                pady=4,
                cursor="hand2",
            ).pack(side=tk.LEFT, padx=3)
        else:
            tk.Button(
                ctrl,
                text="🔄 Refresh",
                command=self._request_accounts_list,
                bg="#CBD5E1",
                fg="#0F172A",
                font=ui_font,
                relief=tk.FLAT,
                padx=10,
                pady=4,
                cursor="hand2",
            ).pack(side=tk.RIGHT)

        tree_frame = tk.Frame(win, bg="#F8FAFC", padx=12, pady=8)
        tree_frame.pack(fill=tk.BOTH, expand=True)

        cols = ("username", "role", "presence", "status")
        tree = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="browse")
        tree.heading("username", text="Username")
        tree.heading("role", text="Role")
        tree.heading("presence", text="Presence")
        tree.heading("status", text="Moderation Status")
        tree.column("username", width=160)
        tree.column("role", width=110, anchor="center")
        tree.column("presence", width=110, anchor="center")
        tree.column("status", width=360)

        sb = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.staff_tree = tree
        tree.bind("<<TreeviewSelect>>", self._on_staff_tree_select)

        self._refresh_staff_tree()
        self._request_accounts_list()

    def _on_staff_tree_select(self, _event: tk.Event) -> None:
        if self.staff_tree is None or not self.staff_tree.winfo_exists():
            return
        sel = self.staff_tree.selection()
        if not sel:
            return
        uname = str(self.staff_tree.item(sel[0], "values")[0])
        if self.staff_target_var is not None and uname.lower() != self.assigned_user.lower():
            self.staff_target_var.set(uname)

    def _request_accounts_list(self) -> None:
        if self.connected and self.assigned_role in ("admin", "moderator"):
            try:
                self._send_tcp_json({"type": "list_accounts"})
            except OSError:
                pass

    def _send_role_for_chosen_user(self, new_role: str) -> None:
        target = self.staff_target_var.get().strip() if self.staff_target_var is not None else ""
        if not target and self.staff_tree is not None and self.staff_tree.winfo_exists():
            sel = self.staff_tree.selection()
            if sel:
                target = str(self.staff_tree.item(sel[0], "values")[0])
        if not target:
            if self.staff_feedback_var is not None:
                self.staff_feedback_var.set("Please choose a user from the 'Choose User' dropdown or table first.")
            return
        self._send_direct_mod_action("set_role", target, new_role=new_role)

    def _send_mod_action(self, action: str, new_role: str = "user") -> None:
        target = ""
        if self.staff_tree is not None and self.staff_tree.winfo_exists():
            sel = self.staff_tree.selection()
            if sel:
                target = str(self.staff_tree.item(sel[0], "values")[0])
        if not target and self.staff_target_var is not None:
            target = self.staff_target_var.get().strip()
        if not target:
            if self.staff_feedback_var is not None:
                self.staff_feedback_var.set("Please select a user row or choose a user first.")
            return
        self._send_direct_mod_action(action, target, new_role=new_role)

    def _send_direct_mod_action(self, action: str, target: str, duration: float | None = None, new_role: str = "user") -> None:
        if not self.connected:
            return
        if duration is None:
            dur_label = self.staff_duration_var.get() if self.staff_duration_var is not None else "5 Minutes"
            duration = _DURATION_MAP.get(dur_label, 300.0)
        try:
            self._send_tcp_json(
                {
                    "type": "mod_action",
                    "action": action,
                    "target": target,
                    "duration": duration,
                    "new_role": new_role,
                }
            )
        except OSError as exc:
            if self.staff_feedback_var is not None:
                self.staff_feedback_var.set(f"Error sending action: {exc}")

    def _quick_role_from_listbox(self, new_role: str) -> None:
        sel = self.users_listbox.curselection()
        if not sel:
            messagebox.showinfo("Select User", "Please click a user in the Online Users list first.")
            return
        idx = sel[0]
        if idx >= len(self.listbox_usernames):
            return
        target = self.listbox_usernames[idx]
        if target.lower() == self.assigned_user.lower():
            messagebox.showwarning("Invalid Target", "You cannot change your own role.")
            return
        self._send_direct_mod_action("set_role", target, new_role=new_role)

    def _on_users_right_click(self, event: tk.Event) -> None:
        if not self.connected or self.assigned_role not in ("admin", "moderator"):
            return
        idx = self.users_listbox.nearest(event.y)
        if idx < 0 or idx >= len(self.listbox_usernames):
            return
        self.users_listbox.selection_clear(0, tk.END)
        self.users_listbox.selection_set(idx)
        target = self.listbox_usernames[idx]
        if target.lower() == self.assigned_user.lower():
            return

        menu = tk.Menu(self.root, tearoff=0)
        if self.assigned_role == "admin":
            menu.add_command(
                label=f"⭐ Give Moderator Role to {target}",
                command=lambda t=target: self._send_direct_mod_action("set_role", t, new_role="moderator"),
            )
            menu.add_command(
                label=f"👤 Remove Moderator Role from {target}",
                command=lambda t=target: self._send_direct_mod_action("set_role", t, new_role="user"),
            )
            menu.add_separator()
            menu.add_command(
                label=f"🔇 Mute {target} (5m)",
                command=lambda t=target: self._send_direct_mod_action("mute", t, duration=300.0),
            )
            menu.add_command(
                label=f"🔊 Unmute {target}",
                command=lambda t=target: self._send_direct_mod_action("unmute", t),
            )
            menu.add_command(
                label=f"⏸ Suspend {target} (5m)",
                command=lambda t=target: self._send_direct_mod_action("suspend", t, duration=300.0),
            )
            menu.add_command(
                label=f"🚫 Ban {target}",
                command=lambda t=target: self._send_direct_mod_action("ban", t),
            )
        else:
            menu.add_command(
                label=f"⏸ Suspend {target} (5m)",
                command=lambda t=target: self._send_direct_mod_action("suspend", t, duration=300.0),
            )
            menu.add_command(
                label=f"▶ Unsuspend {target}",
                command=lambda t=target: self._send_direct_mod_action("unsuspend", t),
            )

        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _refresh_staff_tree(self) -> None:
        if self.staff_tree is None or not self.staff_tree.winfo_exists():
            return
        selected_names = [self.staff_tree.item(i, "values")[0] for i in self.staff_tree.selection()]
        for item in self.staff_tree.get_children():
            self.staff_tree.delete(item)

        now_server = time.time() + self.server_clock_offset
        non_admin_names: list[str] = []
        for acct in self.all_accounts:
            uname = acct["username"]
            role = acct["role"].upper()
            if acct["role"] != "admin" and uname.lower() != self.assigned_user.lower():
                non_admin_names.append(uname)
            presence = "🟢 Online" if acct.get("online") else "⚪ Offline"
            flags: list[str] = []
            if acct.get("banned"):
                flags.append("BANNED")
            susp = float(acct.get("suspended_until", 0.0))
            if susp > now_server:
                flags.append(f"SUSPENDED ({format_remaining(susp - now_server)})")
            muted = float(acct.get("muted_until", 0.0))
            if muted > now_server:
                flags.append(f"MUTED ({format_remaining(muted - now_server)})")
            status_str = " | ".join(flags) if flags else "Active"

            iid = self.staff_tree.insert("", tk.END, values=(uname, role, presence, status_str))
            if uname in selected_names:
                self.staff_tree.selection_set(iid)

        if self.staff_user_combo is not None and self.staff_user_combo.winfo_exists():
            self.staff_user_combo["values"] = non_admin_names
            if self.staff_target_var is not None:
                cur = self.staff_target_var.get()
                if cur not in non_admin_names:
                    self.staff_target_var.set(non_admin_names[0] if non_admin_names else "")

    def _set_login_feedback(self, msg: str, is_error: bool = False) -> None:
        self.login_status_var.set(msg)
        self.login_status_lbl.configure(fg="#DC2626" if is_error else "#2563EB")

    def _clear_session_logs(self) -> None:
        self.chat_text.configure(state=tk.NORMAL)
        self.chat_text.delete("1.0", tk.END)
        self.chat_text.configure(state=tk.DISABLED)
        self._clear_wire_log()
        self._clear_server_log()

    def logout(self) -> None:
        self.password_var.set("")
        self.disconnect(silent=True, return_to_login=True)
        self._show_login_view("Logged out. Sign in or create a new account.")

    def connect(self) -> None:
        if self.connected:
            return

        host = self.host_var.get().strip() or "127.0.0.1"
        try:
            tcp_port = int(self.port_var.get().strip())
        except ValueError:
            self._set_login_feedback("Please enter a valid port number (e.g., 5000).", is_error=True)
            return

        username = self.user_var.get().strip()
        password = self.password_var.get()
        if not username or not password:
            self._set_login_feedback("Please enter both Username and Password.", is_error=True)
            return

        self._set_login_feedback("Connecting and verifying credentials...", is_error=False)
        try:
            tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            tcp_sock.settimeout(4.0)
            tcp_sock.connect((host, tcp_port))
            tcp_sock.settimeout(None)

            udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            udp_sock.bind(("", 0))
        except OSError as exc:
            self._set_login_feedback(f"Connection failed: {exc}", is_error=True)
            return

        self.tcp_sock = tcp_sock
        self.udp_sock = udp_sock
        self.server_host = host
        self.server_udp_port = tcp_port + 1
        self.connected = True

        self._set_connection_ui(True)

        threading.Thread(target=self._tcp_recv_loop, args=(tcp_sock,), daemon=True).start()
        threading.Thread(target=self._udp_recv_loop, args=(udp_sock,), daemon=True).start()

        self._send_tcp_json({"type": "login", "user": username, "password": password})

    def disconnect(self, silent: bool = False, return_to_login: bool = False) -> None:
        was_auth = self.authenticated
        self.authenticated = False
        if self.connected:
            self.connected = False

            if self.tcp_sock is not None:
                try:
                    self._send_tcp_json({"type": "leave", "user": self.assigned_user})
                except OSError:
                    pass
                try:
                    self.tcp_sock.close()
                except OSError:
                    pass
                self.tcp_sock = None

            if self.udp_sock is not None:
                try:
                    self.udp_sock.close()
                except OSError:
                    pass
                self.udp_sock = None

        if self.staff_window is not None and self.staff_window.winfo_exists():
            self.staff_window.destroy()
            self.staff_window = None

        self.assigned_role = "user"
        self.account_created_at = 0.0
        self.session_started_at = 0.0
        self.udp_token = ""
        self.online_users = []
        self.all_accounts = []
        self._refresh_online_timers()
        self._set_connection_ui(False)

        if return_to_login and self.root.winfo_exists():
            if not silent and was_auth:
                self._show_login_view("Disconnected from server.", is_error=True)
            else:
                self._show_login_view()

    def _update_staff_button(self) -> None:
        if self.connected and self.authenticated and self.assigned_role in ("admin", "moderator"):
            label = "🛡️ Admin Panel" if self.assigned_role == "admin" else "🛡️ Moderator Panel"
            self.staff_btn.configure(text=label)
            if self.staff_btn.winfo_manager() != "pack":
                self.staff_btn.pack(side=tk.RIGHT, padx=(0, 8))
        else:
            if self.staff_btn.winfo_manager() == "pack":
                self.staff_btn.pack_forget()

        if self.connected and self.authenticated and self.assigned_role == "admin":
            if self.quick_role_frame.winfo_manager() != "pack":
                self.quick_role_frame.pack(fill=tk.X, side=tk.BOTTOM, before=self.sidebar_footer)
        else:
            if self.quick_role_frame.winfo_manager() == "pack":
                self.quick_role_frame.pack_forget()

    def _set_connection_ui(self, is_connected: bool) -> None:
        if self.login_btn.winfo_exists():
            self.login_btn.configure(state=tk.DISABLED if is_connected else tk.NORMAL)

        if is_connected:
            self.status_var.set("● Authenticating...")
            self.status_label.configure(fg="#FBBF24")
        else:
            self.status_var.set("● Offline")
            self.status_label.configure(fg="#F87171")
        self._update_staff_button()

    def _send_tcp_json(self, obj: dict[str, Any]) -> None:
        if self.tcp_sock is None:
            return
        raw = json.dumps(obj, ensure_ascii=False)
        self.tcp_sock.sendall((raw + "\n").encode("utf-8"))
        if obj.get("type") == "chat":
            self._append_wire(f"TX [TCP] -> {raw}", "tx")

    def _send_udp_json(self, obj: dict[str, Any]) -> None:
        if self.udp_sock is None:
            return
        raw = json.dumps(obj, ensure_ascii=False)
        self.udp_sock.sendto(raw.encode("utf-8"), (self.server_host, self.server_udp_port))
        if obj.get("type") == "chat":
            self._append_wire(f"TX [UDP] -> {raw}", "tx")

    def send_message(self, custom_text: str | None = None) -> None:
        if not self.connected:
            if custom_text is None:
                messagebox.showwarning("Not Connected", "Please log in before sending messages.")
            return

        text = custom_text if custom_text is not None else self.msg_var.get().strip()
        if not text:
            return
        if custom_text is None:
            self.msg_var.set("")

        self.seq_counter += 1
        use_enc = self.enc_enabled_var.get()
        secret_key = self.key_var.get()
        body = encrypt_message(text, secret_key) if use_enc else text

        proto = self.proto_var.get()
        packet: dict[str, Any] = {
            "type": "chat",
            "user": self.assigned_user,
            "enc": use_enc,
            "body": body,
            "seq": self.seq_counter,
        }

        try:
            if proto == "TCP":
                self._send_tcp_json(packet)
            else:
                packet["token"] = self.udp_token
                packet["drop_rate"] = self.drop_rate_var.get()
                self._send_udp_json(packet)
        except OSError as exc:
            self._append_system(f"Error sending message: {exc}", "sys_leave")

    def send_burst_test(self) -> None:
        if not self.connected:
            messagebox.showwarning("Not Connected", "Please log in before running the test.")
            return

        proto = self.proto_var.get()
        loss_info = f" (Loss={self.drop_rate_var.get()}%)" if proto == "UDP" else " (0% Loss)"
        self._append_system(f"⚡ Sending 5 test packets in {proto} mode{loss_info}...", "sys_info")

        for idx in range(1, 6):
            delay_ms = (idx - 1) * 70
            msg = f"Test Packet #{idx}"
            self.root.after(delay_ms, lambda m=msg: self.send_message(m))

    def _tcp_recv_loop(self, sock: socket.socket) -> None:
        buffer = b""
        try:
            while self.connected:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    raw = line.decode("utf-8", errors="replace").strip()
                    if not raw:
                        continue
                    try:
                        msg = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    self.ui_queue.put(("tcp_msg", (raw, msg)))
        except OSError:
            pass
        finally:
            if self.connected:
                self.ui_queue.put(("disconnected", None))

    def _udp_recv_loop(self, sock: socket.socket) -> None:
        try:
            while self.connected:
                data, _addr = sock.recvfrom(65535)
                raw = data.decode("utf-8", errors="replace").strip()
                if not raw:
                    continue
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                self.ui_queue.put(("udp_msg", (raw, msg)))
        except OSError:
            pass

    def _process_ui_queue(self) -> None:
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "disconnected":
                    if self.connected:
                        self.disconnect(silent=False, return_to_login=True)
                elif kind == "register_result":
                    self._handle_register_result(payload)
                elif kind in ("tcp_msg", "udp_msg"):
                    raw, msg = payload
                    self._handle_server_message(raw, msg)
        except queue.Empty:
            pass
        finally:
            if self.root.winfo_exists():
                self.root.after(50, self._process_ui_queue)

    def _handle_register_result(self, res: dict[str, Any]) -> None:
        ok = bool(res.get("ok"))
        message = str(res.get("message", ""))
        if not ok:
            if self.reg_status_var is not None and self.reg_window is not None and self.reg_window.winfo_exists():
                self.reg_status_var.set(message)
                if self.reg_status_lbl is not None:
                    self.reg_status_lbl.configure(fg="#DC2626")
            else:
                messagebox.showerror("Registration Failed", message)
            return

        creds = self.reg_pending_creds
        if self.reg_window is not None and self.reg_window.winfo_exists():
            self.reg_window.destroy()
            self.reg_window = None

        if creds is not None:
            self.user_var.set(creds[0])
            self.password_var.set(creds[1])

        self._show_login_view(f"✅ {message} Click 'Login' to sign in.", is_error=False)

    def _handle_server_message(self, raw: str, msg: dict[str, Any]) -> None:
        mtype = msg.get("type")

        if mtype == "auth_error":
            err = str(msg.get("message", "Authentication failed."))
            self.disconnect(silent=True, return_to_login=True)
            self._show_login_view(err, is_error=True)

        elif mtype == "kicked":
            reason = str(msg.get("reason", "Disconnected by moderation."))
            self.disconnect(silent=True, return_to_login=True)
            self._show_login_view(f"Disconnected: {reason}", is_error=True)
            messagebox.showwarning("Disconnected by Moderation", reason)

        elif mtype == "welcome":
            self.authenticated = True
            self.assigned_user = msg.get("user", self.assigned_user)
            self.assigned_role = msg.get("role", "user")
            self.account_created_at = float(msg.get("created_at", 0.0))
            self.session_started_at = time.time()
            self.udp_token = str(msg.get("udp_token", ""))
            self.user_var.set(self.assigned_user)
            self.server_udp_port = int(msg.get("udp_port", self.server_udp_port))
            server_time = float(msg.get("server_time", time.time()))
            self.server_clock_offset = server_time - time.time()

            self._clear_session_logs()
            self.endpoint_var.set(f"Server: {self.server_host}:{self.port_var.get().strip()}")
            self.status_var.set(f"● Logged in: {self.assigned_user} [{self.assigned_role.upper()}]")
            self.status_label.configure(fg="#4ADE80")
            self._show_app_view()

            try:
                self._send_udp_json({"type": "udp_hello", "user": self.assigned_user, "token": self.udp_token})
            except OSError:
                pass

        elif mtype == "server_log_history":
            entries = msg.get("entries", [])
            self._clear_server_log()
            for entry in entries:
                self._append_server_log(str(entry))

        elif mtype == "server_log":
            self._append_server_log(str(msg.get("entry", "")))

        elif mtype == "server_urls":
            pub = str(msg.get("public_url", "")).strip()
            lan = str(msg.get("lan_url", "")).strip()
            loc = str(msg.get("local_url", "")).strip()
            best = pub or lan or loc
            if best:
                self.join_url_var.set(best)
            if pub:
                self.public_url_btn.configure(text="✅ Public URL Active", state=tk.DISABLED)
                self._append_system(f"🌍 Public Join URL ready: {pub}", "sys_join")
            else:
                self.public_url_btn.configure(text="🌍 Create Public URL", state=tk.NORMAL)

        elif mtype == "role_updated":
            self.assigned_role = str(msg.get("role", "user"))
            self.status_var.set(f"● Logged in: {self.assigned_user} [{self.assigned_role.upper()}]")
            if self.assigned_role not in ("admin", "moderator") and self.staff_window is not None and self.staff_window.winfo_exists():
                self.staff_window.destroy()
                self.staff_window = None
            self._apply_role_layout()
            self._append_system(f"🛡️ {msg.get('message', 'Your role was updated.')}", "sys_mod")

        elif mtype == "presence":
            self.online_users = msg.get("users", [])
            server_time = float(msg.get("server_time", time.time()))
            self.server_clock_offset = server_time - time.time()
            self._refresh_online_timers()

        elif mtype == "accounts_list":
            self.all_accounts = msg.get("accounts", [])
            server_time = float(msg.get("server_time", time.time()))
            self.server_clock_offset = server_time - time.time()
            self._refresh_staff_tree()

        elif mtype == "mod_result":
            ok = bool(msg.get("ok"))
            text = str(msg.get("message", ""))
            if self.staff_feedback_var is not None and self.staff_window is not None and self.staff_window.winfo_exists():
                self.staff_feedback_var.set(("✅ " if ok else "❌ ") + text)
            if not ok and self.staff_window is None:
                messagebox.showerror("Moderation Error", text)

        elif mtype == "mod_notice":
            self._append_system(str(msg.get("text", "")), "sys_mod")
            self._update_profile_card()

        elif mtype == "system":
            event = msg.get("event")
            text = msg.get("text", "")
            ts = msg.get("ts", "")
            if event == "join":
                self._append_system(f"🟢 [{ts}] {text}", "sys_join")
            elif event == "leave":
                self._append_system(f"🔴 [{ts}] {text}", "sys_leave")
            elif event == "mod":
                self._append_system(f"[{ts}] {text}", "sys_mod")
            else:
                self._append_system(f"[{ts}] {text}", "sys_info")

        elif mtype == "chat":
            proto = msg.get("proto", "TCP")
            self._append_wire(f"RX [{proto}] <- {raw}", "rx")
            self._append_chat_message(msg)

        elif mtype == "udp_dropped":
            seq = msg.get("seq", "?")
            ts = msg.get("ts", "")
            self._append_wire(f"DROP [UDP] <- {raw}", "drop")
            self._append_system(
                f"❌ [{ts}] [UDP PACKET LOST] Packet #{seq} dropped on the network — not delivered to recipient!",
                "drop_warn",
            )

    def _refresh_online_timers(self) -> None:
        prev_selected = ""
        cur_sel = self.users_listbox.curselection()
        if cur_sel and cur_sel[0] < len(self.listbox_usernames):
            prev_selected = self.listbox_usernames[cur_sel[0]]

        self.users_listbox.delete(0, tk.END)
        self.listbox_usernames = []
        now_server = time.time() + self.server_clock_offset
        for idx, entry in enumerate(self.online_users):
            uname = entry.get("user", "?")
            role = str(entry.get("role", "user")).upper()
            joined_at = float(entry.get("joined_at", now_server))
            elapsed = format_duration(now_server - joined_at)
            me_tag = " (You)" if uname == self.assigned_user else ""
            muted_tag = " [MUTED]" if entry.get("muted") else ""
            icon = "🔇" if entry.get("muted") else "🟢"
            self.listbox_usernames.append(uname)
            self.users_listbox.insert(tk.END, f"{icon} {uname} [{role}]{me_tag}{muted_tag} — {elapsed}")
            if uname == prev_selected:
                self.users_listbox.selection_set(idx)

        self.online_header_var.set(f"👥 Online Users ({len(self.online_users)})")
        if self.authenticated:
            self._update_profile_card()
        if self.staff_window is not None and self.staff_window.winfo_exists():
            self._refresh_staff_tree()
        if self.root.winfo_exists():
            self.root.after(1000, self._refresh_online_timers)

    def _append_chat_message(self, msg: dict[str, Any]) -> None:
        proto = msg.get("proto", "TCP")
        sender = msg.get("sender", "?")
        role = str(msg.get("role", "user"))
        ts = msg.get("ts", "")
        is_enc = bool(msg.get("enc"))
        raw_body = str(msg.get("body", ""))

        if is_enc:
            ok, display_text = decrypt_message(raw_body, self.key_var.get())
            sec_badge = "[🔒 Enc]"
            sec_tag = "enc_badge"
            body_tag = "body" if ok else "dec_fail"
        else:
            display_text = raw_body
            sec_badge = "[🔓 Plain]"
            sec_tag = "plain_badge"
            body_tag = "body"

        proto_tag = "tcp_badge" if proto == "TCP" else "udp_badge"

        self.chat_text.configure(state=tk.NORMAL)
        self.chat_text.insert(tk.END, f"[{ts}] ", "ts")
        if self.assigned_role == "admin":
            self.chat_text.insert(tk.END, f"[{proto}] ", proto_tag)
            self.chat_text.insert(tk.END, f"{sec_badge} ", sec_tag)
        if role == "admin":
            self.chat_text.insert(tk.END, "[ADMIN] ", "role_admin")
        elif role == "moderator":
            self.chat_text.insert(tk.END, "[MOD] ", "role_mod")
        self.chat_text.insert(tk.END, f"{sender}: ", "sender")
        self.chat_text.insert(tk.END, f"{display_text}\n", body_tag)
        self.chat_text.see(tk.END)
        self.chat_text.configure(state=tk.DISABLED)

    def _append_system(self, text: str, tag: str = "sys_info") -> None:
        self.chat_text.configure(state=tk.NORMAL)
        self.chat_text.insert(tk.END, f"{text}\n", tag)
        self.chat_text.see(tk.END)
        self.chat_text.configure(state=tk.DISABLED)

    def _append_wire(self, line: str, tag: str) -> None:
        self.wire_text.configure(state=tk.NORMAL)
        self.wire_text.insert(tk.END, f"{line}\n", tag)
        self.wire_text.see(tk.END)
        self.wire_text.configure(state=tk.DISABLED)

    def _clear_wire_log(self) -> None:
        self.wire_text.configure(state=tk.NORMAL)
        self.wire_text.delete("1.0", tk.END)
        self.wire_text.configure(state=tk.DISABLED)

    def _append_server_log(self, line: str) -> None:
        self.server_log_text.configure(state=tk.NORMAL)
        self.server_log_text.insert(tk.END, f"{line}\n")
        self.server_log_text.see(tk.END)
        self.server_log_text.configure(state=tk.DISABLED)

    def _clear_server_log(self) -> None:
        self.server_log_text.configure(state=tk.NORMAL)
        self.server_log_text.delete("1.0", tk.END)
        self.server_log_text.configure(state=tk.DISABLED)

    def _on_close(self) -> None:
        self.disconnect(silent=True, return_to_login=False)
        self.root.destroy()


def main() -> None:
    parser = argparse.ArgumentParser(description="NetChat Suite GUI Client")
    parser.add_argument("--host", default="127.0.0.1", help="Server IP (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5000, help="Server TCP port (default: 5000)")
    parser.add_argument("--user", default="", help="Initial username")
    parser.add_argument("--password", default="", help="Initial password")
    parser.add_argument("--key", default="netlab2026", help="Initial encryption secret key")
    parser.add_argument("--autoconnect", action="store_true", help="Connect automatically on startup")
    args = parser.parse_args()

    root = tk.Tk()
    NetChatClientApp(
        root,
        default_host=args.host,
        default_port=args.port,
        default_user=args.user,
        default_password=args.password,
        default_key=args.key,
        autoconnect=args.autoconnect,
    )
    root.mainloop()


if __name__ == "__main__":
    main()
