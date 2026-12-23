from __future__ import annotations

import hashlib
import hmac
import os


PBKDF2_ROUNDS = 180_000


def hash_password(password: str, salt_hex=None):
    if len(password or "") < 8:
        raise ValueError("密码至少 8 位")
    salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS
    ).hex()
    return digest, salt.hex()


def verify_password(password: str, expected_hash: str, salt_hex: str) -> bool:
    salt = bytes.fromhex(salt_hex)
    digest = hashlib.pbkdf2_hmac(
        "sha256", (password or "").encode("utf-8"), salt, PBKDF2_ROUNDS
    ).hex()
    return hmac.compare_digest(digest, expected_hash)

