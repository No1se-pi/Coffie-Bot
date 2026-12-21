"""Structured logging configuration shared by API, bot, worker, and CLI."""

from __future__ import annotations

import logging
import logging.config
import re
import sys
from typing import Any, cast

import structlog


def safe_fields(_logger: object, _method: str, event: dict[str, Any]) -> dict[str, Any]:
    # Do not stringify exceptions, SQL parameters or third-party access logs.
    exc = event.pop("exc_info", None)
    if exc:
        error = sys.exc_info()[1] if exc is True else exc[1] if isinstance(exc, tuple) else exc
        if error is not None:
            event["error_code"] = type(error).__name__
    event.pop("stack_info", None)
    if "_record" in event or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,96}", str(event.get("event", ""))):
        event["event"] = "external_log"
    allowed = {
        "event",
        "timestamp",
        "level",
        "logger",
        "service",
        "request_id",
        "correlation_id",
        "operation_id",
        "duration_ms",
        "outcome",
        "status",
        "route",
        "error_code",
        "diagnostic_code",
        "build",
        "stage",
        "flow",
        "width",
        "platform",
        "visible",
        "online",
        "elapsed",
        "api",
        "app_version",
        "environment",
        "attempts",
        "claimed",
        "sent",
        "failed",
        "stale",
        "retry",
        "command",
        "_record",
        "_from_structlog",
    }
    for key in ("request_id", "correlation_id", "operation_id", "error_code"):
        if key in event and not re.fullmatch(r"[a-zA-Z0-9._-]{1,96}", str(event[key])):
            event.pop(key)
    return {k: v for k, v in event.items() if k in allowed}


def configure_logging(*, level: str = "INFO", json_logs: bool = True) -> None:
    """Configure stdlib logging and structlog without serialising application secrets."""

    resolved_level = getattr(logging, level.upper(), logging.INFO)
    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        safe_fields,
    ]
    renderer: Any = (
        structlog.processors.JSONRenderer()
        if json_logs
        else structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty())
    )

    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "default": {
                    "()": structlog.stdlib.ProcessorFormatter,
                    "foreign_pre_chain": shared_processors,
                    "processors": [
                        structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                        renderer,
                    ],
                }
            },
            "handlers": {
                "default": {
                    "class": "logging.StreamHandler",
                    "formatter": "default",
                    "stream": "ext://sys.stdout",
                }
            },
            "root": {"handlers": ["default"], "level": resolved_level},
            "loggers": {
                "uvicorn": {"handlers": ["default"], "level": resolved_level, "propagate": False},
                "uvicorn.access": {
                    "handlers": ["default"],
                    "level": "WARNING",
                    "propagate": False,
                },
            },
        }
    )
    structlog.configure(
        processors=[*shared_processors, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        wrapper_class=structlog.stdlib.BoundLogger,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    return cast(structlog.stdlib.BoundLogger, structlog.get_logger(name))


def observe_event(name: str, event: str, **fields: object) -> None:
    """Optional technical traces must never replace a response or roll back a payment."""
    try:
        get_logger(name).info(event, **fields)
    except Exception:
        # Never log the exception through the same failed sink. Audit rows are mandatory.
        return
