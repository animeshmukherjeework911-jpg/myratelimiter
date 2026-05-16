# Stage 2 — MemoryStore

**File:** `storage/memory_store.py`
**Tests:** `pytest tests/unit/test_memory_store.py -v`

## What to implement

An in-memory key-value store + sorted set, backed by plain Python dicts.
Every public method must hold `self._lock` for the duration of the operation.

| Method | What it does |
|--------|-------------|
| `get(key)` | Return value, or None if missing/expired. Delete expired keys. |
| `set(key, value, ttl_seconds)` | Store value. Compute `expires_at = now + ttl` if ttl given. |
| `incr(key)` | Atomically increment integer at key. Missing/expired → treat as 0. |
| `expire(key, ttl_seconds)` | Update expiry on existing key. No-op if key missing. |
| `delete(key)` | Remove from both `_store` and `_zsets`. |
| `zadd(key, score, member)` | Insert/update member in sorted set. |
| `zremrangebyscore(key, min, max)` | Remove sorted set members with score in [min, max]. |
| `zcard(key)` | Count members in sorted set. 0 if key missing. |

## Expiry contract

Store entries as `(value: str, expires_at: float | None)`.
On any read: check `time.time() > expires_at` → if expired, treat as missing and clean up.

## Threading note

`threading.Lock` is a context manager: `with self._lock:`.
Holds the lock for the whole method body. This prevents two threads from racing on the same key.

## Done when

All tests in `tests/unit/test_memory_store.py` pass.
