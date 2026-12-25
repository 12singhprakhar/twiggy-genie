"""The SDK owns protocol processing. FastAPI owns authentication and lifespan."""

from asyncio import to_thread

from fastapi import HTTPException
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from app.auth.dependencies import authenticate
from app.config import Settings
from app.mcp.tools import TOOLS, error, invoke


def manager(config: Settings) -> StreamableHTTPSessionManager:
    server = Server("twiggy-genie")
    definitions = [spec.tool(name) for name, spec in TOOLS.items()]

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        return definitions

    # Pydantic validates before dispatch, without echoing invalid values in SDK errors.
    @server.call_tool(validate_input=False)
    async def call_tool(name: str, arguments: dict) -> types.CallToolResult:
        request = server.request_context.request
        if not isinstance(request, Request):
            return error("UNAUTHORIZED")
        # Stateless SDK metadata carries the current HTTP request, never a global user.
        try:
            return await to_thread(
                invoke,
                name,
                arguments,
                request.app.state.engine,
                config,
                request.headers["authorization"].split(" ", 1)[1],
            )
        except Exception:  # noqa: BLE001 - never return raw SDK/driver exceptions to a model
            return error("INTERNAL_ERROR")

    security = TransportSecuritySettings(
        allowed_hosts=config.mcp_allowed_hosts,
        allowed_origins=[str(value).rstrip("/") for value in config.cors_origins]
        + config.mcp_allowed_origins,
    )
    return StreamableHTTPSessionManager(
        server,
        stateless=True,
        json_response=True,
        security_settings=security,
        max_request_body_size=256 * 1024,
    )


def check_request(request: Request) -> None:
    values = request.headers.getlist("authorization")
    scheme, _, token = values[0].partition(" ") if len(values) == 1 else ("", "", "")
    if scheme.lower() != "bearer" or not token or any(c.isspace() for c in token):
        raise HTTPException(401)
    with Session(request.app.state.engine) as db:
        authenticate(db, request.app.state.settings, token)


class Endpoint:
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope)
        try:
            await to_thread(check_request, request)
        except HTTPException:
            response = JSONResponse(
                {
                    "error": {
                        "code": "UNAUTHORIZED",
                        "message": "Valid bearer token required",
                        "retryable": False,
                    }
                },
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        except SQLAlchemyError:
            await JSONResponse(
                {"error": {"code": "DATABASE_UNAVAILABLE", "retryable": True}},
                status_code=503,
            )(scope, receive, send)
            return
        await request.app.state.mcp.handle_request(scope, receive, send)
