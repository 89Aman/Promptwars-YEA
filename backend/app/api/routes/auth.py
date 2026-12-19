"""Authentication routes with registration, login, Neon Auth exchange, and HttpOnly cookies."""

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
    get_dummy_password_hash,
    hash_password,
    hash_session_token,
    verify_password,
)
from app.models.auth import UserPublic, WorkspaceSummary
from app.storage.factory import DuplicateEmailError

router = APIRouter(prefix="/auth", tags=["auth"])

_auth_rate_limit = rate_limit_dependency(max_requests=30, window_seconds=60)


class RegisterRequest(BaseModel):
    """Payload to create a new member account and starter workspace."""

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=256)
    display_name: str = Field(min_length=1, max_length=80)


class LoginRequest(BaseModel):
    """Credentials payload for email/password sign-in."""

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class AuthSessionResponse(BaseModel):
    """User and accessible workspace list returned on auth and session checks."""

    user: UserPublic
    workspaces: list[WorkspaceSummary]


class LogoutResponse(BaseModel):
    """Logout confirmation payload."""

    ok: bool = True


class AuthProvidersResponse(BaseModel):
    """Public auth provider capabilities (contains no secrets)."""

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


async def _issue_session(
    response: Response,
    repo: RepoDep,
    settings: SettingsDep,
    user_id: str,
) -> None:
    raw_token = generate_session_token()
    token_hash = hash_session_token(raw_token)
    expires_at = (datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours)).isoformat()
    await repo.create_session(
        user_id=user_id,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    _set_session_cookie(
        response,
        raw_token,
        max_age_seconds=settings.session_ttl_hours * 3600,
        cookie_secure=settings.cookie_secure,
    )


@router.post(
    "/register",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_auth_rate_limit)],
)
async def register(
    payload: RegisterRequest,
    response: Response,
    repo: RepoDep,
    settings: SettingsDep,
) -> AuthSessionResponse:
    """Register a new user account, create an empty workspace, and start a session."""
    email = payload.email.strip().lower()
    display_name = payload.display_name.strip()
    if "@" not in email or not display_name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A valid email address and display name are required.",
        )

    raw_token = generate_session_token()
    token_hash = hash_session_token(raw_token)
    expires_at = (datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours)).isoformat()
    try:
        user_public, workspace = await repo.register_user_with_workspace_and_session(
            email=email,
            display_name=display_name,
            password_hash=hash_password(payload.password),
            workspace_name="My 2026 Review",
            workspace_type="personal",
            year=2026,
            token_hash=token_hash,
            expires_at=expires_at,
        )
    except DuplicateEmailError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with that email already exists.",
        ) from exc

    _set_session_cookie(
        response,
        raw_token,
        max_age_seconds=settings.session_ttl_hours * 3600,
        cookie_secure=settings.cookie_secure,
    )
    await repo.log_audit(
        user_id=user_public.id,
        workspace_id=workspace.id,
        event_type="register",
        metadata={"email": user_public.email},
    )
    return AuthSessionResponse(user=user_public, workspaces=[workspace])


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
        # Equalize password-verification timing to avoid email enumeration.
        verify_password(payload.password, get_dummy_password_hash())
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

    await _issue_session(response, repo, settings, user_public.id)
    await repo.log_audit(
        user_id=user_public.id,
        workspace_id=None,
        event_type="login",
        metadata={"email": user_public.email},
    )

    workspaces = await repo.list_workspaces_for_user(user_public.id)
    return AuthSessionResponse(user=user_public, workspaces=workspaces)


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
    if claims.get("email_verified") is not True:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email must be verified with Neon Auth before signing in.",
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

    await _issue_session(response, repo, settings, user_public.id)
    await repo.log_audit(
        user_id=user_public.id,
        workspace_id=None,
        event_type="login_neon_auth",
        metadata={"provider": "neon_auth"},
    )
    workspaces = await repo.list_workspaces_for_user(user_public.id)
    return AuthSessionResponse(user=user_public, workspaces=workspaces)


@router.get("/me", response_model=AuthSessionResponse)
async def get_me(
    user: CurrentUserDep,
    repo: RepoDep,
) -> AuthSessionResponse:
    """Return the authenticated user and their accessible workspaces."""
    workspaces = await repo.list_workspaces_for_user(user.id)
    return AuthSessionResponse(user=user, workspaces=workspaces)
