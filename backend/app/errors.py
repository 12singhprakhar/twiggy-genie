import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException


def register_handlers(app: FastAPI, logger: logging.Logger) -> None:
    @app.exception_handler(Exception)
    @app.exception_handler(SQLAlchemyError)
    @app.exception_handler(HTTPException)
    @app.exception_handler(RequestValidationError)
    async def handle_error(request: Request, exc: Exception) -> JSONResponse:
        headers = None
        if isinstance(exc, HTTPException):
            status, message, headers = exc.status_code, exc.detail, exc.headers
        elif isinstance(exc, RequestValidationError):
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
