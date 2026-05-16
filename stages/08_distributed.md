# Stage 8 — Distributed Token Bucket (Redis Lua)

**File:** `algorithms/distributed_token_bucket.py`
**Requires:** Redis running (`docker compose up -d`)

## Why this stage exists

In Stage 6, the token bucket does a read-modify-write sequence:
  1. GET tokens
  2. compute new value
  3. SET tokens

With multiple server instances, two servers can read simultaneously and both write back,
causing a race where two requests consume only one token slot.

MemoryStore's lock prevents this within one process.
Across processes/machines, you need an atomic operation at the Redis level.

## Solution: Redis Lua scripts

Lua scripts sent to Redis execute atomically — no other command can interleave.
The entire read-compute-write happens as a single indivisible operation.

## The script (already in the file)

`LUA_SCRIPT` in the file is pre-written. Read and understand it before implementing `is_allowed`.

Key Lua→Python mapping:
- `KEYS[1]`  → the rate limit key
- `ARGV[1]`  → current timestamp (float)
- `ARGV[2]`  → capacity (int)
- `ARGV[3]`  → refill_rate (float)
- `ARGV[4]`  → TTL (int)
- Returns `[1, remaining]` if allowed, `[0, 0]` if denied.

## What to implement

`is_allowed` calls `evalsha` with the right arguments and maps the result to `RateLimitResult`.
The implementation is ~8 lines. The hard part is understanding *why* it's correct.

## First: implement RedisStore (Stage 3 optional)

`RedisStore` must be implemented before this stage works.
Each method is a one-liner wrapping a Redis command.

## Verify correctness under concurrency

```bash
# Run server with Redis backend
USE_REDIS=true uvicorn server.app:app --workers 4 --port 8000

# Then run SharedKeyUser locust class
locust -f locust_tests/locustfile.py --host=http://localhost:8000 -u 50 --headless -t 30s
```

Compare total allowed requests vs expected (limit × elapsed_seconds / window_seconds).
With MemoryStore: you'll see over-admission under high concurrency.
With this Lua script: it should be exact.

## Done when

The script runs without error and the allowed count is accurate under concurrent load.
