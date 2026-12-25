"""Single-worker limiter. Never retain submitted credentials."""

from collections.abc import AsyncIterator
from threading import BoundedSemaphore, Lock
from time import monotonic

from fastapi import HTTPException, Request


class RateLimiter:
    def __init__(self) -> None:
        self.lock = Lock()
        self.password_slots = BoundedSemaphore(4)
        self.buckets: dict[tuple[str, str], tuple[float, int]] = {}

    def check(self, scope: str, client: str, maximum: int) -> None:
        key = (scope, client)
        with self.lock:
            now = monotonic()
            if len(self.buckets) >= 10000:
                self.buckets = {k: v for k, v in self.buckets.items() if v[0] > now}
            end, count = self.buckets.get(key, (now + 60, 0))
            if now >= end:
                end, count = now + 60, 0
            if count >= maximum or (
                key not in self.buckets and len(self.buckets) >= 10000
            ):
                raise HTTPException(
                    429,
                    "Too many requests",
                    headers={"Retry-After": str(max(1, int(end - now) + 1))},
                )
            self.buckets[key] = (end, count + 1)


async def throttle(request: Request) -> AsyncIterator[None]:
    scope = request.scope["route"].name
    peer = request.client.host if request.client else "unknown"
    request.app.state.limiter.check(
        scope,
        peer,
        {
            "signup": 10,
            "login": 20,
            "evaluation": request.app.state.settings.eval_requests_per_minute,
        }[scope],
    )
    if scope == "evaluation":
        yield
        return
    # Bound concurrent Argon2 allocations to about 256 MiB per worker.
    slots = request.app.state.limiter.password_slots
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "Busy, retry shortly", headers={"Retry-After": "1"})
    try:
        yield
    finally:
        slots.release()
