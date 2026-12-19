"""Neon Auth (Managed Better Auth) JWKS verification and session exchange helpers."""

from __future__ import annotations

import json
import time
from typing import Any
from urllib.parse import urlparse

import httpx
import jwt
from jwt.algorithms import get_default_algorithms

from app.config import Settings

_JWKS_CACHE_TTL_SECONDS = 300.0
_jwks_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def derive_issuer(auth_base_url: str) -> str:
    """Return the JWT issuer origin from NEON_AUTH_BASE_URL."""
    parsed = urlparse(auth_base_url.strip())
    if not parsed.scheme or not parsed.netloc:
        return ""
    return f"{parsed.scheme}://{parsed.netloc}"


async def fetch_jwks(jwks_url: str, *, force_refresh: bool = False) -> dict[str, Any]:
    """Fetch and cache the Neon Auth JWKS document."""
    now = time.monotonic()
    cached = _jwks_cache.get(jwks_url)
    if cached is not None and not force_refresh and (now - cached[0]) < _JWKS_CACHE_TTL_SECONDS:
        return cached[1]

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(jwks_url)
        response.raise_for_status()
        payload = response.json()

    if not isinstance(payload, dict) or not isinstance(payload.get("keys"), list):
        raise ValueError("Invalid JWKS payload received from Neon Auth.")

    _jwks_cache[jwks_url] = (now, payload)
    return payload


def _select_jwk(jwks: dict[str, Any], kid: str | None) -> dict[str, Any]:
    keys = jwks.get("keys", [])
    if not isinstance(keys, list) or not keys:
        raise ValueError("Neon Auth JWKS contains no keys.")
    if kid:
        for key in keys:
            if isinstance(key, dict) and key.get("kid") == kid:
                return key
    first = keys[0]
    if not isinstance(first, dict):
        raise ValueError("Invalid JWK entry in Neon Auth JWKS.")
    return first


async def verify_neon_jwt(token: str, settings: Settings) -> dict[str, Any]:
    """Verify a Neon Auth JWT against NEON_AUTH_JWKS_URL and return decoded claims."""
    if not settings.neon_auth_enabled:
        raise ValueError("Neon Auth is not configured.")

    header = jwt.get_unverified_header(token)
    alg = str(header.get("alg", "EdDSA"))
    kid = str(header["kid"]) if header.get("kid") is not None else None

    jwks = await fetch_jwks(settings.neon_auth_jwks_url)
    jwk = _select_jwk(jwks, kid)
    algorithms = get_default_algorithms()
    if alg not in algorithms:
        raise ValueError(f"Unsupported JWT signing algorithm: {alg}")

    public_key = algorithms[alg].from_jwk(json.dumps(jwk))
    issuer = derive_issuer(settings.neon_auth_base_url)

    decode_kwargs: dict[str, Any] = {
        "algorithms": [alg],
        "options": {"verify_aud": False},
    }
    if issuer:
        decode_kwargs["issuer"] = issuer

    claims: dict[str, Any] = jwt.decode(token, public_key, **decode_kwargs)
    return claims


async def fetch_neon_auth_health(settings: Settings) -> dict[str, Any]:
    """Check that NEON_AUTH_BASE_URL and NEON_AUTH_JWKS_URL are reachable."""
    if not settings.neon_auth_enabled:
        return {"enabled": False}

    jwks = await fetch_jwks(settings.neon_auth_jwks_url, force_refresh=True)
    key_count = len(jwks.get("keys", []))
    return {
        "enabled": True,
        "jwks_reachable": True,
        "key_count": key_count,
        "issuer": derive_issuer(settings.neon_auth_base_url),
    }
