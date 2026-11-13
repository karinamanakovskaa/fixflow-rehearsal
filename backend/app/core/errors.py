"""Uniform error responses: {"error": {code, message, details, request_id}}."""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("fixflow.errors")

# deadlock_detected, serialization_failure: PostgreSQL aborted one of two racing transactions.
RETRYABLE_SQLSTATES = frozenset({"40P01", "40001"})


class ApiError(Exception):
    """Raise from any endpoint or service to return a structured error."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}


def error_body(
    request: Request, code: str, message: str, details: dict[str, Any] | None = None
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
            "request_id": getattr(request.state, "request_id", None),
        }
    }


_HTTP_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    429: "RATE_LIMITED",
}


def install_error_handlers(app: FastAPI) -> None:
    async def api_error(request: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, ApiError)  # noqa: S101 - narrowing for the type checker
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(request, exc.code, exc.message, exc.details),
        )

    async def http_error(request: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, StarletteHTTPException)  # noqa: S101
        code = _HTTP_CODES.get(exc.status_code, "HTTP_ERROR")
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(request, code, str(exc.detail)),
            headers=exc.headers,
        )

    async def validation_error(request: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, RequestValidationError)  # noqa: S101
        errors = [
            {"loc": list(e.get("loc", [])), "msg": e.get("msg", ""), "type": e.get("type", "")}
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=error_body(
                request, "VALIDATION_ERROR", "Request validation failed", {"errors": errors}
            ),
        )

    async def integrity_error(request: Request, exc: Exception) -> JSONResponse:
        # Safety net: a DB constraint rejected the write and no service mapped it to a
        # specific error. Report a conflict; never a success, never the SQL or parameters.
        assert isinstance(exc, IntegrityError)  # noqa: S101
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        return JSONResponse(
            status_code=409,
            content=error_body(
                request,
                "CONSTRAINT_VIOLATION",
                "The change conflicts with existing data",
                {"constraint": constraint} if constraint else None,
            ),
        )

    async def operational_error(request: Request, exc: Exception) -> JSONResponse:
        # Safety net for races PostgreSQL resolves by aborting one transaction (deadlock,
        # serialization failure). The transaction was rolled back, nothing was written:
        # report a retryable conflict instead of a 500.
        assert isinstance(exc, OperationalError)  # noqa: S101
        sqlstate = getattr(exc.orig, "sqlstate", None)
        if sqlstate in RETRYABLE_SQLSTATES:
            logger.warning(
                "concurrent update aborted",
                extra={
                    "fields": {
                        "request_id": getattr(request.state, "request_id", None),
                        "sqlstate": sqlstate,
                    }
                },
            )
            return JSONResponse(
                status_code=409,
                content=error_body(
                    request,
                    "CONCURRENT_UPDATE",
                    "Another change happened at the same time; reload and try again",
                ),
            )
        return await unhandled_error(request, exc)

    async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
        # Log the type and request id only; messages may contain data we must not log.
        logger.error(
            "unhandled error",
            extra={
                "fields": {
                    "request_id": getattr(request.state, "request_id", None),
                    "error_type": type(exc).__name__,
                }
            },
        )
        return JSONResponse(
            status_code=500,
            content=error_body(request, "INTERNAL_ERROR", "Internal server error"),
        )

    app.add_exception_handler(ApiError, api_error)
    app.add_exception_handler(IntegrityError, integrity_error)
    app.add_exception_handler(OperationalError, operational_error)
    app.add_exception_handler(Exception, unhandled_error)
    app.add_exception_handler(StarletteHTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
