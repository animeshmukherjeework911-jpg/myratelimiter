"""
STAGE 9 — RateLimitMiddleware
===============================
Wire your rate limiter into FastAPI as middleware.
Every HTTP request passes through dispatch() before hitting a route handler.

Your job: call the limiter, check the result, return 429 or pass through.

Standard rate-limit response headers (clients expect these):
  X-RateLimit-Limit     → max requests allowed in window
  X-RateLimit-Remaining → requests left before denial
  Retry-After           → seconds to wait (only on 429)

429 response body should be JSON:
  {"error": "rate_limit_exceeded", "retry_after": <float or null>}
"""

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from algorithms.base import RateLimiter


class RateLimitMiddleware(BaseHTTPMiddleware):

    def __init__(self, app, limiter: RateLimiter):
        super().__init__(app)
        self.limiter = limiter

    async def dispatch(self, request: Request, call_next) -> Response:
        key = self._extract_key(request=request)
        result = self.limiter.is_allowed(key)

        headers = {
            "X-RateLimit-Limit": str(result.limit),
            "X-RateLimit-Remaining": str(result.remaining),
        }

        if not result.allowed:
            headers["Retry-After"] = str(result.retry_after)
            return JSONResponse(
                status_code=429,
                content={"error": "rate_limit_exceeded", "retry_after": result.retry_after},
                headers=headers,
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = headers["X-RateLimit-Limit"]
        response.headers["X-RateLimit-Remaining"] = headers["X-RateLimit-Remaining"]
        return response

    def _extract_key(self, request: Request) -> str:
        # TODO:
        #   Use X-API-Key header if present → "apikey:<value>"
        #   Fall back to client IP         → "ip:<host>"
        if request.headers.get("X-API-Key") is not None:
            value = request.headers.get("X-API-Key")
            return f"apikey:{value}"
        else:
            return f"ip:{request.client.host}"
        
