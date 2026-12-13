from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from functools import lru_cache

_ENC_PREFIX = "ENC$"
_KDF_SALT = b"NetChatSuiteSalt2026"
_KDF_ITERATIONS = 10_000
_NONCE_LEN = 8
_TAG_LEN = 16


@lru_cache(maxsize=16)
def _derive_keys(passphrase: str) -> tuple[bytes, bytes]:
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        passphrase.encode("utf-8"),
        _KDF_SALT,
        _KDF_ITERATIONS,
        dklen=64,
    )
    return derived[:32], derived[32:]
