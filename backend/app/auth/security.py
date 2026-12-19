"""Password hashing and session token helpers using Python stdlib cryptography."""

import hashlib
import hmac
import secrets

PBKDF2_ALGORITHM = "sha256"
DEFAULT_PBKDF2_ITERATIONS = 310_000
TEST_PBKDF2_ITERATIONS = 10_000
PBKDF2_ITERATIONS = DEFAULT_PBKDF2_ITERATIONS
SALT_BYTES = 16
TOKEN_BYTES = 32
HASH_PREFIX = f"pbkdf2_{PBKDF2_ALGORITHM}"

_dummy_hash_cache: dict[int, str] = {}


def set_pbkdf2_iterations(iterations: int) -> None:
    """Configure PBKDF2 iteration count (use TEST_PBKDF2_ITERATIONS in tests only)."""
    global PBKDF2_ITERATIONS
    if iterations <= 0:
        raise ValueError("PBKDF2 iteration count must be positive.")
    PBKDF2_ITERATIONS = iterations


def hash_password(password: str, *, iterations: int | None = None) -> str:
    """Hash a plaintext password with a random salt using PBKDF2-SHA256."""
    effective_iterations = iterations if iterations is not None else PBKDF2_ITERATIONS
    salt = secrets.token_bytes(SALT_BYTES)
    derived = hashlib.pbkdf2_hmac(
        PBKDF2_ALGORITHM,
        password.encode("utf-8"),
        salt,
        effective_iterations,
    )
    return f"{HASH_PREFIX}${effective_iterations}${salt.hex()}${derived.hex()}"


def get_dummy_password_hash() -> str:
    """Return a cached dummy PBKDF2 hash matching active iterations for timing equalization."""
    iters = PBKDF2_ITERATIONS
    cached = _dummy_hash_cache.get(iters)
    if cached is None:
        cached = hash_password("dummy-timing-equalizer-not-a-real-password", iterations=iters)
        _dummy_hash_cache[iters] = cached
    return cached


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
