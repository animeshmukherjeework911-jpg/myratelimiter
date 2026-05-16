# Stage 5 — Sliding Window Counter

**File:** `algorithms/sliding_window_counter.py`
**Tests:** write your own in `tests/unit/test_sliding_window_counter.py`

## The algorithm

A memory-efficient approximation of the sliding window log.
Uses two fixed-window counters and a weighted estimate.

```
prev window          current window
|────────────────────|────────────────────|
                     ^
                   now - elapsed_in_current
```

Estimate of requests in the sliding window:

```
overlap = (window_seconds - elapsed_in_current) / window_seconds
estimated = prev_count * overlap + curr_count
```

On each request:
1. Identify current and previous window IDs.
2. Fetch both counters from storage.
3. Compute `elapsed_in_current = time.time() % self.window_seconds`
4. Apply the formula above.
5. If `estimated < self.limit`: increment current counter, allow.
6. Else: deny.

## Storage keys

```
curr_key = f"swc:{key}:{current_window}"
prev_key = f"swc:{key}:{prev_window}"
```

Set TTL to `2 * window_seconds` so previous window data survives long enough.

## The approximation error

The formula assumes traffic was uniformly distributed in the previous window.
Worst case error: ~0.003% of the limit (Cloudflare measured this in production).
In practice: negligible. This is what most high-scale systems use.

## Tests to write

1. Allows up to limit in a fresh window.
2. Denies once estimated count exceeds limit.
3. Partial overlap: requests from previous window partially count against current.
4. No boundary burst (compare with Stage 3's `TestFixedWindowBoundaryBurst`).

## Done when

Your own tests pass. Try to think of an input that exposes the approximation inaccuracy.
