"""
STAGE 1: Fixed Window Counter
==============================
Theory:
  - Divide time into fixed windows (e.g., every 60s).
  - Each key gets a counter per window.
  - Allow if counter < limit, else deny.

Key: f"{key}:{current_window_start}"
  e.g., "user:42:1700000060"

The fatal flaw: boundary burst.
  If limit=100/min, a user can send 100 at 00:59 and 100 at 01:00 — 200 in 1 second.
  This is what the sliding window algorithms fix.

Storage ops needed:
  - incr(window_key)
  - expire(window_key, window_seconds)  # only set on first request

Interview talking points:
  - Simplest to implement and cheapest in storage.
  - Boundary burst is a real-world concern.
  - Redis INCR is atomic, so no race conditions for the counter itself.
"""

import time
from .base import RateLimiter, RateLimitResult


class FixedWindowLimiter(RateLimiter):

    def is_allowed(self, key: str) -> RateLimitResult:
        window_id = int(time.time()) // self.window_seconds
        storage_key = f"{key}:{window_id}"
        counter = self.storage.incr(storage_key)
        is_allowed = counter <= self.limit
        if counter == 1:
            self.storage.expire(storage_key, ttl_seconds=self.window_seconds)

        return RateLimitResult(
            allowed=is_allowed,
            limit=self.limit,
            remaining=max(0, self.limit - counter),
            retry_after=self.window_seconds - (time.time() % self.window_seconds) if not is_allowed else None,
        )        

