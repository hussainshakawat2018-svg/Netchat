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
