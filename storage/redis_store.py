"""
STAGE 3 (optional) — RedisStore
=================================
Redis-backed storage for distributed rate limiting.
Thin wrapper: each method maps 1-to-1 with a Redis command.

You only need this for Stage 8 (Distributed Token Bucket / Lua script).
For Stages 3-7, MemoryStore is sufficient.

Dependency: pip install redis
            docker compose up -d   (starts Redis on localhost:6379)

Useful Redis CLI commands to inspect state while testing:
  redis-cli KEYS '*'
  redis-cli GET <key>
  redis-cli ZRANGE <key> 0 -1 WITHSCORES
  redis-cli FLUSHDB   (wipe everything)
"""

from typing import Optional
import redis
from .base import StorageBackend


class RedisStore(StorageBackend):

    def __init__(self, host: str = "localhost", port: int = 6379, db: int = 0):
        self._client = redis.Redis(host=host, port=port, db=db, decode_responses=True)

    # Each method below is a one-liner wrapping the equivalent Redis command.
    # See: https://redis.io/commands

    def get(self, key: str) -> Optional[str]:
        raise NotImplementedError

    def set(self, key: str, value: str, ttl_seconds: Optional[int] = None) -> None:
        # Hint: use self._client.setex(key, ttl, value) when ttl is given.
        raise NotImplementedError

    def incr(self, key: str) -> int:
        raise NotImplementedError

    def expire(self, key: str, ttl_seconds: int) -> None:
        raise NotImplementedError

    def delete(self, key: str) -> None:
        raise NotImplementedError

    def zadd(self, key: str, score: float, member: str) -> None:
        # Redis zadd signature: self._client.zadd(key, {member: score})
        raise NotImplementedError

    def zremrangebyscore(self, key: str, min_score: float, max_score: float) -> None:
        raise NotImplementedError

    def zcard(self, key: str) -> int:
        raise NotImplementedError
