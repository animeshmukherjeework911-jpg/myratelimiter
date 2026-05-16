"""
STAGE 3: Sliding Window Counter
=================================
Theory:
  - A memory-efficient approximation of the sliding window log.
  - Keep two fixed window counters: current window and previous window.
  - Estimate the request count in the sliding window as:

      count = prev_count * overlap_fraction + curr_count

    where overlap_fraction = how much of the previous window overlaps with [now - window, now].

  Example (window=60s, limit=100):
    prev window: 40 requests
    curr window started 15s ago, so it's 15/60 = 25% through
    overlap = previous window overlaps by (60 - 15) / 60 = 75%
    estimated count = 40 * 0.75 + curr_requests

  Storage: only 2 integers per user, regardless of traffic volume.

Interview talking points:
  - Not 100% accurate — it's an estimate — but works well in practice (Cloudflare uses this).
  - Memory usage: O(1) per user vs O(requests) for log approach.
  - The formula assumes traffic is uniformly distributed in the previous window (often true at scale).
"""

import time
from .base import RateLimiter, RateLimitResult


class SlidingWindowCounterLimiter(RateLimiter):

    def is_allowed(self, key: str) -> RateLimitResult:
        now = time.time()
        current_window = int(now) // self.window_seconds
        prev_window = current_window - 1
        
        curr_key = f"swc:{key}:{current_window}"
        prev_key = f"swc:{key}:{prev_window}"

        curr_count = int(self.storage.get(curr_key) or 0)
        prev_count = int(self.storage.get(prev_key) or 0)

        elapsed_in_current = now % self.window_seconds
        prev_weight = (self.window_seconds - elapsed_in_current) / self.window_seconds

        estimated = prev_count * prev_weight + curr_count
        
        if estimated + 1 <= self.limit:
            self.storage.incr(key=curr_key)
            self.storage.expire(key=curr_key, ttl_seconds=2 * self.window_seconds)
            return RateLimitResult(
                allowed=True,
                limit=self.limit,
                remaining=max(int(self.limit-estimated), 0),
                retry_after=None
            )
        else:
            return RateLimitResult(
                allowed=False,
                limit=self.limit,
                remaining=0,
                retry_after=self.window_seconds
            )