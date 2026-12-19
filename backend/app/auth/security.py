"""Password hashing and session token helpers using Python stdlib cryptography."""

import hashlib
import hmac
import secrets

PBKDF2_ALGORITHM = "sha256"
PBKDF2_ITERATIONS = 310_000
SALT_BYTES = 16
TOKEN_BYTES = 32
HASH_PREFIX = f"pbkdf2_{PBKDF2_ALGORITHM}"


def hash_password(password: str) -> str:
    """Hash a plaintext password with a random salt using PBKDF2-SHA256."""
    salt = secrets.token_bytes(SALT_BYTES)
    derived = hashlib.pbkdf2_hmac(
        PBKDF2_ALGORITHM,
        password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
    )
    return f"{HASH_PREFIX}${PBKDF2_ITERATIONS}${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored PBKDF2-SHA256 hash in constant time."""
    parts = stored_hash.split("$")
    if len(parts) != 4:
        return False
    prefix, iter_str, salt_hex, expected_hex = parts
    if prefix != HASH_PREFIX:
        return False
    try:
        iterations = int(iter_str)
        if iterations <= 0:
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hex)
    except ValueError:
        return False

    derived = hashlib.pbkdf2_hmac(
        PBKDF2_ALGORITHM,
        password.encode("utf-8"),
        salt,
        iterations,
    )
    return hmac.compare_digest(derived, expected)


def generate_session_token() -> str:
    """Generate a cryptographically secure URL-safe session token."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def hash_session_token(token: str) -> str:
    """Return the SHA-256 hex digest of a raw session token for storage."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def constant_time_equals(left: str, right: str) -> bool:
    """Compare two strings using hmac.compare_digest."""
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))
