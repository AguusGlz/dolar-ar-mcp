"""Request limit for the HTTP version."""

import math
import os
import time
from collections import Counter
from collections.abc import Callable

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

WINDOW_SECONDS = 60


def requests_per_minute() -> int:
    value = os.environ.get("MCP_RATE_LIMIT_PER_MINUTE", "60")
    if not value.isdecimal() or int(value) == 0:
        raise ValueError("MCP_RATE_LIMIT_PER_MINUTE must be a whole number above zero")
    return int(value)


def client_address(request: Request) -> str:
    # Vercel overwrites this header. Anywhere else the caller could make it up.
    if os.environ.get("VERCEL"):
        forwarded = request.headers.get("x-vercel-forwarded-for")
        if forwarded:
            return forwarded
    return request.client.host if request.client else "unknown"


class RateLimit:
    """Limits requests per client address in one-minute windows.

    Counters live in this process. On serverless functions each instance counts on its own.
    """

    def __init__(
        self, app: ASGIApp, limit: int, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._app = app
        self._limit = limit
        self._clock = clock
        self._window_start = clock()
        self._counts: Counter[str] = Counter()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        now = self._clock()
        if now - self._window_start >= WINDOW_SECONDS:
            self._window_start = now
            self._counts.clear()
        address = client_address(Request(scope))
        if self._counts[address] >= self._limit:
            wait = math.ceil(self._window_start + WINDOW_SECONDS - now)
            response = JSONResponse(
                {"error": f"Too many requests. Try again in {wait} seconds."},
                status_code=429,
                headers={"Retry-After": str(wait)},
            )
            await response(scope, receive, send)
            return
        self._counts[address] += 1
        await self._app(scope, receive, send)
