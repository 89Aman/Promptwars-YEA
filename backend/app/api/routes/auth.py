"""Authentication routes with HttpOnly cookie sessions."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from app.api.deps import (
    SESSION_COOKIE_NAME,
    CurrentUserDep,
    RepoDep,
    SettingsDep,
    rate_limit_dependency,
)
from app.auth.neon_auth import verify_neon_jwt
from app.auth.security import (
    generate_session_token,
    hash_password,
    hash_session_token,
    verify_password,
)
from app.auth.seed_demo import GUEST_DEMO_EMAIL, clone_guest_sandbox
from app.models.auth import UserPublic, WorkspaceSummary

router = APIRouter(prefix="/auth", tags=["auth"])

_auth_rate_limit = rate_limit_dependency(max_requests=30, window_seconds=60)


class LoginRequest(BaseModel):
    """Credentials payload for email/password sign-in."""

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class AuthSessionResponse(BaseModel):
    """User and accessible workspace list returned on login and session check."""

    user: UserPublic
    workspaces: list[WorkspaceSummary]
    demo_mode: bool = False


class LogoutResponse(BaseModel):
    """Logout confirmation payload."""

    ok: bool = True


class AuthProvidersResponse(BaseModel):
    """Public auth provider capabilities (contains no secrets)."""

    demo_mode: bool = False
    neon_auth_enabled: bool = False
    neon_auth_base_url: str = ""


class NeonExchangeRequest(BaseModel):
    """Bearer JWT issued by Neon Auth to exchange for an HttpOnly session cookie."""

    token: str = Field(min_length=10, max_length=4096)


def _set_session_cookie(
    response: Response,
    raw_token: str,
    max_age_seconds: int,
    cookie_secure: bool,
) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=cookie_secure,
        max_age=max_age_seconds,
        path="/",
    )


@router.post(
    "/login",
    response_model=AuthSessionResponse,
    dependencies=[Depends(_auth_rate_limit)],
)
async def login(
    payload: LoginRequest,
    response: Response,
    repo: RepoDep,
    settings: SettingsDep,
) -> AuthSessionResponse:
    """Authenticate user with email and password and set HttpOnly session cookie."""
    email = payload.email.strip().lower()
    auth_row = await repo.get_user_auth_by_email(email)
    if auth_row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    user_public, password_hash = auth_row
    if not verify_password(payload.password, password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    raw_token = generate_session_token()
    token_hash = hash_session_token(raw_token)
    expires_at = (datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours)).isoformat()
    await repo.create_session(
        user_id=user_public.id,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    await repo.log_audit(
        user_id=user_public.id,
        workspace_id=None,
        event_type="login_demo" if user_public.is_demo_account else "login",
        metadata={"email": user_public.email},
    )

    workspaces = await repo.list_workspaces_for_user(user_public.id)
    _set_session_cookie(
        response,
        raw_token,
        max_age_seconds=settings.session_ttl_hours * 3600,
        cookie_secure=settings.cookie_secure,
    )
    return AuthSessionResponse(
        user=user_public,
        workspaces=workspaces,
        demo_mode=settings.auth_demo_mode,
    )


@router.post(
    "/demo-guest",
    response_model=AuthSessionResponse,
    dependencies=[Depends(_auth_rate_limit)],
)
async def demo_guest_login(
    response: Response,
    repo: RepoDep,
    settings: SettingsDep,
) -> AuthSessionResponse:
    """Start an ephemeral read-only guest session with an isolated sandbox workspace."""
    if not settings.auth_demo_mode:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo guest access is disabled.",
        )

    guest_record = await repo.get_user_by_email(GUEST_DEMO_EMAIL)
    if guest_record is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Demo guest account is not initialized.",
        )

    sandbox = await clone_guest_sandbox(repo, settings, guest_record.id)
    raw_token = generate_session_token()
    token_hash = hash_session_token(raw_token)
    expires_at = (datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours)).isoformat()
    await repo.create_session(
        user_id=guest_record.id,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    await repo.log_audit(
        user_id=guest_record.id,
        workspace_id=sandbox.id,
        event_type="login_demo_guest",
        metadata={"sandbox_workspace_id": sandbox.id},
    )

    guest_public = UserPublic(
        id=guest_record.id,
        email=guest_record.email,
        display_name=guest_record.display_name,
        role=guest_record.role,
        is_demo_account=guest_record.is_demo_account,
    )
    _set_session_cookie(
        response,
        raw_token,
        max_age_seconds=settings.session_ttl_hours * 3600,
        cookie_secure=settings.cookie_secure,
    )
    return AuthSessionResponse(
        user=guest_public,
        workspaces=[sandbox],
        demo_mode=settings.auth_demo_mode,
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    request: Request,
    response: Response,
    repo: RepoDep,
) -> LogoutResponse:
    """Revoke current session token and clear the session cookie."""
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if raw_token:
        await repo.delete_session_by_token_hash(hash_session_token(raw_token))
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return LogoutResponse(ok=True)


@router.get("/providers", response_model=AuthProvidersResponse)
async def get_auth_providers(settings: SettingsDep) -> AuthProvidersResponse:
    """Return enabled authentication providers without exposing any secrets."""
    return AuthProvidersResponse(
        demo_mode=settings.auth_demo_mode,
        neon_auth_enabled=settings.neon_auth_enabled,
        neon_auth_base_url=settings.neon_auth_base_url if settings.neon_auth_enabled else "",
    )


@router.post(
    "/neon/exchange",
    response_model=AuthSessionResponse,
    dependencies=[Depends(_auth_rate_limit)],
)
async def exchange_neon_token(
    payload: NeonExchangeRequest,
    response: Response,
    repo: RepoDep,
    settings: SettingsDep,
) -> AuthSessionResponse:
    """Verify a Neon Auth JWT against JWKS and establish an HttpOnly session cookie."""
    if not settings.neon_auth_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Neon Auth is not configured on this server.",
        )

    try:
        claims = await verify_neon_jwt(payload.token, settings)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid Neon Auth token: {type(exc).__name__}.",
        ) from exc

    email_raw = claims.get("email")
    if not isinstance(email_raw, str) or "@" not in email_raw:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Neon Auth token is missing a valid email claim.",
        )
    email = email_raw.strip().lower()
    display_name = str(claims.get("name") or email.split("@", 1)[0]).strip()[:120]

    user_public = await repo.get_user_by_email(email)
    if user_public is None:
        user_public = await repo.create_user(
            email=email,
            display_name=display_name or "Neon User",
            role="member",
            password_hash=hash_password(generate_session_token()),
            is_demo_account=False,
        )

    raw_token = generate_session_token()
    token_hash = hash_session_token(raw_token)
    expires_at = (datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours)).isoformat()
    await repo.create_session(
        user_id=user_public.id,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    await repo.log_audit(
        user_id=user_public.id,
        workspace_id=None,
        event_type="login_neon_auth",
        metadata={"provider": "neon_auth"},
    )
    workspaces = await repo.list_workspaces_for_user(user_public.id)
    _set_session_cookie(
        response,
        raw_token,
        max_age_seconds=settings.session_ttl_hours * 3600,
        cookie_secure=settings.cookie_secure,
    )
    return AuthSessionResponse(
        user=user_public,
        workspaces=workspaces,
        demo_mode=settings.auth_demo_mode,
    )


@router.get("/me", response_model=AuthSessionResponse)
async def get_me(
    user: CurrentUserDep,
    repo: RepoDep,
    settings: SettingsDep,
) -> AuthSessionResponse:
    """Return the authenticated user, their accessible workspaces, and demo_mode flag."""
    workspaces = await repo.list_workspaces_for_user(user.id)
    return AuthSessionResponse(
        user=user,
        workspaces=workspaces,
        demo_mode=settings.auth_demo_mode,
    )
