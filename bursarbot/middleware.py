"""FastAPI/Starlette HTTP middleware for BursarBot.

This is the *transport-layer* middleware (distinct from the LangChain *agent*
middleware in ``agent_middleware.py``). Every HTTP request passes through, in
order:

  1. RequestContextMiddleware — assign a request id, time the request, and add
     ``X-Request-ID`` / ``X-Process-Time`` response headers.
  2. RateLimitMiddleware — a simple in-memory fixed-window limiter per client IP
     (protects the model/DB from bursts; returns HTTP 429 when exceeded).
  3. AuditMiddleware — record one audit entry per request (method, path, status,
     duration, request id) so the API surface is as accountable as the agent.

These are deliberately dependency-free and transparent; in production the
rate limiter would move to Redis and auth would precede all of them.
"""
from __future__ import annotations

import time
import uuid
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from ledgerlens import audit

from . import config


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        request.state.request_id = rid
        start = time.perf_counter()
        response = await call_next(request)
        dur_ms = (time.perf_counter() - start) * 1000
        response.headers["X-Request-ID"] = rid
        response.headers["X-Process-Time"] = f"{dur_ms:.1f}ms"
        request.state.duration_ms = dur_ms
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Fixed-window per-IP limiter (in-memory)."""

    def __init__(self, app, *, limit_per_min: int | None = None):
        super().__init__(app)
        self.limit = limit_per_min or config.RATE_LIMIT_PER_MIN
        self._hits: dict[str, deque] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        # Only throttle the expensive API calls, not static page loads.
        if request.url.path.startswith("/api/"):
            ip = request.client.host if request.client else "unknown"
            now = time.time()
            window = self._hits[ip]
            while window and now - window[0] > 60:
                window.popleft()
            if len(window) >= self.limit:
                return JSONResponse(
                    {"detail": f"Rate limit exceeded ({self.limit}/min). Try again shortly."},
                    status_code=429,
                    headers={"Retry-After": "30"},
                )
            window.append(now)
        return await call_next(request)


class AuditMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            audit.record(
                "api.request", actor="web",
                detail=f"{request.method} {request.url.path} -> {response.status_code}",
                metadata={
                    "request_id": getattr(request.state, "request_id", "-"),
                    "duration_ms": round(getattr(request.state, "duration_ms", 0.0), 1),
                    "status": response.status_code,
                },
            )
        return response


def install(app) -> None:
    """Attach all HTTP middleware. Order matters: last added runs outermost."""
    app.add_middleware(AuditMiddleware)         # innermost (sees final status)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(RequestContextMiddleware)  # outermost (sets request id first)
