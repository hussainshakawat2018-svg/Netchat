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


def _xor_keystream(enc_key: bytes, nonce: bytes, data: bytes) -> bytes:
    out = bytearray(len(data))
    block_size = 32
    for offset in range(0, len(data), block_size):
        counter = offset // block_size
        keystream_block = hashlib.sha256(
            enc_key + nonce + counter.to_bytes(4, "big")
        ).digest()
        chunk = data[offset : offset + block_size]
        for i, b in enumerate(chunk):
            out[offset + i] = b ^ keystream_block[i]
    return bytes(out)


def encrypt_message(plaintext: str, passphrase: str) -> str:
    enc_key, mac_key = _derive_keys(passphrase)
    raw = plaintext.encode("utf-8")

    nonce = secrets.token_bytes(_NONCE_LEN)
    ciphertext = _xor_keystream(enc_key, nonce, raw)

    tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()[:_TAG_LEN]
    token = base64.urlsafe_b64encode(nonce + tag + ciphertext).decode("ascii")
    return f"{_ENC_PREFIX}{token}"
