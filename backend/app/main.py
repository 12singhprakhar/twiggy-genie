from asyncio import to_thread
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from threading import Event, Thread

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route
from starlette.staticfiles import StaticFiles

from app.api.accounts import router as accounts
from app.api.commerce import router as commerce
from app.api.genie import router as genie
from app.api.health import router
from app.auth.limits import RateLimiter
from app.config import Settings
from app.database import make_engine
from app.errors import register_handlers
from app.logging_config import configure_logging
from app.mcp.transport import Endpoint, manager
from app.simulator.worker import run


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()
    logger = configure_logging(config.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.engine = make_engine(config)
        stop = Event()
        worker = Thread(
            target=run,
            args=(app.state.engine, config.transition_seconds, stop),
            daemon=True,
        )
        if config.simulator_enabled:
            worker.start()
        try:
            app.state.mcp = manager(config)
            async with app.state.mcp.run():
                yield
        finally:
            stop.set()
            if worker.is_alive():
                await to_thread(worker.join)
            app.state.engine.dispose()

    app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
    app.state.settings = config
    app.state.limiter = RateLimiter()
    register_handlers(app, logger)
    app.include_router(router)
    app.include_router(accounts)
    app.include_router(commerce)
    app.include_router(genie)
    app.router.routes.append(
        Route("/mcp", Endpoint(), methods=["GET", "POST", "DELETE"], name="mcp")
    )

    if config.web_dist:
        index = config.web_dist / "index.html"
        if not index.is_file():
            raise RuntimeError("Missing frontend build")
        app.mount(
            "/assets", StaticFiles(directory=config.web_dist / "assets"), name="assets"
        )

        async def shell(request: Request):
            return FileResponse(index, headers={"Cache-Control": "no-cache"})

        for path in (
            "/",
            "/login",
            "/signup",
            "/browse",
            "/orders",
            "/orders/{key}",
            "/profile",
            "/status",
        ):
            app.router.routes.append(Route(path, shell, methods=["GET"]))

    @app.middleware("http")
    async def log_request(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        if request.url.path.startswith("/api/") or request.url.path == "/mcp":
            response.headers["Cache-Control"] = "no-store"
        if response.headers.get("content-type", "").startswith("text/event-stream"):
            response.headers["Cache-Control"] = "no-store, no-transform"
            response.headers["X-Accel-Buffering"] = "no"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        logger.info(
            "request", extra={"method": request.method, "status": response.status_code}
        )
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[str(url).rstrip("/") for url in config.cors_origins]
        + config.mcp_allowed_origins,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "MCP-Protocol-Version",
            "Mcp-Session-Id",
            "Last-Event-ID",
        ],
        expose_headers=["Mcp-Session-Id", "MCP-Protocol-Version", "WWW-Authenticate"],
    )
    if config.app_env == "production":
        allowed_origins = set(config.mcp_allowed_origins) | {
            str(url).rstrip("/") for url in config.cors_origins
        }

        @app.middleware("http")
        async def boundary(request: Request, call_next):
            hosts = request.headers.getlist("host")
            origins = request.headers.getlist("origin")
            if len(hosts) != 1 or hosts[0].lower() not in config.mcp_allowed_hosts:
                return JSONResponse(
                    {"error": {"code": "INVALID_HOST"}}, status_code=400
                )
            if origins and (len(origins) != 1 or origins[0] not in allowed_origins):
                return JSONResponse(
                    {"error": {"code": "INVALID_ORIGIN"}}, status_code=403
                )
            return await call_next(request)

    return app
