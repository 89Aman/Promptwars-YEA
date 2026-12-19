"""FastAPI application factory with lifespan init, CORS, security headers, and SPA mount."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from google.auth.exceptions import DefaultCredentialsError

from app.ai.client import build_ai_client
from app.ai.synthesizer import YearInReviewSynthesizer
from app.api.deps import SESSION_COOKIE_NAME
from app.api.routes import analyze, auth, ingest, plan, qa, story, workspaces
from app.auth.security import (
    DEFAULT_PBKDF2_ITERATIONS,
    TEST_PBKDF2_ITERATIONS,
    set_pbkdf2_iterations,
)
from app.auth.test_account import ensure_test_evaluator_account
from app.config import Settings, get_settings
from app.storage.factory import create_repository
from app.storage.object_store import NeonObjectStore


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI instance (supports injecting test settings)."""
    resolved_settings = settings if settings is not None else get_settings()
    set_pbkdf2_iterations(
        TEST_PBKDF2_ITERATIONS
        if resolved_settings.environment == "test"
        else DEFAULT_PBKDF2_ITERATIONS
    )

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        resolved_settings.validate_production_readiness()
        repo = create_repository(resolved_settings)
        await repo.init_db()
        await ensure_test_evaluator_account(repo)
        object_store = NeonObjectStore(resolved_settings)
        ai_client = build_ai_client(resolved_settings)
        synthesizer = YearInReviewSynthesizer(ai_client, resolved_settings)

        app_instance.state.settings = resolved_settings
        app_instance.state.repo = repo
        app_instance.state.object_store = object_store
        app_instance.state.synthesizer = synthesizer

        try:
            yield
        finally:
            await repo.close()

    app_instance = FastAPI(
        title="Year-in-Review Analyst API",
        version="2.0.0",
        lifespan=lifespan,
    )
    app_instance.state.settings = resolved_settings

    app_instance.add_middleware(GZipMiddleware, minimum_size=500)
    app_instance.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "Accept"],
    )

    @app_instance.exception_handler(DefaultCredentialsError)
    async def handle_default_credentials_error(
        request: Request,
        exc: DefaultCredentialsError,
    ) -> JSONResponse:
        del request, exc
        return JSONResponse(
            status_code=503,
            content={
                "detail": (
                    "Google Cloud Application Default Credentials are not configured. "
                    "Run 'gcloud auth application-default login' locally or attach a "
                    "service account in production."
                )
            },
        )

    allowed_origins = {
        origin.rstrip("/").lower() for origin in resolved_settings.cors_origins_list
    }
    state_changing_methods = frozenset({"POST", "PATCH", "PUT", "DELETE"})

    csp_header = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )

    @app_instance.middleware("http")
    async def verify_csrf_origin(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if request.method in state_changing_methods and SESSION_COOKIE_NAME in request.cookies:
            sec_fetch_site = request.headers.get("sec-fetch-site", "").strip().lower()
            if sec_fetch_site == "cross-site":
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Cross-site state-changing request rejected."},
                )
            request_host = request.headers.get("host", "").strip().lower()
            origin = request.headers.get("origin")
            if origin is not None:
                norm_origin = origin.strip().rstrip("/").lower()
                origin_host = urlparse(norm_origin).netloc.lower()
                if norm_origin not in allowed_origins and (
                    not origin_host or origin_host != request_host
                ):
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "Cross-origin state-changing request rejected."},
                    )
            else:
                referer = request.headers.get("referer")
                if referer is not None:
                    ref_parsed = urlparse(referer.strip())
                    ref_origin = (
                        f"{ref_parsed.scheme}://{ref_parsed.netloc}".lower()
                        if ref_parsed.scheme and ref_parsed.netloc
                        else ""
                    )
                    ref_host = ref_parsed.netloc.lower()
                    if ref_origin not in allowed_origins and (
                        not ref_host or ref_host != request_host
                    ):
                        return JSONResponse(
                            status_code=403,
                            content={"detail": "Cross-origin state-changing request rejected."},
                        )
        return await call_next(request)

    @app_instance.middleware("http")
    async def add_security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = csp_header
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if resolved_settings.cookie_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    @app_instance.get("/healthz", tags=["health"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app_instance.get("/api/v1/health", tags=["health"])
    async def api_health() -> dict[str, Any]:
        return {
            "status": "ok",
            "database": "postgres" if resolved_settings.is_postgres else "sqlite",
            "object_storage": resolved_settings.object_storage_enabled,
            "neon_auth": resolved_settings.neon_auth_enabled,
        }

    api_prefix = "/api/v1"
    app_instance.include_router(auth.router, prefix=api_prefix)
    app_instance.include_router(workspaces.router, prefix=api_prefix)
    app_instance.include_router(ingest.router, prefix=api_prefix)
    app_instance.include_router(analyze.router, prefix=api_prefix)
    app_instance.include_router(qa.router, prefix=api_prefix)
    app_instance.include_router(plan.router, prefix=api_prefix)
    app_instance.include_router(story.router, prefix=api_prefix)

    # Optional static SPA serving for single-container Cloud Run deployments.
    dist_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist_dir.is_dir() and (dist_dir / "index.html").is_file():
        dist_root = dist_dir.resolve()
        index_html = dist_root / "index.html"

        @app_instance.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/") or full_path == "api":
                raise HTTPException(status_code=404, detail="API route not found.")
            candidate = (dist_root / full_path).resolve()
            if full_path and candidate.is_file() and dist_root in candidate.parents:
                headers = (
                    {"Cache-Control": "public, max-age=31536000, immutable"}
                    if full_path.startswith("assets/")
                    else {}
                )
                return FileResponse(candidate, headers=headers)
            return FileResponse(index_html, headers={"Cache-Control": "no-cache"})

    return app_instance


app = create_app()
