import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from app.guardrails.commerce import PolicyError


def register_handlers(app: FastAPI, logger: logging.Logger) -> None:
    @app.exception_handler(PolicyError)
    async def handle_policy(request: Request, exc: PolicyError) -> JSONResponse:
        return JSONResponse(
            {
                "error": {
                    "code": exc.code,
                    "message": exc.code.replace("_", " ").capitalize(),
                    "retryable": False,
                }
            },
            status_code=exc.status,
        )

    @app.exception_handler(Exception)
    @app.exception_handler(SQLAlchemyError)
    @app.exception_handler(HTTPException)
    @app.exception_handler(RequestValidationError)
    async def handle_error(request: Request, exc: Exception) -> JSONResponse:
        headers = None
        if isinstance(exc, HTTPException):
            status, message, headers = exc.status_code, exc.detail, exc.headers
        elif isinstance(exc, RequestValidationError):
            if any(e["loc"][-1:] == ("quantity",) for e in exc.errors()):
                return await handle_policy(
                    request, PolicyError("INVALID_QUANTITY", 422)
                )
            if (
                request.method == "POST"
                and request.url.path == "/api/orders"
                and any(e["type"] == "missing" for e in exc.errors())
            ):
                return await handle_policy(
                    request, PolicyError("CONFIRMATION_REQUIRED")
                )
            status, message = 422, "Invalid request"
        elif isinstance(exc, SQLAlchemyError):
            status, message = 503, "Database unavailable"
            logger.error(
                "database_error",
                extra={
                    "method": request.method,
                    "status": status,
                    "error_type": type(exc).__name__,
                },
            )
        else:
            status, message = 500, "Internal server error"
            logger.error(
                "request_failed",
                extra={
                    "method": request.method,
                    "status": status,
                    "error_type": type(exc).__name__,
                },
            )
        code = {
            401: "UNAUTHORIZED",
            409: "CONFLICT",
            422: "INVALID_REQUEST",
            429: "RATE_LIMITED",
            503: "DATABASE_UNAVAILABLE",
        }.get(status, f"HTTP_{status}")
        return JSONResponse(
            {
                "error": {
                    "code": code,
                    "message": message,
                    "retryable": status in (429, 503),
                }
            },
            status_code=status,
            headers=headers,
        )
