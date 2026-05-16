# Stage 6 — Token Bucket

**File:** `algorithms/token_bucket.py`
**Tests:** `pytest tests/unit/test_token_bucket.py -v`

## The algorithm

Imagine a bucket that holds up to `capacity` tokens.
Tokens drip in at `refill_rate` tokens/second.
Each request consumes 1 token. No tokens → deny.

```
capacity = limit
refill_rate = limit / window_seconds   # tokens per second
```

State stored per key (as JSON):
```json
{"tokens": 4.5, "last_refill": 1700000042.3}
```

On each request:
1. Load state (or initialize with `tokens=capacity, last_refill=now`).
2. Refill: `tokens = min(capacity, tokens + elapsed * refill_rate)`
3. Update `last_refill = now`.
4. If `tokens >= 1`: consume 1 token, allow.
5. Else: deny. `retry_after = (1 - tokens) / refill_rate`

## Key difference from sliding window

Sliding window: hard cap on requests in a rolling time window.
Token bucket: hard cap on burst size, but enforces average rate over time.
A user can be silent for 5 windows and then burst 5x the per-window limit.

## The race condition (important for interviews)

```
Server A reads tokens=5
Server B reads tokens=5
Server A writes tokens=4
Server B writes tokens=4
→ Two requests consumed, but tokens only went from 5 to 4
```

MemoryStore's `threading.Lock` prevents this within one process.
Across multiple server instances you need Redis atomicity — see Stage 8.

## Done when

All tests in `tests/unit/test_token_bucket.py` pass, especially `test_partial_refill`.
