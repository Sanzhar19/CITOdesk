"""Хеширование паролей стандартными средствами Python."""

import hashlib
import hmac
import secrets

ITERATIONS = 600_000


def hash_password(password: str) -> tuple[str, str, int]:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), ITERATIONS
    )
    return digest.hex(), salt, ITERATIONS


def verify_password(password: str, digest: str, salt: str, iterations: int) -> bool:
    try:
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), iterations
        ).hex()
        return hmac.compare_digest(actual, digest)
    except (ValueError, TypeError):
        return False
