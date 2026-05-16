from abc import ABC, abstractmethod
from typing import Optional


class StorageBackend(ABC):
    """
    Abstract storage backend used by all rate limiter algorithms.
    Implementations: MemoryStore (single-node), RedisStore (distributed).
    """

    @abstractmethod
    def get(self, key: str) -> Optional[str]:
        ...

    @abstractmethod
    def set(self, key: str, value: str, ttl_seconds: Optional[int] = None) -> None:
        ...

    @abstractmethod
    def incr(self, key: str) -> int:
        """Atomic increment. Returns new value."""
        ...

    @abstractmethod
    def expire(self, key: str, ttl_seconds: int) -> None:
        ...

    @abstractmethod
    def delete(self, key: str) -> None:
        ...

    @abstractmethod
    def zadd(self, key: str, score: float, member: str) -> None:
        """Add to a sorted set. Used by sliding window log."""
        ...

    @abstractmethod
    def zremrangebyscore(self, key: str, min_score: float, max_score: float) -> None:
        """Remove members with score in [min, max]. Used by sliding window log."""
        ...

    @abstractmethod
    def zcard(self, key: str) -> int:
        """Count members in sorted set."""
        ...
