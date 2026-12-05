"""FastAPI application factory."""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from studyflow import __version__
from studyflow.api import auth, imports, plan, semester
from studyflow.config import Settings, get_settings
from studyflow.db import Database
from studyflow.services.context import AppContext
from studyflow.services.seed import seed_catalog

log = logging.getLogger("studyflow")

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_HEADER = "x-requested-with"

API_CSP = "default-src 'none'; frame-ancestors 'none'"
APP_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; "
    "frame-ancestors 'none'"
)


def _json_log(**fields: object) -> None:
    log.info(json.dumps(fields, default=str))


def create_app(settings: Settings | None = None, ctx: AppContext | None = None) -> FastAPI:
    settings = settings or get_settings()
    ctx = ctx or AppContext(settings=settings, db=Database(settings.database_url))
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if settings.env != "prod":
            ctx.db.create_all()  # production uses Alembic migrations (see Dockerfile entrypoint)
        with ctx.db.sessionmaker() as db:
            seed_catalog(db)
        yield

    app = FastAPI(
        title="StudyFlow API",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs" if settings.env != "prod" else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if settings.env != "prod" else None,
    )
    app.state.ctx = ctx

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["content-type", CSRF_HEADER],
        )

    @app.middleware("http")
    async def security(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        request_id = request.headers.get("x-request-id", "")[:64] or uuid.uuid4().hex
        started = time.perf_counter()
        is_api = request.url.path.startswith("/api/")
        # CSRF: state-changing API calls must carry a custom header. Browsers only send one
        # cross-origin after a CORS preflight, which this server refuses for unknown origins.
        if is_api and request.method in UNSAFE and request.headers.get(CSRF_HEADER) != "StudyFlow":
            response: Response = JSONResponse(
                {"detail": "Missing X-Requested-With header."}, status_code=status.HTTP_403_FORBIDDEN
            )
        else:
            response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        response.headers.setdefault("Content-Security-Policy", API_CSP if is_api else APP_CSP)
        if is_api:
            response.headers["Cache-Control"] = "no-store"
        if settings.cookie_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        _json_log(
            event="request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            ms=round((time.perf_counter() - started) * 1000, 1),
            request_id=request_id,
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        problems = []
        for err in exc.errors():
            where = ".".join(str(p) for p in err.get("loc", ())[1:]) or "request"
            message = str(err.get("msg", "Invalid value")).removeprefix("Value error, ")
            problems.append({"field": where, "message": message})
        return JSONResponse(
            {"detail": problems[0]["message"] if problems else "Invalid request.", "problems": problems},
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        _json_log(event="error", path=request.url.path, error=type(exc).__name__)
        log.exception("unhandled error")
        return JSONResponse(
            {"detail": "Something went wrong on our side. Please try again."},
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    api_prefix = "/api/v1"
    app.include_router(auth.router, prefix=api_prefix)
    app.include_router(plan.router, prefix=api_prefix)
    app.include_router(semester.router, prefix=api_prefix)
    app.include_router(imports.router, prefix=api_prefix)
    app.include_router(imports.settings_router, prefix=api_prefix)

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/readyz", include_in_schema=False)
    def readyz() -> JSONResponse:
        try:
            with ctx.db.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:
            return JSONResponse({"status": "db unavailable"}, status_code=503)
        return JSONResponse({"status": "ready"})

    static_dir = Path(settings.static_dir) if settings.static_dir else None
    if static_dir and static_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")
        index = static_dir / "index.html"

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> Response:
            candidate = (static_dir / path).resolve()
            if path and candidate.is_file() and static_dir.resolve() in candidate.parents:
                return FileResponse(candidate)
            if path.startswith("api/"):
                return JSONResponse({"detail": "Not found."}, status_code=404)
            return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app
