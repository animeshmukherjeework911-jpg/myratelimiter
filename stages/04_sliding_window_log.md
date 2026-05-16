# Stage 4 — Sliding Window Log

**File:** `algorithms/sliding_window_log.py`
**Tests:** `pytest tests/unit/test_sliding_window_log.py -v`

## The algorithm

Instead of a fixed bucket, keep a log of every request's timestamp in a sorted set.
On each request:

1. `now = time.time()`
2. Remove timestamps older than `now - window_seconds` from the sorted set.
3. Count what's left.
4. If count < limit: add `now` as a new entry, allow.
5. Else: deny.

## Storage operations used

```
zadd(key, score=now, member=unique_id)          # log this request
zremrangebyscore(key, 0, now - window_seconds)  # evict old entries
zcard(key)                                       # count active requests
expire(key, window_seconds)                      # auto-cleanup if idle
```

`member` needs to be unique per request — use `str(uuid.uuid4())` or `str(now)`.
Using `now` as member risks collisions under high concurrency; uuid4 is safer.

## Why this fixes the boundary burst

At t=60 (start of a new "minute"), requests from t=0 to t=59 are still inside the
60-second sliding window. They don't vanish until t=120.
There is no sudden reset — the window truly slides.

## The tradeoff

Memory: O(N) per user where N = requests per window.
At limit=1000/min with 10k users → 10M sorted set entries in Redis.
Stage 5 fixes this.

## Done when

All tests in `tests/unit/test_sliding_window_log.py` pass, especially `test_no_boundary_burst`.
