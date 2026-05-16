# Stage 7 — Leaky Bucket

**File:** `algorithms/leaky_bucket.py`
**Tests:** write your own in `tests/unit/test_leaky_bucket.py`

## The algorithm

A bucket with a hole at the bottom. Requests fill it from the top.
The bucket drains at a constant `leak_rate` regardless of input rate.
If the bucket overflows (level > capacity): deny.

```
leak_rate = limit / window_seconds   # requests drained per second
capacity  = limit
```

State per key (JSON):
```json
{"level": 3.2, "last_leak": 1700000042.3}
```

On each request:
1. Load state (or initialize with `level=0, last_leak=now`).
2. Drain: `level = max(0.0, level - elapsed * leak_rate)`
3. Update `last_leak = now`.
4. If `level + 1 <= capacity`: add 1 to level, allow.
5. Else: deny. `retry_after = (level + 1 - capacity) / leak_rate`

## Token bucket vs leaky bucket

| | Token Bucket | Leaky Bucket |
|---|---|---|
| Burst input | Absorbed up to capacity, then burst output | Absorbed up to capacity |
| Output rate | Variable (bursty) | Constant |
| Use case | Bursty API clients | Protecting downstream services |

A token bucket lets bursts through to the server immediately.
A leaky bucket queues/drops the burst and forwards at a steady rate.

## Tests to write

1. Fresh bucket: first `limit` requests all allowed.
2. Full bucket: request denied when level would exceed capacity.
3. Draining: after waiting, level drops and new requests are allowed.
4. `retry_after`: verify the formula is correct.
5. Compare burst behavior against `TokenBucketLimiter` with same params.

## Done when

Your own tests pass. Pay attention to floating point: use `pytest.approx` for float comparisons.
