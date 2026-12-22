"""FastAPI application factory and production ASGI entrypoint."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.errors import install_exception_handlers
from app.core.logging import configure_logging, get_logger, observe_event
from app.db.session import Database, create_database

REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def create_app(*, settings: Settings | None = None, database: Database | None = None) -> FastAPI:
    resolved_settings = settings or get_settings()
    resolved_database = database or create_database(resolved_settings)
    owns_database = database is None

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        configure_logging(
            level=resolved_settings.log_level,
            json_logs=resolved_settings.log_json,
        )
        logger = get_logger(__name__)
        logger.info(
            "application_started",
            app_version=resolved_settings.app_version,
            environment=resolved_settings.app_env,
        )
        try:
            yield
        finally:
            if owns_database:
                await resolved_database.engine.dispose()
            logger.info("application_stopped")

    application = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        debug=resolved_settings.app_debug,
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.database = resolved_database

    if resolved_settings.cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_settings.cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "Idempotency-Key",
                "X-Request-ID",
                "X-Diagnostic-Code",
            ],
        )

    @application.middleware("http")
    async def request_context(request: Request, call_next: Any) -> Response:
        supplied_request_id = request.headers.get("X-Request-ID", "")
        request_id = (
            supplied_request_id
            if REQUEST_ID_PATTERN.fullmatch(supplied_request_id)
            else str(uuid4())
        )
        request.state.request_id = request_id
        structlog.contextvars.clear_contextvars()
        diagnostic = request.headers.get("X-Diagnostic-Code", "")
        if not re.fullmatch(r"CF-[A-F0-9]{12}", diagnostic):
            diagnostic = ""
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            correlation_id=diagnostic or request_id,
            diagnostic_code=diagnostic or None,
            app_version=resolved_settings.app_version,
        )
        trace_write = request.method in {
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
        } and not request.url.path.endswith("/diagnostics")
        if trace_write:
            observe_event(__name__, "request_received", service="backend")
        started = perf_counter()
        code = 500
        try:
            response: Response = await call_next(request)
            code = response.status_code
            if trace_write:
                observe_event(__name__, "response_prepared", service="backend", status=code)
        finally:
            # Only the route template is safe. Paths and queries can contain QR tokens.
            route = getattr(request.scope.get("route"), "path", "unmatched")
            observe_event(
                __name__,
                "http_request",
                service="backend",
                route=route,
                status=code,
                error_code=getattr(request.state, "error_code", None),
                duration_ms=round((perf_counter() - started) * 1000, 2),
                outcome="error" if code >= 400 else "ok",
            )
            structlog.contextvars.clear_contextvars()
        if request.url.path.startswith("/api/") and "cache-control" not in response.headers:
            response.headers["Cache-Control"] = "private, no-store"
        if request.headers.get("X-Client-Platform"):
            from starlette.background import BackgroundTasks

            from app.services.platforms import record

            samples: list[tuple[str, UUID | None, UUID | None, int | None]] = []
            route = request.url.path
            registration = getattr(request.state, "login_result", None)
            if code < 300 and registration:
                uid = registration.identity.user.id
                samples.append(("login", uid, None, None))
                if registration.created:
                    samples.append(("registration", uid, None, None))
            elif code == 401 and route == "/api/v1/me":
                samples.append(("guest", None, None, None))
            elif code >= 400 and route in (
                "/api/v1/auth/password",
                "/api/v1/auth/otp/verify",
                "/api/v1/auth/telegram/web",
                "/api/v1/auth/telegram",
            ):
                samples.append(("auth_error", None, None, None))
            elif code < 300 and hasattr(request.state, "platform_event"):
                samples.append(request.state.platform_event)
            if samples:
                tasks = BackgroundTasks()
                if response.background:
                    tasks.add_task(response.background)
                tasks.add_task(
                    record,
                    resolved_database.session_factory,
                    request.headers["X-Client-Platform"],
                    request.headers.get("X-Client-Build", ""),
                    samples,
                )
                response.background = tasks
        response.headers["X-Request-ID"] = request_id
        return response

    install_exception_handlers(application)
    application.include_router(api_v1_router)
    return application


app = create_app()
