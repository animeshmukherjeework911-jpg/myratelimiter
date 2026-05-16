"""
STAGE 2: Sliding Window Log
============================
Theory:
  - Store the timestamp of every request in a sorted set.
  - On each request:
      1. Remove all timestamps older than `now - window_seconds`.
      2. Count remaining timestamps.
      3. If count < limit: add current timestamp, allow.
      4. Else: deny.

Key: f"swlog:{key}"
Score in sorted set: timestamp (float)
Member in sorted set: unique request ID (e.g., str(uuid4()) or str(timestamp))

Why "log"? Because you're logging every individual request timestamp.

The problem: memory usage is O(requests_per_window) per user.
  At 1000 req/min with 10k users = 10M entries in Redis.
  Sliding Window Counter (Stage 3) fixes this.

Interview talking points:
  - Perfectly accurate — no boundary burst possible.
  - Memory-intensive for high-traffic keys.
  - The sorted set operations (ZADD, ZREMRANGEBYSCORE, ZCARD) are O(log N).
"""

import time
import uuid
from .base import RateLimiter, RateLimitResult


class SlidingWindowLogLimiter(RateLimiter):

    def is_allowed(self, key: str) -> RateLimitResult:
        now = time.time()
        window_start = now - self.window_seconds
        storage_key = f"swlog:{key}"
        self.storage.zremrangebyscore(storage_key, 0, window_start)
        count = self.storage.zcard(storage_key)
        if count < self.limit:
            self.storage.zadd(storage_key, now, str(uuid.uuid4()))
            self.storage.expire(storage_key, self.window_seconds)
            return RateLimitResult(
                allowed=True,
                limit=self.limit,
                remaining=self.limit-count-1,
                retry_after=None
            )
        else:
            return RateLimitResult(
                allowed=False,
                retry_after=self.window_seconds,
                limit=self.limit,
                remaining=0
            )