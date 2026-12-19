"""Shared FastAPI dependencies for auth, ownership checks, and rate limiting."""

import contextlib
import ipaddress
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from app.ai.synthesizer import YearInReviewSynthesizer
from app.auth.security import hash_session_token
from app.config import Settings
from app.models.auth import UserPublic, WorkspaceSummary
from app.storage.factory import AnyRepository
from app.storage.object_store import NeonObjectStore

SESSION_COOKIE_NAME = "yir_session"


class SlidingWindowRateLimiter:
    """Bounded in-memory sliding-window IP rate limiter."""

    def __init__(
        self,
        max_requests: int = 120,
        window_seconds: int = 60,
        max_keys: int = 10_000,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()

    def _prune_expired(self, cutoff: float) -> None:
        empty_keys: list[str] = []
        for key, bucket in self._hits.items():
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if not bucket:
                empty_keys.append(key)
        for key in empty_keys:
            self._hits.pop(key, None)

    def check(self, client_key: str) -> None:
        """Raise HTTP 429 if client_key exceeded max_requests in window_seconds."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket = self._hits.get(client_key)
        if bucket is not None:
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            self._hits.move_to_end(client_key)
        else:
            if len(self._hits) >= self.max_keys:
                self._prune_expired(cutoff)
            while len(self._hits) >= self.max_keys:
                self._hits.popitem(last=False)
            bucket = deque()
            self._hits[client_key] = bucket

        if len(bucket) >= self.max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please wait and try again.",
            )
        bucket.append(now)


def get_app_settings(request: Request) -> Settings:
    """Return Settings attached to the FastAPI app state."""
    settings: Settings = request.app.state.settings
    return settings


def get_repo(request: Request) -> AnyRepository:
    """Return active repository (Postgres or SQLite) attached to app state."""
    repo: AnyRepository = request.app.state.repo
    return repo


def get_object_store(request: Request) -> NeonObjectStore:
    """Return NeonObjectStore attached to app state."""
    store: NeonObjectStore = request.app.state.object_store
    return store


def get_synthesizer(request: Request) -> YearInReviewSynthesizer:
    """Return YearInReviewSynthesizer attached to the FastAPI app state."""
    synthesizer: YearInReviewSynthesizer = request.app.state.synthesizer
    return synthesizer


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
RepoDep = Annotated[AnyRepository, Depends(get_repo)]
ObjectStoreDep = Annotated[NeonObjectStore, Depends(get_object_store)]
SynthesizerDep = Annotated[YearInReviewSynthesizer, Depends(get_synthesizer)]


def rate_limit_dependency(
    max_requests: int = 60,
    window_seconds: int = 60,
) -> Callable[[Request], None]:
    """Create a FastAPI dependency enforcing a per-IP sliding-window limit."""
    limiter = SlidingWindowRateLimiter(max_requests=max_requests, window_seconds=window_seconds)

    def _enforce(request: Request) -> None:
        if getattr(request.app.state, "disable_rate_limit", False):
            return
        peer_ip = request.client.host if request.client is not None else "unknown"
        client_ip = peer_ip
        settings: Settings = request.app.state.settings
        trusted_proxies = settings.trusted_proxies_set
        if "*" in trusted_proxies or peer_ip in trusted_proxies:
            trusted = True
        else:
            try:
                peer = ipaddress.ip_address(peer_ip)
                trusted = any(
                    entry != "*" and peer in ipaddress.ip_network(entry, strict=False)
                    for entry in trusted_proxies
                )
            except ValueError:
                trusted = False
        forwarded = request.headers.get("x-forwarded-for")
        if trusted and forwarded:
            # Use the first address only when the direct peer is a configured proxy.
            candidate = forwarded.split(",", 1)[0].strip()
            with contextlib.suppress(ValueError):
                client_ip = str(ipaddress.ip_address(candidate))
        limiter.check(client_ip)

    return _enforce


async def get_current_user(request: Request, repo: RepoDep) -> UserPublic:
    """Authenticate caller from the HttpOnly yir_session cookie."""
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    token_hash = hash_session_token(raw_token)
    user = await repo.get_valid_session_user(token_hash)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is invalid or expired.",
        )
    return user


CurrentUserDep = Annotated[UserPublic, Depends(get_current_user)]


def require_non_guest(user: CurrentUserDep) -> UserPublic:
    """Reject mutating actions (upload, workspace creation) for guest accounts."""
    if user.role == "guest":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Guest sandbox sessions are read-only for uploads and workspace creation.",
        )
    return user


NonGuestUserDep = Annotated[UserPublic, Depends(require_non_guest)]


async def get_owned_workspace(
    workspace_id: str,
    user: UserPublic,
    repo: AnyRepository,
) -> WorkspaceSummary:
    """Fetch workspace and enforce owner_user_id == user.id."""
    workspace = await repo.get_workspace_by_id(workspace_id)
    if workspace is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found.",
        )
    if workspace.owner_user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this workspace.",
        )
    return workspace
