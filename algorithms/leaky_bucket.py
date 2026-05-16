"""
STAGE 5: Leaky Bucket
======================
Theory:
  - Imagine a bucket with a hole at the bottom.
  - Requests pour in from the top (any rate).
  - They leak out at a fixed rate.
  - If the bucket overflows: deny.

  Unlike token bucket, this enforces a CONSTANT OUTPUT RATE.
  Useful for smoothing traffic sent to a downstream service.

Simulation approach (no actual queue needed):
  Track the "water level" — how many request slots are occupied.
  On each request:
    1. Drain: level = max(0, level - elapsed * leak_rate)
    2. If level + 1 <= capacity: add request (level += 1), allow.
    3. Else: deny (bucket overflowed).

State per key:
  - level:       current water level (float, 0..capacity)
  - last_leak:   timestamp of last drain calculation

Parameters:
  - capacity: bucket size (burst tolerance)
  - leak_rate: requests drained per second = limit / window_seconds

Interview talking points:
  - Guarantees a smooth, constant output rate — great for protecting downstream services.
  - Compared to token bucket:
      Token bucket: smooth INPUT average, allows burst OUTPUT.
      Leaky bucket: smooth OUTPUT, burst INPUT just fills the bucket.
  - Memory efficient: O(1) state per user, just like token bucket.
"""

import time
import json
from .base import RateLimiter, RateLimitResult


class LeakyBucketLimiter(RateLimiter):

    @property
    def leak_rate(self) -> float:
        """Requests drained per second."""
        return self.limit / self.window_seconds

    def is_allowed(self, key: str) -> RateLimitResult:
        now = time.time()
        store_key = f"lb:{key}"

        raw = self.storage.get(store_key)
        
        try:
            state = json.loads(raw) if raw else None
        except (json.JSONDecodeError, TypeError):
            state = None 

        if state is None:
            state = {"level": 0.0, "last_leak": now}

        elapsed = now - state["last_leak"]
        state["level"] = max(0, state["level"] - elapsed * self.leak_rate)
        state["last_leak"] = now 
        
        if state["level"] + 1 <= self.limit:
            state["level"] += 1
            self.storage.set(key=store_key, 
                             value=json.dumps(state),
                             ttl_seconds=self.window_seconds * 2)
            remaining = int(self.limit  - state["level"])
            return RateLimitResult(
                allowed=True,
                remaining=remaining,
                limit=self.limit,
                retry_after=None
            )
        
        else:
            self.storage.set(key=store_key, 
                             value=json.dumps(state),
                             ttl_seconds=self.window_seconds * 2)
            retry_after = (state["level"] + 1 - self.limit) / self.leak_rate
            return RateLimitResult(
                allowed=False,
                remaining=0,
                limit=self.limit,
                retry_after=retry_after
            )
            