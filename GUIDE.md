# How to Understand This Project

This guide explains how the project is structured, how the pieces connect, and what order to read things in. For deep algorithm explanations and code walkthroughs, see [ALGORITHMS.md](ALGORITHMS.md).

---

## What this project is

A rate limiter built in layers — each stage adds one concept on top of the last. The goal is to understand every algorithm well enough to implement and explain them in a system design interview.

---

## Folder structure

```
myratelimiter/
├── algorithms/          ← One file per algorithm. This is the core.
│   ├── base.py          ← RateLimiter base class + RateLimitResult dataclass
│   ├── fixed_window.py
│   ├── sliding_window_log.py
│   ├── sliding_window_counter.py
│   ├── token_bucket.py
│   ├── leaky_bucket.py
│   └── distributed_token_bucket.py
│
├── storage/             ← Where state is persisted between requests
│   ├── base.py          ← StorageBackend interface
│   ├── memory_store.py  ← In-process dict + lock (single server)
│   └── redis_store.py   ← Redis wrapper (distributed)
│
├── middleware/
│   └── rate_limit_middleware.py  ← Plugs any limiter into FastAPI
│
├── server/
│   └── app.py           ← FastAPI app. Swap algorithm/backend here.
│
├── tests/
│   ├── unit/            ← Per-algorithm tests, time is mocked
│   └── integration/     ← Full HTTP stack + Redis tests
│
├── locust_tests/
│   └── locustfile.py    ← Load test traffic patterns
│
├── stages/              ← Step-by-step build guides (01–10)
├── ALGORITHMS.md        ← Deep algorithm walkthrough with code
└── README.md            ← Setup + quick reference
```

---

## How the pieces connect

Every request flows through the same path:

```
HTTP request
    ↓
RateLimitMiddleware.dispatch()
    ↓ extracts key (X-API-Key header or IP)
RateLimiter.is_allowed(key)
    ↓ reads and writes state
StorageBackend (MemoryStore or RedisStore)
    ↓
RateLimitResult(allowed, remaining, retry_after)
    ↓
200 with X-RateLimit-* headers   or   429 with Retry-After
```

The limiter and storage are injected into the middleware — swapping algorithms or backends is just changing two lines in `server/app.py`.

---

## How to read the code

**Start with `algorithms/base.py`.** It defines `RateLimitResult` and `RateLimiter`. Every algorithm is just a class that implements `is_allowed(key) → RateLimitResult`. Once you understand the contract, each algorithm is self-contained.

**Then read `storage/memory_store.py`.** All the unit tests use this. It's an in-memory dict with a threading lock. Understanding how `incr`, `get/set`, and `expire` work tells you what operations the algorithms can rely on.

**Then read the algorithms in order** (fixed_window → sliding_window_log → sliding_window_counter → token_bucket → leaky_bucket). Each one is ~30 lines. `ALGORITHMS.md` has annotated walkthroughs of every one.

**Then read `middleware/rate_limit_middleware.py`** to see how `is_allowed` hooks into HTTP.

**Then read `distributed_token_bucket.py` last** — it's a variant of token_bucket that replaces the Python read-modify-write with an atomic Redis Lua script.

---

## Key design decisions worth understanding

**Why `incr` instead of `get` + `set` in fixed window?**
Redis `INCR` is atomic. Two servers calling `INCR` simultaneously both get correct, distinct values. `GET` then `SET` is a race condition.

**Why does token bucket have a race condition but fixed window doesn't?**
Fixed window only increments a counter — `INCR` handles that atomically. Token bucket reads a float (current tokens), does math, then writes back — that's three operations, not one. Two servers can both read the same value and both decrement it.

**Why does the Lua script fix the race condition?**
Redis runs the entire Lua script before processing any other command. The read-compute-write is one indivisible operation from Redis's perspective.

**Why does `MemoryStore` use a threading lock but still have a race under multiple processes?**
The lock protects threads within one Python process. A second process has its own lock and its own memory — they don't share state. Redis is the shared state across processes.

**Why is `distributed_token_bucket` wired directly to `_client` instead of going through `StorageBackend`?**
`StorageBackend` has no `evalsha` method — that's Redis-specific. The distributed implementation intentionally requires `RedisStore` and calls `_client` directly for the script execution.

---

## Running things

```bash
# All unit tests (no Redis needed)
pytest tests/unit/ -v

# Integration tests (needs Redis)
pytest tests/integration/ -v

# Server
cd server && uvicorn app:app --reload --port 8000

# Load tests (server must be running)
locust -f locust_tests/locustfile.py --host=http://localhost:8000
# Then open http://localhost:8089
```

To switch algorithms, edit `server/app.py` — change the import and the `limiter =` line.

To use Redis as the backend: `USE_REDIS=true uvicorn app:app --port 8000`

---

## What each test file covers

| File | Tests |
|---|---|
| `test_fixed_window.py` | Counter increment, window reset, boundary burst |
| `test_sliding_window_log.py` | Eviction, count accuracy, no boundary burst |
| `test_sliding_window_counter.py` | Weighted estimate, partial overlap, no boundary burst |
| `test_token_bucket.py` | Burst, refill (partial + full), cap at capacity, retry_after |
| `test_leaky_bucket.py` | Drain, overflow, floor at zero, retry_after |
| `test_middleware.py` | HTTP headers, 429 body, key isolation, IP fallback |
| `test_distributed_token_bucket.py` | Same as token bucket + concurrency correctness |

---

## Interview cheat sheet

| Algorithm | Key state | Burst? | Memory | Main weakness |
|---|---|---|---|---|
| Fixed Window | counter per window | Yes (at boundary) | O(1) | 2x burst at window edge |
| Sliding Window Log | sorted set of timestamps | No | O(requests) | Memory at scale |
| Sliding Window Counter | two counters + weighted estimate | No | O(1) | Estimate assumes uniform traffic |
| Token Bucket | tokens + last_refill | Yes (up to capacity) | O(1) | Race condition in distributed setting |
| Leaky Bucket | level + last_leak | Absorbed | O(1) | Doesn't smooth bursty output |
| Distributed Token Bucket | same as token bucket, in Redis | Yes | O(1) | Requires Redis |
