# Rate Limiting Algorithms — Reference Guide

A plain-English walkthrough of every algorithm in this project, with concrete examples and the actual code that implements each one.

---

## Quick Comparison

| Algorithm | Memory | Burst allowed | Accuracy | Best for |
|---|---|---|---|---|
| Fixed Window | O(1) | Yes (at boundary) | Loose | Simple counting |
| Sliding Window Log | O(requests) | No | Perfect | Strict low-volume limits |
| Sliding Window Counter | O(1) | No | ~99% | High-volume, Cloudflare-style |
| Token Bucket | O(1) | Yes (up to capacity) | Perfect | Bursty API clients |
| Leaky Bucket | O(1) | Absorbed, not forwarded | Perfect | Smooth downstream traffic |

---

## The Shared Interface

Every algorithm inherits from `RateLimiter` and returns a `RateLimitResult`. This is the contract:

```python
# algorithms/base.py

@dataclass
class RateLimitResult:
    allowed: bool
    limit: int            # max requests in the window
    remaining: int        # slots left right now
    retry_after: Optional[float] = None  # seconds to wait if denied

class RateLimiter(ABC):
    def __init__(self, storage: StorageBackend, limit: int, window_seconds: int):
        self.storage = storage
        self.limit = limit
        self.window_seconds = window_seconds

    @abstractmethod
    def is_allowed(self, key: str) -> RateLimitResult:
        ...
```

`key` is whatever identifies the caller — a user ID, an API key, or an IP address.

---

## Stage 1 — Fixed Window Counter

### The idea

Split time into fixed buckets (e.g., every 60 seconds). Count requests per bucket. If the count exceeds the limit, deny.

```
Timeline: limit = 3 per minute

Minute 0:00–1:00  │ req req req │ ← 3 allowed, 4th denied
Minute 1:00–2:00  │ req         │ ← counter resets, allowed again
```

### The fatal flaw — boundary burst

```
Minute 0:59  →  3 requests  (allowed, window 1)
Minute 1:00  →  3 requests  (allowed, window 2)
```

That's 6 requests in ~1 second, even though the limit is 3/min. The counter reset opened the door.

### The code

```python
# algorithms/fixed_window.py

def is_allowed(self, key: str) -> RateLimitResult:
    window_id = int(time.time()) // self.window_seconds
    store_key = f"{key}:{window_id}"
    counter = self.storage.incr(store_key)       # atomic increment
    is_allowed = counter <= self.limit

    if counter == 1:                              # first hit in this window
        self.storage.expire(store_key, ttl_seconds=self.window_seconds)

    return RateLimitResult(
        allowed=is_allowed,
        limit=self.limit,
        remaining=max(0, self.limit - counter),
        retry_after=self.window_seconds - (time.time() % self.window_seconds)
                    if not is_allowed else None,
    )
```

**Storage key:** `"user:42:16667"` — the window ID is baked into the key, so old windows expire automatically.

**Why `incr` instead of get+set?** Redis `INCR` is atomic. Two servers incrementing simultaneously both get correct values. Get+set is a race condition.

---

## Stage 2 — Sliding Window Log

### The idea

Instead of bucketing time, log the exact timestamp of every request. On each new request, throw out anything older than the window, count what's left, and decide.

```
limit = 3, window = 60s, now = 1000

Log: [940, 960, 980]   ← all within last 60s
Count = 3 → DENY (limit reached)

At now = 1001:
  940 is now 61s old → evict
Log: [960, 980]
Count = 2 → ALLOW (add 1001 to log)
Log: [960, 980, 1001]
```

No boundary burst is possible because the window slides with every single request.

### The code

