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
_VALID_ROLES = {"moderator", "user"}
_RESERVED_USERNAMES = {
    "admin",
    "administrator",
    "host",
    "hostadmin",
    "host_admin",
    "host-admin",
    "root",
    "system",
    "server",
    "porttalk",
}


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
        self._login_failures: dict[str, list[float]] = {}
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
                        cleaned = {
                            k: v
                            for k, v in raw.items()
                            if isinstance(k, str)
                            and isinstance(v, dict)
                            and k.lower() != "admin"
                            and v.get("role") != "admin"
                        }
                        self.accounts = cleaned
                        if len(cleaned) != len(raw):
                            self._save_locked()
                        return
                except (OSError, json.JSONDecodeError):
                    pass

            self.accounts = {}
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
        key = uname.lower()
        if key in _RESERVED_USERNAMES:
            return False, "That username is reserved."
        if not password or len(password) < 8:
            return False, "Password must be at least 8 characters long."
        if role not in _VALID_ROLES:
            return False, "Invalid account role."

        with self.lock:
            if key in self.accounts:
                return False, f"Username '{uname}' already exists."
            self.accounts[key] = self._make_record(uname, password, "user")
            self._save_locked()
        return True, f"Account '{uname}' created successfully."

    def authenticate_with_limit(
        self,
        username: str,
        password: str,
        client_key: str,
    ) -> tuple[bool, str, dict[str, Any] | None]:
        uname = (username or "").strip()
        ukey = uname.lower()
        limit_key = f"{client_key}|{ukey}"
        now = time.time()
        with self.lock:
            recent = [t for t in self._login_failures.get(limit_key, []) if now - t < 60.0]
            if len(recent) >= 5:
                wait_sec = max(1, int(60.0 - (now - recent[0])))
                self._login_failures[limit_key] = recent
                return False, f"Too many failed login attempts. Try again in {wait_sec}s.", None
        ok, text, acct = self.authenticate(username, password)
        with self.lock:
            if ok:
                self._login_failures.pop(limit_key, None)
            elif text == "Invalid username or password.":
                recent = [t for t in self._login_failures.get(limit_key, []) if now - t < 60.0]
                recent.append(now)
                self._login_failures[limit_key] = recent
        return ok, text, acct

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

    def uses_default_admin_password(self) -> bool:
        with self.lock:
            for rec in self.accounts.values():
                if rec.get("role") != "admin":
                    continue
                actual = self._hash_password("admin123", rec["salt"])
                if hmac.compare_digest(rec["password_hash"], actual):
                    return True
            return False

    def change_password(
        self,
        username: str,
        current_password: str,
        new_password: str,
    ) -> tuple[bool, str]:
        key = (username or "").strip().lower()
        if not new_password or len(new_password) < 8:
            return False, "New password must be at least 8 characters long."
        with self.lock:
            rec = self.accounts.get(key)
            if rec is None:
                return False, "Account not found."
            actual = self._hash_password(current_password or "", rec["salt"])
            if not hmac.compare_digest(rec["password_hash"], actual):
                return False, "Current password is incorrect."
            new_salt = secrets.token_hex(16)
            rec["salt"] = new_salt
            rec["password_hash"] = self._hash_password(new_password, new_salt)
            self._save_locked()
        return True, "Password updated successfully."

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

    def apply_moderation(
        self,
        actor_username: str,
        target_username: str,
        action: str,
        duration_sec: float = 0.0,
        new_role: str = "user",
        actor_role_override: str = "",
    ) -> tuple[bool, str, dict[str, Any] | None]:
        actor_key = (actor_username or "").strip().lower()
        target_key = (target_username or "").strip().lower()
        if not target_key:
            return False, "Please select a target user.", None
        if actor_key == target_key:
            return False, "You cannot perform moderation actions on yourself.", None

        with self.lock:
            actor = self.accounts.get(actor_key)
            target = self.accounts.get(target_key)
            if target is None:
                return False, "Target account not found.", None

            if actor_role_override == "admin":
                actor_role = "admin"
                a_name = actor_username or "Host Admin"
            elif actor is None:
                return False, "Target account not found.", None
            else:
                actor_role = actor["role"]
                a_name = actor["username"]

            target_role = target["role"]
            t_name = target["username"]

            if actor_role == "user":
                return False, "Permission denied: regular users cannot moderate.", None

            if actor_role == "moderator":
                if action not in ("suspend", "unsuspend", "kick"):
                    return False, "Permission denied: moderators can only suspend, unsuspend, or kick users.", None
                if target_role != "user":
                    return False, "Permission denied: moderators can only act on regular users.", None

            elif actor_role == "admin":
                if target_role == "admin":
                    return False, "Permission denied: cannot moderate another admin.", None
                if action not in ("ban", "unban", "mute", "unmute", "suspend", "unsuspend", "kick", "set_role"):
                    return False, f"Unknown moderation action: {action}", None
            else:
                return False, "Permission denied.", None

            dur = max(10.0, float(duration_sec or 300.0))

            if action == "ban":
                target["banned"] = True
                msg = f"{t_name} was permanently banned by {a_name}."
            elif action == "unban":
                target["banned"] = False
                msg = f"{t_name} was unbanned by {a_name}."
            elif action == "mute":
                target["muted_until"] = time.time() + dur
                msg = f"{t_name} was muted for {format_remaining(dur)} by {a_name}."
            elif action == "unmute":
                target["muted_until"] = 0.0
                msg = f"{t_name} was unmuted by {a_name}."
            elif action == "suspend":
                target["suspended_until"] = time.time() + dur
                msg = f"{t_name} was suspended for {format_remaining(dur)} by {a_name}."
            elif action == "unsuspend":
                target["suspended_until"] = 0.0
                msg = f"{t_name} was unsuspended by {a_name}."
            elif action == "kick":
                snap = self._public_record(target)
                self.accounts.pop(target_key, None)
                self._save_locked()
                return True, f"{t_name} was kicked and removed from the server by {a_name}.", snap
            elif action == "set_role":
                if new_role not in ("user", "moderator"):
                    return False, "Role can only be set to 'user' or 'moderator'.", None
                if target_role == new_role:
                    return False, f"{t_name} already has the {new_role.upper()} role.", None
                target["role"] = new_role
                if new_role == "moderator":
                    msg = f"{a_name} granted MODERATOR role to {t_name}."
                else:
                    msg = f"{a_name} revoked MODERATOR role from {t_name} (now USER)."
            else:
                return False, "Unsupported action.", None

            self._save_locked()
            return True, msg, self._public_record(target)
