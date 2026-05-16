"""
STAGE 6: Distributed Token Bucket (Redis Lua Script)
======================================================
Theory:
  This is the production-grade version of Stage 4.

  Problem with Stage 4 in distributed setting:
    Server A reads tokens=5, Server B reads tokens=5.
    Both decrement to 4 and write back.
    Actual tokens: 4. But we allowed 2 requests that should've competed for 1 slot.
    This is a classic read-modify-write race condition.

  Solution: Redis Lua scripts execute atomically on the Redis server.
    No other command can interleave between KEYS[1] reads and writes inside a Lua script.
    This gives us distributed atomicity without distributed locks.

Lua script outline:
  local tokens = tonumber(redis.call('HGET', KEYS[1], 'tokens'))
  local last_refill = tonumber(redis.call('HGET', KEYS[1], 'last_refill'))
  local now = tonumber(ARGV[1])
  local capacity = tonumber(ARGV[2])
  local refill_rate = tonumber(ARGV[3])
  -- refill
  if last_refill then
    local elapsed = now - last_refill
    tokens = math.min(capacity, tokens + elapsed * refill_rate)
  else
    tokens = capacity
  end
  -- try to consume
  if tokens >= 1 then
    tokens = tokens - 1
    redis.call('HSET', KEYS[1], 'tokens', tokens, 'last_refill', now)
    redis.call('EXPIRE', KEYS[1], ARGV[4])
    return {1, math.floor(tokens)}   -- allowed, remaining
  else
    redis.call('HSET', KEYS[1], 'tokens', tokens, 'last_refill', now)
    redis.call('EXPIRE', KEYS[1], ARGV[4])
    return {0, 0}   -- denied
  end

Interview talking points:
  - Lua scripts in Redis are the standard way to make compound ops atomic.
  - EVALSHA: register script once, call by SHA hash (performance).
  - Alternative: Redis WATCH/MULTI/EXEC (optimistic locking) — but retry loops add latency.
  - Alternative: Redlock (distributed lock) — heavier, prone to clock skew issues.
"""

import time
import redis as redis_lib
from algorithms.base import RateLimiter, RateLimitResult
from storage.redis_store import RedisStore


LUA_SCRIPT = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local capacity = tonumber(ARGV[2])
local refill_rate = tonumber(ARGV[3])
local ttl = tonumber(ARGV[4])

local data = redis.call('HMGET', key, 'tokens', 'last_refill')
local tokens = tonumber(data[1])
local last_refill = tonumber(data[2])

if tokens == nil or last_refill == nil then
    tokens = capacity
    last_refill = now
else
    local elapsed = now - last_refill
    tokens = math.min(capacity, tokens + elapsed * refill_rate)
end

local allowed
local remaining
if tokens >= 1 then
    tokens = tokens - 1
    allowed = 1
    remaining = math.floor(tokens)
else
    allowed = 0
    remaining = tokens
end

redis.call('HSET', key, 'tokens', tokens, 'last_refill', now)
redis.call('EXPIRE', key, ttl)
return {allowed, remaining}
"""


class DistributedTokenBucketLimiter(RateLimiter):
    """
    Token bucket implemented with a Redis Lua script for atomic distributed execution.
    Requires RedisStore (not MemoryStore).
    """

    def __init__(self, storage: RedisStore, limit: int, window_seconds: int):
        super().__init__(storage, limit, window_seconds)
        # Pre-register the script with Redis; use SHA for subsequent calls.
        self._script_sha = storage._client.script_load(LUA_SCRIPT)

    @property
    def refill_rate(self) -> float:
        return self.limit / self.window_seconds

    def is_allowed(self, key: str) -> RateLimitResult:
        result = self.storage._client.evalsha(
            self._script_sha,
            1,                        # number of KEYS
            f"dtb:{key}",             # KEYS[1]
            time.time(),              # ARGV[1]: now
            self.limit,               # ARGV[2]: capacity
            self.refill_rate,         # ARGV[3]: tokens/sec
            self.window_seconds * 2,  # ARGV[4]: TTL
        )
        allowed = int(result[0])
        token_count = float(result[1])
        if allowed:
            remaining = int(token_count)
            retry_after = None
        else:
            remaining = 0
            retry_after = (1 - token_count) / self.refill_rate
        return RateLimitResult(
            allowed=bool(allowed),
            limit=self.limit,
            remaining=remaining,
            retry_after=retry_after
        )