```python
# algorithms/sliding_window_log.py

def is_allowed(self, key: str) -> RateLimitResult:
    now = time.time()
    window_start = now - self.window_seconds
    store_key = f"swlog:{key}"

    # Step 1: evict timestamps outside the window
    self.storage.zremrangebyscore(store_key, 0, window_start)

    # Step 2: count what remains
    count = self.storage.zcard(store_key)

    if count < self.limit:
        # Step 3: log this request and allow
        self.storage.zadd(store_key, now, str(uuid.uuid4()))
        self.storage.expire(store_key, self.window_seconds)
        return RateLimitResult(
            allowed=True, limit=self.limit,
            remaining=self.limit - count - 1, retry_after=None,
        )
    else:
        return RateLimitResult(
            allowed=False, limit=self.limit,
            remaining=0, retry_after=self.window_seconds,
        )
```

**Storage:** a sorted set where the score is the timestamp. `zremrangebyscore` efficiently evicts old entries in O(log N).

**The problem:** at 1000 req/min with 10k users, you're storing 10 million entries in Redis. Memory explodes. Stage 3 fixes this.

---

## Stage 3 — Sliding Window Counter

### The idea

Use only two counters (current window + previous window) and estimate what the sliding window count would be.

```
window = 60s, limit = 100
now = 1045  →  we're 45s into the current window

prev window (0–60s):   70 requests
curr window (60–120s): 20 requests

How much of the previous window overlaps the last 60s?
  We're 45s into the current window, so:
  overlap = (60 - 45) / 60 = 25% of the previous window

Estimated count = 70 * 0.25 + 20 = 37.5 → ALLOW
```

### The code

```python
# algorithms/sliding_window_counter.py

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

    if estimated < self.limit:
        self.storage.incr(curr_key)
        self.storage.expire(curr_key, ttl_seconds=2 * self.window_seconds)
        return RateLimitResult(
            allowed=True, limit=self.limit,
            remaining=max(int(self.limit - estimated), 0), retry_after=None,
        )
    else:
        return RateLimitResult(
            allowed=False, limit=self.limit,
            remaining=0, retry_after=self.window_seconds,
        )
```

**The tradeoff:** assumes traffic was uniformly distributed in the previous window. At scale this holds well (Cloudflare uses this exact approach). For a user who sent all 100 requests in the last second of the previous window, your estimate will be too optimistic.

---

## Stage 4 — Token Bucket

### The idea

Picture a bucket that holds tokens. Tokens drip in at a fixed rate. Each request costs one token. If the bucket is empty, deny. If not, take a token and allow.

```
capacity = 5, refill_rate = 0.5 tokens/sec (= 5 tokens / 10 seconds)

t=0:    bucket = [■■■■■]  5 tokens
t=0:    5 requests fire   bucket = [     ]  0 tokens (allowed: 5)
t=0:    6th request       DENIED — bucket empty
t=4:    +2 tokens refill  bucket = [■■   ]  2 tokens
t=4:    2 requests fire   bucket = [     ]  0 tokens (allowed: 2)
t=20:   +10 tokens would refill, capped at 5
        bucket = [■■■■■]  5 tokens
```

Burst is explicitly allowed — that's the design. The long-term average is still enforced by the refill rate.

### The code

```python
# algorithms/token_bucket.py

@property
def refill_rate(self) -> float:
    return self.limit / self.window_seconds   # tokens per second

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

    # Refill based on how much time has passed
    elapsed = now - state["last_refill"]
    state["tokens"] = min(self.limit, state["tokens"] + elapsed * self.refill_rate)
    state["last_refill"] = now

    if state["tokens"] >= 1:
        state["tokens"] -= 1
        self.storage.set(store_key, json.dumps(state), ttl_seconds=2 * self.window_seconds)
        return RateLimitResult(
            allowed=True, remaining=int(state["tokens"]),
            limit=self.limit, retry_after=None,
        )
    else:
        self.storage.set(store_key, json.dumps(state), ttl_seconds=2 * self.window_seconds)
        retry_after = (1 - state["tokens"]) / self.refill_rate
        return RateLimitResult(
            allowed=False, limit=self.limit,
            retry_after=retry_after, remaining=0,
        )
```

**State stored as JSON:** `{"tokens": 3.5, "last_refill": 1700000042.3}`

**`retry_after` formula:** `(1 - tokens) / refill_rate` — how long until enough tokens accumulate for one more request. If `tokens=0.7`, you need `0.3` more, at `0.5/s` that's `0.6s`.

