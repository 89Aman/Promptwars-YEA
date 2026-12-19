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
_DISALLOWED_ALGS = frozenset({"none", "hs256", "hs384", "hs512"})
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


def _select_jwk(jwks: dict[str, Any], kid: str | None) -> dict[str, Any] | None:
    keys = jwks.get("keys", [])
    if not isinstance(keys, list) or not keys:
        raise ValueError("Neon Auth JWKS contains no keys.")
    if kid is not None:
        for key in keys:
            if isinstance(key, dict) and key.get("kid") == kid:
                return key
        return None
    first = keys[0]
    if not isinstance(first, dict):
        raise ValueError("Invalid JWK entry in Neon Auth JWKS.")
    return first


async def verify_neon_jwt(token: str, settings: Settings) -> dict[str, Any]:
    """Verify a Neon Auth JWT against NEON_AUTH_JWKS_URL and return decoded claims."""
    if not settings.neon_auth_enabled:
        raise ValueError("Neon Auth is not configured.")

    header = jwt.get_unverified_header(token)
    raw_alg = header.get("alg")
    if not isinstance(raw_alg, str) or not raw_alg.strip():
        raise ValueError("JWT header is missing a valid signing algorithm.")
    alg = raw_alg.strip()
    if alg.lower() in _DISALLOWED_ALGS:
        raise ValueError(f"Disallowed JWT signing algorithm: {alg}")

    allowed_algs = settings.neon_auth_allowed_algs_list
    if alg not in allowed_algs:
        raise ValueError(f"JWT signing algorithm not in allowlist: {alg}")

    kid = str(header["kid"]) if header.get("kid") is not None else None
    jwks = await fetch_jwks(settings.neon_auth_jwks_url)
    jwk = _select_jwk(jwks, kid)
    if jwk is None and kid is not None:
        # Refresh once to handle Neon Auth key rotation cleanly.
        jwks = await fetch_jwks(settings.neon_auth_jwks_url, force_refresh=True)
        jwk = _select_jwk(jwks, kid)
    if jwk is None:
        raise ValueError(f"No matching JWK for kid: {kid}")

    jwk_alg = jwk.get("alg")
    if jwk_alg is not None and str(jwk_alg).strip() != alg:
        raise ValueError("JWK alg does not match JWT header alg.")

    algorithms = get_default_algorithms()
    if alg not in algorithms:
        raise ValueError(f"Unsupported JWT signing algorithm: {alg}")

    public_key = algorithms[alg].from_jwk(json.dumps(jwk))
    issuer = derive_issuer(settings.neon_auth_base_url)
    audience = settings.neon_auth_audience.strip() or issuer

    decode_kwargs: dict[str, Any] = {
        "algorithms": allowed_algs,
        "options": {"verify_aud": True},
        "audience": audience,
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
