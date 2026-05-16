# myratelimiter

Rate limiter implementations for system design interview prep.
Implement each algorithm yourself — stubs + tests are provided.

## Setup

```bash
cd myratelimiter
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Redis (needed for Stage 6 and RedisStore backend)
docker compose up -d
```

## Run the server

```bash
cd server
uvicorn app:app --reload --port 8000

# Switch algorithm in app.py (change the import + limiter line)
# Switch to Redis backend:
USE_REDIS=true uvicorn app:app --reload
```

## Stages

Work through these in order. Each builds on the last.

### Stage 1 — Fixed Window Counter
File: `algorithms/fixed_window.py`

Simplest algorithm. Divide time into fixed buckets, count requests per bucket.
After implementing, run:
```bash
pytest tests/unit/test_fixed_window.py -v
```
Key thing to observe: the `TestFixedWindowBoundaryBurst` test shows the inherent flaw.

### Stage 2 — Sliding Window Log
File: `algorithms/sliding_window_log.py`

Stores timestamp of every request. Perfectly accurate, memory-heavy.
```bash
pytest tests/unit/test_sliding_window_log.py -v
```
After this passes, compare the `test_no_boundary_burst` result with fixed window's version.

### Stage 3 — Sliding Window Counter
File: `algorithms/sliding_window_counter.py`

Hybrid: uses two fixed-window counters + weighted estimate. O(1) memory.
No dedicated test file yet — write your own in `tests/unit/test_sliding_window_counter.py`.
Think about: what inputs would expose the inaccuracy of the estimate?

### Stage 4 — Token Bucket
File: `algorithms/token_bucket.py`

Allows bursts, enforces average rate. State: (tokens, last_refill).
```bash
pytest tests/unit/test_token_bucket.py -v
```

### Stage 5 — Leaky Bucket
File: `algorithms/leaky_bucket.py`

Smooth output rate. State: (level, last_leak). Very similar to token bucket to implement.
Write your own tests in `tests/unit/test_leaky_bucket.py`.

### Stage 6 — Distributed Token Bucket (Lua)
File: `algorithms/distributed_token_bucket.py`

Atomic Redis Lua script. Fixes the race condition in Stage 4 when running multi-process.
Requires Redis running.

## Run all tests

```bash
pytest tests/ -v
```

## Load testing with Locust

```bash
# Terminal 1: server
cd server && uvicorn app:app --port 8000

# Terminal 2: locust
locust -f locust_tests/locustfile.py --host=http://localhost:8000
```

Open http://localhost:8089.

**What to test:**
- Start with 10 `NormalUser`s — should see 0% failures
- Add `AggressiveUser`s — watch 429 rate climb
- Use `SharedKeyUser`s — exposes race conditions (fix with Stage 6)
- Use `BurstUser`s — compare behavior between FixedWindow vs TokenBucket

**What to measure:**
- Failures tab: should spike exactly when you exceed the limit
- Response time: rate limiters should add < 5ms overhead
- Requests/sec: your limiter should handle 1000+ req/s on MemoryStore

## Integration tests

```bash
pytest tests/integration/ -v
```
Tests the full HTTP stack: headers, 429 responses, Retry-After, key isolation.

## Algorithm comparison (interview cheat sheet)

| Algorithm            | Memory       | Accuracy  | Burst allowed | Use when                          |
|----------------------|--------------|-----------|---------------|-----------------------------------|
| Fixed Window         | O(1)         | ±2x limit | Yes (boundary)| Simple counting, loose guarantees |
| Sliding Window Log   | O(requests)  | Perfect   | No            | Strict per-user limits, low volume|
| Sliding Window Ctr   | O(1)         | ~99%      | No            | High volume, Cloudflare-style     |
| Token Bucket         | O(1)         | Perfect   | Yes (capacity)| Bursty API clients                |
| Leaky Bucket         | O(1)         | Perfect   | Absorbed      | Smooth downstream traffic         |