**Race condition warning:** read-modify-write on two servers simultaneously can double-allow a request. Stage 6 fixes this with an atomic Lua script.

---

## Stage 5 — Leaky Bucket

### The idea

Imagine water pouring into a bucket with a hole. Requests are water. The hole drains at a fixed rate. If the bucket overflows, deny.

This is the inverse of token bucket: instead of tracking tokens available, you track how full the bucket is.

```
capacity = 5, leak_rate = 0.5 req/sec

t=0:  level=0  →  5 requests  →  level=5  (all allowed)
t=0:  6th request  →  level+1 = 6 > 5  →  DENIED
t=4:  drain: 4s * 0.5 = 2 drained  →  level=3
t=4:  2 more requests  →  level=5  (allowed)
t=4:  1 more  →  DENIED
```

Unlike token bucket, burst requests don't shoot out immediately — they sit in the bucket and drain at a fixed rate. The output rate is always constant.

### Token bucket vs leaky bucket

```
Scenario: 10 requests arrive at once. limit=5, rate=1/sec.

Token bucket:  5 allowed immediately (burst out), 5 denied.
Leaky bucket:  5 allowed (fill bucket), 5 denied (overflow).
               The 5 that were "allowed" drain out at 1/sec.
```

The difference is how they handle the _output_. Token bucket is bursty out. Leaky bucket is always smooth out.

### The code

```python
# algorithms/leaky_bucket.py

@property
def leak_rate(self) -> float:
    return self.limit / self.window_seconds   # requests drained per second

def is_allowed(self, key: str) -> RateLimitResult:
    now = time.time()
    store_key = f"lb:{key}"
    raw = self.storage.get(store_key)

    try:
        state = json.loads(raw) if raw else None
    except (json.JSONDecodeError, TypeError):
        state = None

    if state is None:
        state = {"level": 0.0, "last_leak": now}

    # Drain based on elapsed time
    elapsed = now - state["last_leak"]
    state["level"] = max(0.0, state["level"] - elapsed * self.leak_rate)
    state["last_leak"] = now

    if state["level"] + 1 <= self.limit:
        state["level"] += 1
        self.storage.set(store_key, json.dumps(state), ttl_seconds=2 * self.window_seconds)
        remaining = int(self.limit - state["level"])
        return RateLimitResult(
            allowed=True, remaining=remaining,
            limit=self.limit, retry_after=None,
        )
    else:
        self.storage.set(store_key, json.dumps(state), ttl_seconds=2 * self.window_seconds)
        retry_after = (state["level"] + 1 - self.limit) / self.leak_rate
        return RateLimitResult(
            allowed=False, remaining=0,
            limit=self.limit, retry_after=retry_after,
        )
```

**`retry_after` formula:** `(level + 1 - capacity) / leak_rate` — how much needs to drain before this request fits. If `level=5.0`, `capacity=5`, you need `1` slot to drain, at `0.5/s` that's `2s`.

---

## Stage 6 — Distributed Token Bucket (Redis Lua)

### The problem with Stage 4 in production

```
Server A: reads tokens=1
Server B: reads tokens=1
Server A: writes tokens=0, allows request
Server B: writes tokens=0, allows request   ← same token consumed twice!
```

This is a classic read-modify-write race. Two processes read the same value and both think they're the only one decrementing.

### The fix: Redis Lua scripts

Lua scripts run atomically inside Redis. No other command can interleave while a script executes. This gives you distributed atomicity without distributed locks.

```lua
-- The entire read-modify-write in one atomic script
local data = redis.call('HMGET', KEYS[1], 'tokens', 'last_refill')
local tokens = tonumber(data[1])
local last_refill = tonumber(data[2])
local now = tonumber(ARGV[1])
local capacity = tonumber(ARGV[2])
local refill_rate = tonumber(ARGV[3])

if tokens == nil or last_refill == nil then
    tokens = capacity
    last_refill = now
else
    local elapsed = now - last_refill
    tokens = math.min(capacity, tokens + elapsed * refill_rate)
end

if tokens >= 1 then
    tokens = tokens - 1
    redis.call('HSET', KEYS[1], 'tokens', tokens, 'last_refill', now)
    redis.call('EXPIRE', KEYS[1], ARGV[4])
    return {1, math.floor(tokens)}
else
    redis.call('HSET', KEYS[1], 'tokens', tokens, 'last_refill', now)
    redis.call('EXPIRE', KEYS[1], ARGV[4])
    return {0, 0}
end
```

