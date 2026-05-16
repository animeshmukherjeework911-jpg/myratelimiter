"""
STAGE 4: Token Bucket
======================
Theory:
  - A bucket holds up to `capacity` tokens.
  - Tokens refill at rate `refill_rate` tokens/second.
  - Each request consumes 1 token.
  - If bucket is empty: deny. Else: consume token, allow.

  This naturally allows bursts (up to capacity) while enforcing a long-term average rate.
  Used by AWS, Stripe, etc.

State per key (store as two values, or a single JSON):
  - tokens:       current number of tokens (float)
  - last_refill:  timestamp of last refill calculation

Refill logic on each request:
  elapsed = now - last_refill
  tokens = min(capacity, tokens + elapsed * refill_rate)
  last_refill = now

Parameters:
  - capacity (burst size): max tokens the bucket can hold
  - refill_rate: tokens added per second (= steady-state req/s)

  In this class: limit = capacity, window_seconds used to derive refill_rate:
    refill_rate = limit / window_seconds

Interview talking points:
  - Allows bursty traffic naturally — good for APIs that are bursty by design.
  - Smooth from the server's perspective: short-term burst is fine, long-term rate is enforced.
  - Race condition risk in distributed setting — use Redis Lua script to make read-modify-write atomic.
  - Compare to leaky bucket: token bucket allows bursts OUT, leaky bucket forces constant rate OUT.
"""

import time
import json
from .base import RateLimiter, RateLimitResult


class TokenBucketLimiter(RateLimiter):

    @property
    def refill_rate(self) -> float:
        """Tokens added per second."""
        return self.limit / self.window_seconds

    def is_allowed(self, key: str) -> RateLimitResult:
        now = time.time()
        store_key = f"tb:{key}"
        raw = self.storage.get(store_key)

        try:
            state = json.loads(raw) if raw else None
        except (json.JSONDecodeError, TypeError):
            state = None

        if state is None:
            state = {"tokens": self.limit, "last_refill": now}

        elapsed = now - state["last_refill"]
        state["tokens"] = min(self.limit, state["tokens"] + elapsed * self.refill_rate)
        state["last_refill"] = now

        if state["tokens"] >= 1:
            state["tokens"] -= 1
            self.storage.set(key=store_key, value=json.dumps(state), ttl_seconds=2 * self.window_seconds)
            return RateLimitResult(
                allowed=True,
                remaining=int(state["tokens"]),
                limit=self.limit,
                retry_after=None,
            )
        else:
            self.storage.set(key=store_key, value=json.dumps(state), ttl_seconds=2 * self.window_seconds)
            retry_after = (1 - state["tokens"]) / self.refill_rate
            return RateLimitResult(
                allowed=False,
                limit=self.limit,
                retry_after=retry_after,
                remaining=0,
            )
          
