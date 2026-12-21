from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.accounts import router as accounts
from app.api.health import router
from app.auth.limits import RateLimiter
from app.config import Settings
from app.database import make_engine
from app.errors import register_handlers
from app.logging_config import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()
    logger = configure_logging(config.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.engine = make_engine(config)
        try:
            yield
        finally:
            app.state.engine.dispose()

    app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
    app.state.settings = config
    app.state.limiter = RateLimiter()
    register_handlers(app, logger)
    app.include_router(router)
    app.include_router(accounts)

    @app.middleware("http")
    async def log_request(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        logger.info(
            "request", extra={"method": request.method, "status": response.status_code}
        )
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[str(url).rstrip("/") for url in config.cors_origins],
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Authorization", "Content-Type"],
    )
    return app