```python
# algorithms/distributed_token_bucket.py

class DistributedTokenBucketLimiter(RateLimiter):
    def __init__(self, storage: RedisStore, limit: int, window_seconds: int):
        super().__init__(storage, limit, window_seconds)
        # Register script once, call by SHA for performance
        self._script_sha = storage._client.script_load(LUA_SCRIPT)

    def is_allowed(self, key: str) -> RateLimitResult:
        result = self.storage._client.evalsha(
            self._script_sha,
            1,                          # number of KEYS
            f"dtb:{key}",              # KEYS[1]
            time.time(),               # ARGV[1]: now
            self.limit,                # ARGV[2]: capacity
            self.refill_rate,          # ARGV[3]: tokens/sec
            self.window_seconds * 2,   # ARGV[4]: TTL
        )
        allowed, remaining = int(result[0]), int(result[1])
        retry_after = None if allowed else (1 / self.refill_rate)
        return RateLimitResult(
            allowed=bool(allowed), limit=self.limit,
            remaining=remaining, retry_after=retry_after,
        )
```

**`EVALSHA` vs `EVAL`:** `script_load` registers the script and returns a SHA hash. `EVALSHA` calls it by hash — faster because Redis doesn't have to re-parse the Lua on every call.

**Why not Redis transactions (MULTI/EXEC)?** They use optimistic locking with `WATCH` — if another client modifies the key between WATCH and EXEC, the transaction aborts and you have to retry. Retry loops add latency under contention. Lua avoids retries entirely.

---

## Storage Backends

### MemoryStore — single process, thread-safe

```python
# storage/memory_store.py

class MemoryStore(StorageBackend):
    def __init__(self):
        self._lock = threading.Lock()
        self._store: dict = {}   # key → (value: str, expires_at: float | None)
        self._zsets: dict = {}   # key → {member: score}
```

Every method acquires `self._lock` before touching `_store` or `_zsets`. This prevents race conditions between threads in a single process.

```python
    def incr(self, key: str) -> int:
        with self._lock:
            if key not in self._store:
                self._store[key] = ("1", None)
                return 1
            value, expires_at = self._store[key]
            # treat expired keys as missing
            if expires_at is not None and expires_at < time.time():
                self._store[key] = ("1", None)
                return 1
            v = int(value)
            self._store[key] = (str(v + 1), expires_at)
            return v + 1
```

**Important:** `incr` preserves the existing `expires_at`. If you set a TTL with `expire()` then increment later, the TTL is unchanged.

### RedisStore — distributed (stub, Stage 6+)

Thin wrapper around `redis-py`. Each method is one Redis command. Used with the Lua script in Stage 6 to get distributed atomicity.

---

## Interview Cheat Sheet

**Fixed Window:** "Simplest, cheapest, but boundary burst is real. Redis INCR is atomic so no counter race."

**Sliding Window Log:** "Perfectly accurate but O(N) memory. Use a sorted set — ZADD/ZREMRANGEBYSCORE are O(log N)."

**Sliding Window Counter:** "O(1) memory approximation. Weighted blend of two counters. Works because traffic is roughly uniform at scale. Cloudflare does this."

**Token Bucket:** "Allows bursts by design. Refill is lazy — calculated on each request, not on a timer. Race condition risk in distributed setting."

**Leaky Bucket:** "Enforces constant output rate. Good for protecting a downstream service from spiky inbound traffic. Same state shape as token bucket but inverted logic."

**Lua Script:** "Makes read-modify-write atomic in Redis. No retry loops. Register once with SCRIPT LOAD, call by SHA with EVALSHA."
