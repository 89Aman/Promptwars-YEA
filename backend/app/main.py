"""FastAPI application factory with lifespan seeding, CORS, security headers, and SPA mount."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.ai.client import build_ai_client
from app.ai.synthesizer import YearInReviewSynthesizer
from app.api.routes import analyze, auth, ingest, plan, qa, story, workspaces
from app.auth.seed_demo import seed_demo_data
from app.config import Settings, get_settings
from app.storage.factory import create_repository
from app.storage.object_store import NeonObjectStore


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI instance (supports injecting test settings)."""
    resolved_settings = settings if settings is not None else get_settings()

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        repo = create_repository(resolved_settings)
        await repo.init_db()
        object_store = NeonObjectStore(resolved_settings)
        ai_client = build_ai_client(resolved_settings)
        synthesizer = YearInReviewSynthesizer(ai_client, resolved_settings)

        app_instance.state.settings = resolved_settings
        app_instance.state.repo = repo
        app_instance.state.object_store = object_store
        app_instance.state.synthesizer = synthesizer

        if resolved_settings.auth_demo_mode:
            await seed_demo_data(repo, resolved_settings)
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

    app_instance.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app_instance.middleware("http")
    async def add_security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    @app_instance.get("/healthz", tags=["health"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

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
                return FileResponse(candidate)
            return FileResponse(index_html)

    return app_instance


app = create_app()
