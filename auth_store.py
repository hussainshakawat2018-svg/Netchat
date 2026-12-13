from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,24}$")
_VALID_ROLES = {"admin", "moderator", "user"}


def format_remaining(seconds: float) -> str:
    total = max(1, int(seconds))
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}h {mins:02d}m {secs:02d}s"
    if mins > 0:
        return f"{mins:02d}m {secs:02d}s"
    return f"{secs}s"


class AuthStore:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.lock = threading.Lock()
        self.accounts: dict[str, dict[str, Any]] = {}
        self._load_or_init()

    def _hash_password(self, password: str, salt_hex: str) -> str:
        return hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            20_000,
        ).hex()

    def _make_record(self, username: str, password: str, role: str) -> dict[str, Any]:
        salt_hex = secrets.token_hex(16)
        return {
            "username": username,
            "salt": salt_hex,
            "password_hash": self._hash_password(password, salt_hex),
            "role": role,
            "banned": False,
            "suspended_until": 0.0,
            "muted_until": 0.0,
            "created_at": time.time(),
        }

    def _load_or_init(self) -> None:
        with self.lock:
            if self.db_path.exists():
                try:
                    raw = json.loads(self.db_path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        self.accounts = raw
                        return
                except (OSError, json.JSONDecodeError):
                    pass

            defaults = [
                ("admin", "admin123", "admin"),
                ("mod", "mod123", "moderator"),
                ("alice", "alice123", "user"),
                ("bob", "bob123", "user"),
            ]
            self.accounts = {
                uname.lower(): self._make_record(uname, pwd, role)
                for uname, pwd, role in defaults
            }
            self._save_locked()

    def _save_locked(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path.write_text(
            json.dumps(self.accounts, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def _public_record(self, rec: dict[str, Any]) -> dict[str, Any]:
        return {
            "username": rec["username"],
            "role": rec["role"],
            "banned": bool(rec.get("banned", False)),
            "suspended_until": float(rec.get("suspended_until", 0.0)),
            "muted_until": float(rec.get("muted_until", 0.0)),
            "created_at": float(rec.get("created_at", 0.0)),
        }

    def register_user(self, username: str, password: str, role: str = "user") -> tuple[bool, str]:
        uname = (username or "").strip()
        if not _USERNAME_RE.match(uname):
            return False, "Username must be 3-24 characters (letters, numbers, _, ., -)."
        if not password or len(password) < 4:
            return False, "Password must be at least 4 characters long."
        if role not in _VALID_ROLES:
            return False, "Invalid account role."

        key = uname.lower()
        with self.lock:
            if key in self.accounts:
                return False, f"Username '{uname}' already exists."
            self.accounts[key] = self._make_record(uname, password, role)
            self._save_locked()
        return True, f"Account '{uname}' created successfully."

    def authenticate(self, username: str, password: str) -> tuple[bool, str, dict[str, Any] | None]:
        uname = (username or "").strip()
        key = uname.lower()
        with self.lock:
            rec = self.accounts.get(key)
            if rec is None:
                return False, "Invalid username or password.", None

            expected = rec["password_hash"]
            actual = self._hash_password(password or "", rec["salt"])
            if not hmac.compare_digest(expected, actual):
                return False, "Invalid username or password.", None

            if rec.get("banned", False):
                return False, "This account has been permanently banned.", None

            now = time.time()
            susp_until = float(rec.get("suspended_until", 0.0))
            if susp_until > now:
                rem = format_remaining(susp_until - now)
                return False, f"This account is suspended ({rem} remaining).", None
            if susp_until > 0.0:
                rec["suspended_until"] = 0.0
                self._save_locked()

            return True, "Login successful.", self._public_record(rec)

    def check_muted(self, username: str) -> tuple[bool, float]:
        key = (username or "").strip().lower()
        with self.lock:
            rec = self.accounts.get(key)
            if rec is None:
                return False, 0.0
            now = time.time()
            muted_until = float(rec.get("muted_until", 0.0))
            if muted_until > now:
                return True, muted_until - now
            if muted_until > 0.0:
                rec["muted_until"] = 0.0
                self._save_locked()
            return False, 0.0

    def list_accounts(self) -> list[dict[str, Any]]:
        now = time.time()
        with self.lock:
            changed = False
            result: list[dict[str, Any]] = []
            for rec in self.accounts.values():
                if 0.0 < float(rec.get("suspended_until", 0.0)) <= now:
                    rec["suspended_until"] = 0.0
                    changed = True
                if 0.0 < float(rec.get("muted_until", 0.0)) <= now:
                    rec["muted_until"] = 0.0
                    changed = True
                result.append(self._public_record(rec))
            if changed:
                self._save_locked()
        role_rank = {"admin": 0, "moderator": 1, "user": 2}
        result.sort(key=lambda r: (role_rank.get(r["role"], 9), r["username"].lower()))
        return result
