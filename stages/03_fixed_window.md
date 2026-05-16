# Stage 3 — Fixed Window Counter

**File:** `algorithms/fixed_window.py`
**Tests:** `pytest tests/unit/test_fixed_window.py -v`

## The algorithm

Divide time into fixed-size buckets. Each bucket gets its own counter per key.

```
time →  |  window 0  |  window 1  |  window 2  |
         t=0        t=60       t=120       t=180
```

On each request:
1. Compute which window we're in: `window_id = int(time.time()) // self.window_seconds`
2. Build storage key: `f"{key}:{window_id}"`
3. Increment the counter.
4. If counter == 1 (first request in this window): set TTL so the key auto-expires.
5. If counter <= limit: allow. Else: deny.

## What to return

```python
RateLimitResult(
    allowed   = count <= self.limit,
    limit     = self.limit,
    remaining = max(0, self.limit - count),
    retry_after = seconds until next window   # only meaningful when denied
)
```

`retry_after` = `self.window_seconds - (time.time() % self.window_seconds)`

## The flaw to understand

After tests pass, look at `TestFixedWindowBoundaryBurst`.
A user can send `2 × limit` requests in a 1-second span by straddling a window boundary.
This is not a bug in your implementation — it is the inherent tradeoff of this algorithm.

## Talking points for interviews

- O(1) memory per user, single Redis key per window.
- The boundary burst problem: at window boundary, effective limit doubles.
- Why this is often acceptable: most clients are not adversarial.

## Done when

All tests in `tests/unit/test_fixed_window.py` pass, including `TestFixedWindowBoundaryBurst`.
