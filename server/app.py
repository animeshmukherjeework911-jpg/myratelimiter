"""
FastAPI application wired up with a rate limiter.
Switch the algorithm and storage backend by changing the imports/config below.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from algorithms import FixedWindowLimiter
from storage import MemoryStore, RedisStore
from middleware.rate_limit_middleware import RateLimitMiddleware

# --- Configuration (swap these to test different algorithms/backends) ---
USE_REDIS = os.getenv("USE_REDIS", "false").lower() == "true"
RATE_LIMIT = int(os.getenv("RATE_LIMIT", "10"))
WINDOW_SECONDS = int(os.getenv("WINDOW_SECONDS", "60"))

storage = RedisStore() if USE_REDIS else MemoryStore()
limiter = FixedWindowLimiter(storage=storage, limit=RATE_LIMIT, window_seconds=WINDOW_SECONDS)
# -------------------------------------------------------------------------

app = FastAPI(title="myratelimiter")
app.add_middleware(RateLimitMiddleware, limiter=limiter)


@app.get("/")
def root():
    return {"message": "ok"}


@app.get("/fast")
def fast_endpoint():
    """Cheap endpoint — useful for testing high-throughput limits."""
    return {"message": "fast response"}


@app.get("/slow")
def slow_endpoint():
    """Simulate a slower endpoint (e.g., DB query)."""
    import time
    time.sleep(0.1)
    return {"message": "slow response"}


@app.get("/health")
def health():
    """Not rate-limited — useful for load balancer checks."""
    return {"status": "healthy"}


@app.get("/whoami")
def whoami(request: Request):
    """Returns the key the rate limiter uses to identify you."""
    api_key = request.headers.get("X-API-Key")
    client_ip = request.client.host if request.client else "unknown"
    key = f"apikey:{api_key}" if api_key else f"ip:{client_ip}"
    return {"key": key}
